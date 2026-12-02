#!/usr/bin/env python3
"""打包技能：python3 pack.py → dist/ec-ai-doubao-skill-<版本>.zip（根目录是 SKILL.md、ecai.py、README.md）。

上架到企业技能市场时上传这个 zip。版本号取 ecai.py 的 VERSION，并核对 SKILL.md 里写的版本一致。
"""
import os
import re
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = ["SKILL.md", "ecai.py", "README.md"]


def read(name: str) -> str:
    with open(os.path.join(HERE, name), encoding="utf-8") as handle:
        return handle.read()


def main() -> int:
    version_match = re.search(r'^VERSION = "([0-9]+\.[0-9]+\.[0-9]+)"', read("ecai.py"), re.M)
    skill_match = re.search(r"^version:\s*([0-9]+\.[0-9]+\.[0-9]+)\s*$", read("SKILL.md"), re.M)
    if not version_match or not skill_match:
        print("没找到版本号（ecai.py 的 VERSION 或 SKILL.md 的 version）。")
        return 1
    version = version_match.group(1)
    if skill_match.group(1) != version:
        print(f"版本号不一致：ecai.py 是 {version}，SKILL.md 是 {skill_match.group(1)}。")
        return 1
    for name in FILES:
        text = read(name)
        if re.search(r"(accessToken|pollToken|Bearer\s+[A-Za-z0-9_-]{20,})\"?\s*[:=]\s*\"[A-Za-z0-9_-]{20,}", text):
            print(f"{name} 里像是有凭证，停止打包。")
            return 1
    out_dir = os.path.join(HERE, "dist")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"ec-ai-doubao-skill-{version}.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in FILES:
            archive.write(os.path.join(HERE, name), arcname=name)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
