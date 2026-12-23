# 参与开发

欢迎提 issue 和 PR。

## 跑测试

```
pip install -r tests/requirements-ci.txt
python tests/run_all.py
```

不需要游戏、显卡、Blender：Lua 部分用 `lupa` 模拟 UE4SS 跑，大模型和语音都用假的。
加新测试只要新建 `tests/test_xxx.py`，会自动发现。

只想跑一部分：`python tests/run_all.py lua model_kit`（文件名里带这些字的）。

## 文档规矩

**一件事只写在一个地方，别处放链接。** 改了程序的提示、参数或步骤，只改对应那一页：

| 内容 | 写在 |
|---|---|
| 项目介绍，给第一次来的人 | `README.md` |
| AI 助手的做事步骤和规矩 | `AGENTS.md` |
| 设置项、挑大模型、声音、角色 | `docs/配置说明.md` |
| 一切“出了问题怎么办”，包括下载失败 | `docs/排错.md` |
| 手动安装、更新、卸载 | `docs/安装说明.md` |
| 玩法和按键 | `docs/使用说明.md` |

`tests/test_agent_guide.py` 会检查文档里的链接、命令参数、设置项和日志提示是不是真的存在。

## 提交规矩

- **界面文字、日志、文档都用简体中文**，写给普通玩家能看懂。
- **一个 PR 一件事**，尽量小。改了玩家能感觉到的东西，在 `CHANGELOG.md` 最上面的“## 未发布”里加一行（没有就新建）。
- **性能红线**：游戏内 mod 每帧的引擎调用要少（身体约 7 次，头发裙摆平均 10～12 次）；陪伴程序默认不占显卡（语音识别和合成都在 CPU 上）。
- 改 Lua 后至少跑 `python tests/run_all.py lua main_mock livecfg`。
- 不要提交 `config.local.toml`、`persona.local.toml`、`memory_*.json`、`my_voices\`、`runtime\` 里的东西（已在 `.gitignore`），里面可能有你的 API Key 和聊天记录。

## 素材

- 角色、模型、图片、声音只提交你有权公开分发的（自己做的、CC0、CC-BY 并注明作者）。AI 生成的，先确认生成工具的条款允许公开分发。
- 不要加入现有游戏、动漫、影视角色的名字、外观、声音。
- 声音模型和录音文件不放进仓库。
- 不从游戏里提取资源放进仓库。

## 交一个新形象

照 [建模指南](docs/建模指南.md) 第 2.5 节的清单放进 `assets/models/<名字>/`，打好的包放 `model-packs/`，PR 里附上游戏里的截图。

## 发版（维护者）

1. 把 `CHANGELOG.md` 的“未发布”改成 `## X.Y.Z`，`main.lua` 的 `VERSION` 改成同一个号。
2. 合并后在 Actions 里手动运行 release，填 `X.Y.Z`。它会跑测试、核对版本号、打包并创建 Release。
