# 自带的声音

| 文件夹 | 名字 | 谁默认用 |
|---|---|---|
| `xiaoqing` | 小晴（女声） | 奥瑞莉、猫主子 |
| `laoke` | 老柯（男声） | 奶蛙 |

**来源**：这两个声音是用文字描述合成出来的，不是任何真人、配音演员或游戏角色的声音，制作时也没有用任何人的录音。

- 参考录音 `ref.wav`：用 [Qwen3-TTS VoiceDesign](https://github.com/QwenLM/Qwen3-TTS)（Apache-2.0）按一段声音描述生成，台词是本项目自己写的。描述、台词和随机种子都在 [`tools/voices/voices_design.json`](../../tools/voices/voices_design.json)，用 [`tools/voices/design_voice.py`](../../tools/voices/design_voice.py) 能重做。
- 念台词：装了 GPT-SoVITS（MIT）以后，由它自带的底模照着参考录音的声音念，不带另外训练的权重。

两段参考录音随本项目以 MIT 许可发布，可以随项目使用、修改和分发。

想加自己的声音，放到 `companion/my_voices/gsv/`，不要改这里。请只用你有权使用的声音。
