# EC AI 接入测试：只读访问 EC AI 测试服的健康检查地址，不带任何凭证。
import json, platform, sys, time, urllib.request
print("python", sys.version.split()[0], "|", platform.system(), platform.machine())
for url in ["https://ai-test.synear.online/api/health", "https://ai.synear.online/api/health"]:
    t = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ec-ai-skill-probe/1"})
        with urllib.request.urlopen(req, timeout=15) as r:
            body = r.read(300).decode("utf-8", "replace")
        print("OK", url, r.status, f"{(time.time()-t)*1000:.0f}ms", body[:120])
    except Exception as e:
        print("FAIL", url, type(e).__name__, str(e)[:200])
