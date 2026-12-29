<div align="center">
  <img src="assets/xiaobai-logo.png" width="76" alt="桌面小白">
  <h1>小白媒体工坊</h1>
  <p>批量转换和压缩图片、视频，拆分或保留 Live Photo 实况照片。</p>
  <p>离线使用 · 免安装 · 保留原件</p>
  <a href="https://github.com/Muss520/xiaobai-media-forge/releases/latest/download/Xiaobai-Media-Forge-Windows-x64.zip"><img src="docs/screenshots/download.svg" width="320" alt="下载 Windows 免安装版"></a>
  <p>Windows 10 / 11 x64　·　v4.0.0　·　约 195 MB</p>
  <p><a href="https://github.com/Muss520/xiaobai-media-forge/releases/latest/download/Xiaobai-Media-Forge-Windows-x64.zip">直接下载</a>　·　<a href="docs/使用说明.txt">使用说明</a>　·　<a href="https://github.com/Muss520/xiaobai-media-forge/releases">历史版本</a></p>
</div>

**打开软件**　完整解压 ZIP，双击 `MediaForge/小白媒体工坊.exe`。

**开始转换**　拖入文件或文件夹 → 选择格式和大小 → 点击「开始转换」。

![小白模式下为视频、图片和实况照片分别选择格式](docs/screenshots/02.png)

## 常用功能

- **批量处理**　一次导入整个文件夹，选出要转换的文件，随时暂停或重试。
- **压缩与预览**　设置文件大小上限，转换后并排对比画质。
- **实况照片**　保留 Live Photo，或拆成一张照片和一段视频。
- **信息编辑**　批量修改拍摄时间、作者和关键词，另存为副本。

![对比 PNG 原图和转换后的 WebP](docs/screenshots/04.png)

<details>
<summary>更多截图 · 文件导入和桌面小白</summary>

拖文件给桌面小白就能转换。右键可以换装扮、玩小游戏或彻底退出。

| 添加文件 | 拖给小白 |
| --- | --- |
| ![添加文件](docs/screenshots/01.png) | ![快捷转换](docs/screenshots/08.png) |
| ![更换装扮](docs/screenshots/06.png) | ![记忆翻牌](docs/screenshots/07.png) |

</details>

<details>
<summary>启动帮助与下载校验</summary>

请保留完整文件夹。如果无法启动，先从托盘彻底退出，再运行 `MediaForge/兼容启动.cmd`。

在下载目录用 PowerShell 运行以下命令，将结果与 [SHA256 校验文件](https://github.com/Muss520/xiaobai-media-forge/releases/latest/download/Xiaobai-Media-Forge-Windows-x64.sha256) 比对。

    Get-FileHash -LiteralPath '.\Xiaobai-Media-Forge-Windows-x64.zip' -Algorithm SHA256

</details>

<details>
<summary>开发、构建与测试</summary>

在 Windows x64 上使用 Python 3.12 和 PowerShell。

### 准备依赖和引擎

1. 安装 Python 3.12，并确认 `py -3.12` 可运行。
2. 下载对应版本的免安装包，解压到仓库外。
3. 在仓库根目录执行以下命令，将发布包中的引擎复制到 `tools`。将示例路径替换为实际的解压路径。

```powershell
$portableFolder = 'D:\Downloads\MediaForge'
Copy-Item -Path (Join-Path $portableFolder '_internal\tools\*') -Destination '.\tools' -Recurse -Force
py -3.12 -m venv .venv
& '.\.venv\Scripts\python.exe' -m pip install -r requirements.lock.txt -r requirements-dev.lock.txt
```

仓库保留引擎版本与校验清单，运行环境和大型引擎文件不提交到 Git。字体和软件使用的图片、音效及打赏素材已包含在 `assets`。`requirements-dev.lock.txt` 中的二维码验证库仅用于开发测试。

### 测试与运行源码

```powershell
& '.\.venv\Scripts\python.exe' -m pytest -q
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
& '.\.venv\Scripts\python.exe' '.\src\main.py'
```

测试默认使用 Qt 离屏平台。运行应用时若曾手动设置 `QT_QPA_PLATFORM=offscreen`，请先移除该环境变量。

### 构建免安装版

```powershell
& '.\build.ps1'
```

构建脚本先运行测试，再打包。独立源码布局下，程序输出到 `成品/MediaForge`，ZIP 和校验文件输出到仓库根目录。构建需要完整开发依赖；缺失引擎时，脚本会尝试下载并校验清单中的版本。为避免上游下载地址更新后与固定校验值不符，建议使用对应 Release 内的引擎。

## 测试素材与发布整理

公开版本的 Live Photo 测试配对使用程序生成的彩色测试画面和正弦波声音，仅保留配对标识和通用关键帧标记，不包含私人照片、录音或 GPS 信息。它验证软件处理流程，不代表经过 iPhone 实机兼容性认证。

公开仓库和下载包排除了个人配置、日志、已有输出、本机调试记录和依赖私人路径的历史验收脚本。应用源码和程序二进制保持本地 4.0.0 原版；公开 Live Photo 测试配对使用生成素材。[4.0 验收范围](docs/4.0_验收报告.md)记录本地原始构建的覆盖范围；GitHub 发布副本另行执行回归和解压启动验证。

</details>

---

作者 [沐](https://github.com/Muss520) · 2504542766@QQ.COM · [GPL v3](LICENSE) · [第三方许可](docs/licenses)
