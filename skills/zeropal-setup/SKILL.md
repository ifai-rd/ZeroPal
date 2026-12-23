---
name: zeropal-setup
description: 帮玩家在 Windows 上安装、配置、排错《影之刃零》AI 飞行陪伴精灵（零伴 ZeroPal）：装 UE4SS 和 mod、装 Python 和本地大模型、按显卡挑模型、改角色/声音/外观/按键、看日志修问题。玩家说“帮我装零伴”“精灵不出来”“她不说话”“换个声音/性格/模型”时使用。
---

# 安装、配置、排错零伴

步骤和规矩都写在仓库根目录的 [AGENTS.md](../../AGENTS.md)，先读它，再按玩家要的事去对应的地方：

| 玩家要 | 看哪里 |
|---|---|
| 安装 | [AGENTS.md](../../AGENTS.md) 第 4 节 |
| 修问题 | [AGENTS.md](../../AGENTS.md) 第 5 节，再查 [docs/排错.md](../../docs/排错.md) |
| 改设置：声音、角色、形象、大模型、按键 | [docs/配置说明.md](../../docs/配置说明.md) |
| 更新、卸载 | [docs/安装说明.md](../../docs/安装说明.md) |

不管哪件事，都先在仓库根目录运行诊断（只读，几秒）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File skills\zeropal-setup\scripts\diagnose.ps1
```
