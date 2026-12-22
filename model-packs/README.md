# 精细模型包

双击 `install.bat` 或 `install_mod.bat` 时，这里的文件会自动复制到 `<游戏>\ProjectPBZ\Content\Paks\~mods\`。复制前先退出游戏。

| 形象 | 文件（每个形象三个，缺一不可） | 大小 |
|---|---|---:|
| 奥瑞莉 | `zzz_ZeroPal_Aurelia_P.pak` / `.utoc` / `.ucas` | 14.4 MB |
| 薇莉瑟 | `zzz_ZeroPal_Velissea_P.pak` / `.utoc` / `.ucas` | 46.7 MB |
| Yolumo | `zzz_ZeroPal_Yolumo_P.pak` / `.utoc` / `.ucas` | 14.8 MB |

文件名不要改。

不想要哪只，把它的三个文件从 `~mods` 里删掉就行；设置页里那一格会标“没装”。一个都不装也能玩，她会用简单模型。

核对下载是否完整：文件的 SHA-256 在 [SHA256SUMS.txt](SHA256SUMS.txt)，在 PowerShell 里用 `Get-FileHash <文件>` 对比。

自己打包的方法见 [tools/ue_buddy/README.md](../tools/ue_buddy/README.md)。
