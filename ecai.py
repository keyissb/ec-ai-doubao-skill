#!/usr/bin/env python3
"""EC AI 经营数据 · AI 工具技能脚本（飞书豆包工作、Codex、Qoder、WorkBuddy、Claude Code、Cursor 等）。

只用 Python 标准库（3.10 起可用）。以员工本人的身份读取 EC AI 平台的只读数据，权限和员工在 EC AI 里一样。
本文件不含任何凭证：员工第一次使用时点授权链接确认，凭证只保存在运行环境本地文件里（权限 600）。

用法：
  python3 ecai.py tools                 列出能用的取数工具
  python3 ecai.py tools <工具名>        看这个工具的说明和参数
  python3 ecai.py call <工具名> '<JSON参数>'   取数（JSON 参数也可以写 - 从标准输入读）
  python3 ecai.py login                 授权（打印链接，等员工确认）
  python3 ecai.py status                看授权状态
  python3 ecai.py logout                退出授权并删掉本地凭证
通用选项：--test 连测试服；--level 公开|内部|敏感|机密 指定数据级别（默认敏感）；
          --client <名字> 授权页上显示的 AI 工具名（默认“飞书豆包工作”，如 --client Codex）。
环境变量：EC_AI_BASE_URL 指定平台地址；EC_AI_DATA_LEVEL 同 --level；EC_AI_CLIENT_NAME 同 --client；
          EC_AI_TIMEZONE 员工时区（如 Asia/Shanghai）。
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

VERSION = "1.0.0"
USER_AGENT = f"ec-ai-doubao-skill/{VERSION}"
PROD_URL = "https://ai.synear.online"
TEST_URL = "https://ai-test.synear.online"
# 测试阶段默认连测试服（生产还没有这次的接入代码）；上生产后改成 PROD_URL 并升版本号
DEFAULT_URL = TEST_URL
CONTRACT_VERSION = "desktop.v1"
DEVICE_NAME = "飞书豆包工作"  # 默认客户端名；--client 或 EC_AI_CLIENT_NAME 可改
CLIENT_NAME_MAX = 20
DEVICE_PLATFORM = "doubao-work"
POLL_INTERVAL_S = 3
DEFAULT_WAIT_S = 0  # 豆包等工具要等命令结束才显示输出：login 打印链接后立刻结束，员工授权后再运行一次 login
HTTP_TIMEOUT_S = 150
LEVELS = {"公开": "PUBLIC", "内部": "INTERNAL", "敏感": "SENSITIVE", "机密": "CONFIDENTIAL"}

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_NEED_AUTH = 3


class SkillError(Exception):
    def __init__(self, message: str, code: int = EXIT_ERROR):
        super().__init__(message)
        self.code = code


# ── 本地凭证文件 ─────────────────────────────────────────────────

def _candidate_dirs() -> list[str]:
    dirs = []
    home = os.path.expanduser("~")
    if home and home != "~":
        dirs.append(os.path.join(home, ".ec-ai"))
    dirs.append(os.path.join(os.getcwd(), ".ec-ai"))
    return dirs


def _read_store() -> tuple[dict, str | None]:
    for directory in _candidate_dirs():
        path = os.path.join(directory, "credential.json")
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
            if isinstance(data, dict):
                return data, path
        except (OSError, ValueError):
            continue
    return {}, None


def _write_store(store: dict, existing_path: str | None) -> None:
    targets = ([existing_path] if existing_path else []) + [
        os.path.join(directory, "credential.json") for directory in _candidate_dirs()
    ]
    last_error: Exception | None = None
    for path in dict.fromkeys(targets):
        try:
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            temp = f"{path}.tmp"
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(store, handle, ensure_ascii=False)
            os.chmod(temp, 0o600)
            os.replace(temp, path)
            return
        except OSError as error:
            last_error = error
    raise SkillError(f"凭证文件写不进去（{type(last_error).__name__}），请检查运行目录是否可写。")


_CLIENT = DEVICE_NAME


def _client_name(raw: str | None) -> str:
    """授权页上显示的 AI 工具名：去掉控制字符和多余空白，最长 20 个字（平台会再清理一次）。"""
    text = "".join(ch if ch.isprintable() else " " for ch in (raw or ""))
    text = " ".join(text.split())[:CLIENT_NAME_MAX].strip()
    return text or DEVICE_NAME


def _cmd() -> str:
    """提示里写的命令：非默认客户端时带上 --client，照着运行不会换成别的工具名。"""
    if _CLIENT == DEVICE_NAME:
        return "python3 ecai.py"
    quoted = _CLIENT if _CLIENT.replace("-", "").replace("_", "").replace(".", "").isalnum() else f"'{_CLIENT}'"
    return f"python3 ecai.py --client {quoted}"


def _site(store: dict, base: str) -> dict:
    """每个平台地址、每个客户端名各存一份（同一台电脑上 Codex 和 Claude Code 各用各的授权）。"""
    sites = store.setdefault("sites", {})
    key = base if _CLIENT == DEVICE_NAME else f"{base}#{_CLIENT}"
    return sites.setdefault(key, {})


# ── 网络 ─────────────────────────────────────────────────────────

def _request(method: str, url: str, headers: dict | None = None, body: dict | None = None) -> tuple[int, dict, str]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("User-Agent", USER_AGENT)
    request.add_header("X-EC-Client-Version", VERSION)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    for key, value in (headers or {}).items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_S) as response:
            return response.status, dict(response.headers), response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers or {}), error.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise SkillError(f"连不上 EC AI（{type(error).__name__}），请稍后再试。")


def _json(text: str) -> dict:
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else {}
    except ValueError:
        return {}


def _sse_message(text: str) -> dict:
    """慢查询时平台先回事件流保活，结果在最后一帧 event: message 里。"""
    result: dict = {}
    for block in text.split("\n\n"):
        lines = [line for line in block.split("\n") if line and not line.startswith(":")]
        data = "".join(line[5:].strip() for line in lines if line.startswith("data:"))
        if data:
            parsed = _json(data)
            if parsed:
                result = parsed
    return result


# ── 授权 ─────────────────────────────────────────────────────────

def _start_pairing(base: str, store: dict, path: str | None) -> dict:
    site = _site(store, base)
    device_id = site.get("device_id") or uuid.uuid4().hex
    site["device_id"] = device_id
    status, _, text = _request("POST", f"{base}/api/integrations/v1/desktop/pairings", body={
        "contractVersion": CONTRACT_VERSION,
        "device": {"id": device_id, "name": _CLIENT, "platform": DEVICE_PLATFORM},
    })
    body = _json(text)
    if status == 429:
        raise SkillError(body.get("message") or "授权发起太频繁，请过一分钟再试。")
    if status != 201 or not body.get("pairingId") or not body.get("pollToken") or not body.get("approvalUrl"):
        raise SkillError(body.get("message") or f"暂时无法发起授权（{status}），请稍后再试。")
    site["pending"] = {
        "pairing_id": body["pairingId"],
        "poll_token": body["pollToken"],
        "approval_url": body["approvalUrl"],
        "expires_at": body.get("expiresAt"),
        "started_at": int(time.time()),
    }
    _write_store(store, path)
    return site["pending"]


def _pending_usable(pending: dict | None) -> bool:
    if not isinstance(pending, dict) or not pending.get("pairing_id"):
        return False
    # 平台的授权链接 10 分钟有效；留出余量，快到期就重新发起
    return int(time.time()) - int(pending.get("started_at") or 0) < 540


def _print_link(pending: dict) -> None:
    print("需要先授权 EC AI。请把下面的链接发给员工，请他在电脑上打开，用飞书登录，选好允许读取的数据和有效期后点「授权」：")
    print(pending["approval_url"])
    print("（链接 10 分钟内有效，只能由员工本人确认。）")


def _poll(base: str, store: dict, path: str | None, wait_s: int) -> bool:
    site = _site(store, base)
    pending = site.get("pending") or {}
    deadline = time.time() + max(0, wait_s)
    while True:
        status, _, text = _request(
            "GET",
            f"{base}/api/integrations/v1/desktop/pairings/{pending['pairing_id']}",
            headers={"x-ec-desktop-poll-token": pending["poll_token"], "x-ec-desktop-profile-fields": "department"},
        )
        body = _json(text)
        state = body.get("status")
        if status == 200 and state == "connected" and body.get("accessToken"):
            employee = body.get("employee") or {}
            site["credential"] = {"access_token": body["accessToken"], "expires_at": body.get("expiresAt")}
            site["employee"] = {"name": employee.get("name"), "department": (employee.get("department") or {}).get("name")}
            site.pop("pending", None)
            _write_store(store, path)
            who = employee.get("name") or "员工"
            print(f"授权成功：已用 {who} 的身份连接 EC AI。现在可以取数了。")
            return True
        if status != 200 or state in ("expired", "consumed", "cancelled"):
            site.pop("pending", None)
            _write_store(store, path)
            raise SkillError(f"这个授权链接已失效。请重新运行 {_cmd()} login 获取新链接。", EXIT_NEED_AUTH)
        if time.time() >= deadline:
            print(f"还没等到员工确认。员工点了「授权」后，再运行 {_cmd()} login 即可继续（不会生成新链接）。")
            return False
        time.sleep(POLL_INTERVAL_S)


def cmd_login(base: str, wait_s: int) -> int:
    store, path = _read_store()
    site = _site(store, base)
    pending = site.get("pending")
    if not _pending_usable(pending):
        pending = _start_pairing(base, store, path)
        store, path = _read_store()
    _print_link(pending)
    sys.stdout.flush()
    return EXIT_OK if _poll(base, store, path, wait_s) else EXIT_NEED_AUTH


def _need_auth(base: str, reason: str) -> SkillError:
    """凭证没有或失效：清掉旧凭证，发起一次授权并打印链接，然后结束（不在这里等，也不重试）。"""
    store, path = _read_store()
    site = _site(store, base)
    site.pop("credential", None)
    pending = site.get("pending")
    if not _pending_usable(pending):
        pending = _start_pairing(base, store, path)
    else:
        _write_store(store, path)
    print(reason)
    _print_link(pending)
    print(f"员工确认后，运行 {_cmd()} login 完成授权，再重新取数。")
    return SkillError("", EXIT_NEED_AUTH)


# ── 取数（平台工具服务，MCP over HTTP）────────────────────────────

def _mcp(base: str, method: str, params: dict | None, level: str | None) -> dict:
    store, _ = _read_store()
    site = _site(store, base)
    credential = site.get("credential") or {}
    token = credential.get("access_token")
    if not token or not site.get("device_id"):
        raise _need_auth(base, "还没有授权 EC AI。")
    headers = {
        "Authorization": f"Bearer {token}",
        "x-ec-device-id": site["device_id"],
        "Accept": "application/json, text/event-stream",
    }
    if level:
        headers["x-ec-data-level"] = level
    timezone = os.environ.get("EC_AI_TIMEZONE", "").strip()
    if timezone:
        headers["x-ec-timezone"] = timezone
    message = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        message["params"] = params
    status, response_headers, text = _request("POST", f"{base}/api/integrations/v1/desktop/mcp", headers=headers, body=message)
    content_type = next((value for key, value in response_headers.items() if key.lower() == "content-type"), "")
    body = _sse_message(text) if "text/event-stream" in content_type else _json(text)
    if status == 200:
        return body
    error = body.get("error") if isinstance(body.get("error"), dict) else {}
    code = error.get("code", "")
    if status in (401, 403) and code in ("desktop_not_connected", "desktop_token_invalid", "desktop_device_revoked", "device_mismatch"):
        raise _need_auth(base, "EC AI 的授权已过期或被作废，需要重新授权。")
    if status == 403 and code == "desktop_user_inactive":
        raise SkillError("这个 EC AI 账号已不能使用，请联系管理员。")
    if status == 403:
        raise SkillError(error.get("message") or "这个账号暂时不能用 EC AI 的取数。")
    if status == 429:
        raise SkillError("取数太频繁了，请稍等一会儿再试。")
    raise SkillError(error.get("message") or f"EC AI 暂时取不到数据（{status}），请稍后再试。")


def _level(argv_level: str | None) -> str | None:
    raw = (argv_level or os.environ.get("EC_AI_DATA_LEVEL", "") or "敏感").strip()
    if not raw:
        return None
    if raw in LEVELS:
        return LEVELS[raw]
    if raw.upper() in LEVELS.values():
        return raw.upper()
    raise SkillError("数据级别只能是 公开、内部、敏感、机密。", EXIT_USAGE)


def _tool_list(base: str, level: str | None) -> list[dict]:
    body = _mcp(base, "tools/list", None, level)
    if body.get("error"):
        raise SkillError((body["error"] or {}).get("message") or "工具清单暂时读不到。")
    tools = (body.get("result") or {}).get("tools") or []
    return [tool for tool in tools if isinstance(tool, dict) and tool.get("name")]


def cmd_tools(base: str, level: str | None, name: str | None) -> int:
    tools = _tool_list(base, level)
    if name:
        tool = next((item for item in tools if item["name"] == name), None)
        if not tool:
            raise SkillError(f"没有叫 {name} 的工具，或你的账号没有这个权限。先运行 {_cmd()} tools 看能用哪些。")
        print(f"{tool['name']}\n\n{tool.get('description', '').strip()}\n\n参数（JSON Schema）：")
        print(json.dumps(tool.get("inputSchema") or {}, ensure_ascii=False, indent=2))
        return EXIT_OK
    if not tools:
        print("你的账号现在没有能用的取数工具（可能没有对话权限或渠道范围），请联系管理员。")
        return EXIT_OK
    print(f"能用的取数工具（共 {len(tools)} 个）。看参数：{_cmd()} tools <工具名>")
    for tool in tools:
        first = (tool.get("description") or "").strip().splitlines()
        summary = first[0] if first else ""
        print(f"- {tool['name']}：{summary[:160]}")
    return EXIT_OK


def cmd_call(base: str, level: str | None, name: str, raw_args: str) -> int:
    text = sys.stdin.read() if raw_args == "-" else raw_args
    try:
        args = json.loads(text) if text.strip() else {}
    except ValueError:
        raise SkillError(f"参数不是合法的 JSON。示例：{_cmd()} call 工具名 '{{\"字段\":\"值\"}}'", EXIT_USAGE)
    if not isinstance(args, dict):
        raise SkillError("参数要是一个 JSON 对象（花括号）。", EXIT_USAGE)
    body = _mcp(base, "tools/call", {"name": name, "arguments": args}, level)
    if body.get("error"):
        message = (body["error"] or {}).get("message") or "调用失败。"
        raise SkillError(f"{message} 先运行 {_cmd()} tools 看能用哪些工具和参数。")
    result = body.get("result") or {}
    parts = [item.get("text", "") for item in result.get("content") or [] if isinstance(item, dict) and item.get("type") == "text"]
    output = "\n".join(part for part in parts if part) or "工具没有返回内容。"
    if result.get("isError"):
        print(f"取数没有成功：{output}")
        return EXIT_ERROR
    print(output)
    return EXIT_OK


def cmd_status(base: str) -> int:
    store, _ = _read_store()
    site = _site(store, base)
    credential = site.get("credential") or {}
    if not credential.get("access_token"):
        print(f"还没有授权 EC AI。运行 {_cmd()} login 授权。")
        return EXIT_NEED_AUTH
    who = (site.get("employee") or {}).get("name") or "员工"
    expires = str(credential.get("expires_at") or "")
    expires_text = "长期有效" if expires.startswith("9999") else (f"到期时间 {expires}" if expires else "到期时间未知")
    print(f"已授权：{who}（{_CLIENT}）；{expires_text}（技能版本 {VERSION}）。")
    return EXIT_OK


def cmd_logout(base: str) -> int:
    store, path = _read_store()
    site = _site(store, base)
    credential = site.get("credential") or {}
    token = credential.get("access_token")
    if token:
        # 先让平台作废这个凭证；连不上也照样删本地的
        try:
            _request("DELETE", f"{base}/api/integrations/v1/desktop/session", headers={"Authorization": f"Bearer {token}"})
        except SkillError:
            pass
    site.pop("credential", None)
    site.pop("pending", None)
    site.pop("employee", None)
    if path:
        _write_store(store, path)
    print("已退出授权，本地凭证已删除。")
    return EXIT_OK


# ── 入口 ─────────────────────────────────────────────────────────

USAGE = __doc__ or ""


def _base_url(test: bool) -> str:
    if test:
        return TEST_URL
    return (os.environ.get("EC_AI_BASE_URL") or DEFAULT_URL).strip().rstrip("/")


def main(argv: list[str]) -> int:
    global _CLIENT
    _CLIENT = _client_name(os.environ.get("EC_AI_CLIENT_NAME"))
    test = False
    level_arg: str | None = None
    wait_s = DEFAULT_WAIT_S
    rest: list[str] = []
    index = 0
    while index < len(argv):
        item = argv[index]
        if item == "--test":
            test = True
        elif item == "--level" and index + 1 < len(argv):
            level_arg = argv[index + 1]
            index += 1
        elif item == "--client" and index + 1 < len(argv):
            _CLIENT = _client_name(argv[index + 1])
            index += 1
        elif item == "--wait" and index + 1 < len(argv):
            try:
                wait_s = max(0, min(900, int(argv[index + 1])))
            except ValueError:
                raise SkillError("--wait 后面写等待的秒数。", EXIT_USAGE)
            index += 1
        elif item in ("-h", "--help"):
            print(USAGE)
            return EXIT_OK
        elif item == "--version":
            print(VERSION)
            return EXIT_OK
        else:
            rest.append(item)
        index += 1
    if not rest:
        print(USAGE)
        return EXIT_USAGE
    base = _base_url(test)
    if not base.startswith("https://") and not base.startswith("http://localhost"):
        raise SkillError("EC_AI_BASE_URL 要以 https:// 开头。", EXIT_USAGE)
    command = rest[0]
    if command == "login":
        return cmd_login(base, wait_s)
    if command == "logout":
        return cmd_logout(base)
    if command == "status":
        return cmd_status(base)
    if command == "tools":
        return cmd_tools(base, _level(level_arg), rest[1] if len(rest) > 1 else None)
    if command == "call":
        if len(rest) < 2:
            raise SkillError(f"用法：{_cmd()} call <工具名> '<JSON参数>'", EXIT_USAGE)
        return cmd_call(base, _level(level_arg), rest[1], rest[2] if len(rest) > 2 else "{}")
    print(USAGE)
    return EXIT_USAGE


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except SkillError as error:
        if str(error):
            print(str(error))
        sys.exit(error.code)
    except KeyboardInterrupt:
        sys.exit(EXIT_ERROR)
