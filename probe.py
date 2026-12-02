# EC AI 接入测试（第二版）：只读访问 EC AI 健康检查地址，并查看技能运行环境（只打印变量名，不打印值）。
import json, os, platform, sys, time, urllib.request
print("python", sys.version.split()[0], "|", platform.system(), platform.machine())
for url in ["https://ai-test.synear.online/api/health", "https://ai.synear.online/api/health"]:
    t = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ec-ai-skill-probe/2"})
        with urllib.request.urlopen(req, timeout=15) as r:
            print("OK", url, r.status, f"{(time.time()-t)*1000:.0f}ms")
    except Exception as e:
        print("FAIL", url, type(e).__name__, str(e)[:200])
# 运行目录和能不能留住文件
home = os.path.expanduser("~")
print("cwd", os.getcwd(), "| home", home, "| user", os.environ.get("USER", "?"))
for d in [home, os.getcwd(), "/tmp"]:
    p = os.path.join(d, ".ec-ai-probe-marker")
    try:
        prev = open(p).read().strip() if os.path.exists(p) else "无"
        open(p, "w").write(time.strftime("%Y-%m-%d %H:%M:%S"))
        print("marker", d, "上次留下的:", prev)
    except Exception as e:
        print("marker", d, "写不了", type(e).__name__)
# 只打印变量名，不打印值
keys = sorted(k for k in os.environ if any(w in k.upper() for w in ["FEISHU", "LARK", "USER", "OPEN", "TENANT", "TOKEN", "SESSION", "SKILL", "AGENT", "DOUBAO", "AILY", "WORKSPACE", "TASK"]))
print("env names:", ", ".join(keys) or "无")
