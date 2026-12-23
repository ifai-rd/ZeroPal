# 用到的第三方软件和模型

本仓库的代码是 MIT 许可（见 `LICENSE`）。下面这些大多是安装时由玩家的电脑从官方渠道下载的，不打包在本仓库和发布包里，各自的许可以官方为准。例外是 [vendor/](vendor/README.md) 里的两个 MIT 许可的官方原文件（UE4SS 和 spaCy 的 en_core_web_sm），防止连不上 GitHub 时装不了。

| 组件 | 用途 | 官方地址 |
|---|---|---|
| UE4SS（PBZ 专用版） | 游戏的 mod 加载器 | <https://github.com/KintaroModding/ue4ss> |
| Ollama | 在本机跑大模型 | <https://ollama.com> |
| Qwen3.5（`qwen3.5:2b/4b/9b`） | 本地大模型 | <https://ollama.com/library/qwen3.5> |
| SenseVoice（FunASR） | 本地语音识别 | <https://github.com/FunAudioLLM/SenseVoice> |
| spaCy en_core_web_sm | 默认声音念英文单词 | <https://github.com/explosion/spacy-models> |
| Kokoro-82M v1.1-zh | 本地语音合成 | <https://huggingface.co/hexgrad/Kokoro-82M-v1.1-zh> |
| GPT-SoVITS（可选） | 更像真人的语音合成 | <https://github.com/RVC-Boss/GPT-SoVITS> |
| OpenVINO、Qwen3 4B（可选） | 英特尔 NPU 加速 | <https://github.com/openvinotoolkit/openvino> |
| faster-whisper（可选） | 备用语音识别 | <https://github.com/SYSTRAN/faster-whisper> |
| PySide6 | 设置页面和桌面立绘 | <https://doc.qt.io/qtforpython-6/> |
| trimesh、numpy、scipy、Pillow | 读 3D 模型、做形象、出预览图 | 各自的 PyPI 页面 |

完整的 Python 依赖见 `companion/requirements.txt`。

选用的“图片生成 3D”网站（Tripo、Meshy、混元 3D 等）由玩家自己注册使用，生成结果的版权和用途按各网站的条款。混元 3D 开源版的许可是非商业，并且不适用于欧盟、英国、韩国。

自带的两段参考录音（`companion/voices/`）是用 [Qwen3-TTS VoiceDesign](https://github.com/QwenLM/Qwen3-TTS)（Apache-2.0）按文字描述生成的，模型本身不在仓库里，见 `companion/voices/README.md`。

参考过但没有使用代码或资源的项目，见 README 的“参考与致谢”。
