---
name: ec-ai-probe
description: EC AI 接入测试。用户说“EC AI 接入测试”或“测试 EC AI 连接”时使用：运行 probe.py，把输出原样告诉用户。
---

# EC AI 接入测试

这个技能只用来确认：豆包工作运行技能脚本时，能不能访问 EC AI 平台的网络地址，以及运行环境能不能留住文件。

步骤：
1. 运行 `python3 probe.py`（没有 python3 就用 `python probe.py`）。
2. 把脚本输出的全部内容原样告诉用户，不要改写，不要省略。
3. 如果不能运行脚本，或运行报错，把原因和报错原文告诉用户。
