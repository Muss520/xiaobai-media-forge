<div align="center">
  <img src="assets/xiaobai-logo.png" width="86" alt="桌面小白">
  <h1>小白媒体工坊 4.0</h1>
  <p>把图片、视频和 Live Photo 拖进同一个窗口，分类型设置，一次批量转换。</p>
  <p><b>本地离线处理　·　保留原件　·　免安装</b></p>
  <a href="https://github.com/Muss520/xiaobai-media-forge/releases/latest/download/Xiaobai-Media-Forge-Windows-x64.zip"><img src="docs/screenshots/download.svg" width="360" alt="下载 Windows 免安装版 ZIP"></a>
  <p>Windows 10 / 11 x64　·　v4.0.0　·　约 195 MB</p>
  <p><a href="https://github.com/Muss520/xiaobai-media-forge/releases/latest/download/Xiaobai-Media-Forge-Windows-x64.zip"><b>直接下载最新版</b></a>　·　<a href="https://github.com/Muss520/xiaobai-media-forge/releases">版本记录</a>　·　<a href="docs/使用说明.txt">完整使用说明</a></p>
</div>

> **第一次使用**　完整解压 ZIP，打开 MediaForge 文件夹，双击「小白媒体工坊.exe」。请保留同目录的 _internal 文件夹。无需登录，也无需另装 Python 或 FFmpeg。

## 一次处理整个文件夹

拖入旅行照片、视频和实况照片，按文件名或类型筛选。只想转换其中几张时，选中它们，点击「仅处理选中」。

| ① 拖入文件或文件夹 | ② 为每种素材选择输出格式 |
| :---: | :---: |
| ![小白模式添加文件](docs/screenshots/01.png) | ![视频、图片和实况照片混合转换](docs/screenshots/02.png) |

## 转换前后，放在一起看

按 **Ctrl + P** 并排查看原件和成品，滚轮同步缩放，检查透明边缘和细节。下图中的小白头像从 762.5 KB 的 PNG 转为 34.3 KB 的 WebP，分辨率保持 1254 × 1254。实际体积随素材和参数变化。

![小白头像 PNG 原件与 WebP 成品的对照预览](docs/screenshots/04.png)

## 4.0 常用功能

| 想做什么 | 怎么操作 |
| --- | --- |
| 管理多批任务 | **Ctrl + J** 打开任务中心，追加批次、调整顺序、暂停、跳过或重试失败项。 |
| 复用一套参数 | 在专业模式设置尺寸、质量和体积上限，按 **Ctrl + Shift + P** 保存常用方案。 |
| 导出 Live Photo | 保留配对，或拆成照片和视频。可保留原始 MOV，也可转码并限制整组体积。 |
| 查看和修改媒体信息 | 在信息模式检查标签，批量修改拍摄时间、作者或关键词，导出新副本。 |
| 查看视频细节 | 按时间选取视频帧，和转换后的画面对照。 |

## 把文件拖给桌面小白

拖放后先核对文件和格式，确认再开始。关闭主窗口后任务继续运行，双击小白可回到主窗口。右键小白或托盘，选择「彻底退出」即可结束程序。

| 快捷投喂 | 四种装扮 | 记忆翻牌 |
| :---: | :---: | :---: |
| ![快捷投喂设置](docs/screenshots/08.png) | ![桌面小白装扮](docs/screenshots/06.png) | ![游乐场记忆翻牌](docs/screenshots/07.png) |

<details>
<summary><b>无法启动或想校验下载包？</b></summary>

先从托盘彻底退出，再运行 MediaForge 文件夹中的「兼容启动.cmd」。兼容启动临时使用 CPU 编码和默认参数，保留原有偏好。打开「设置 → 保存与使用 → 运行兼容性自检」可检查本机引擎。

下载 [SHA256 校验文件](https://github.com/Muss520/xiaobai-media-forge/releases/latest/download/Xiaobai-Media-Forge-Windows-x64.sha256)，在下载目录打开 PowerShell，比较以下命令输出与校验文件的哈希值。

    Get-FileHash -LiteralPath '.\Xiaobai-Media-Forge-Windows-x64.zip' -Algorithm SHA256

</details>

## 开发与构建

使用 **Windows x64、Python 3.12 和 PowerShell**。仓库采用独立源码布局：`src` 为应用代码，`assets` 为素材，`tests` 为测试，`scripts` 为构建与验证辅助脚本，`docs` 为说明和许可。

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

## 作者与许可

作者：沐 · 联系邮箱：2504542766@QQ.COM。

软件内“作者与打赏”提供自愿打赏入口，不影响功能。仓库保留软件实际使用的打赏素材。

项目沿用原有 [GNU GPL v3 许可](LICENSE)，第三方许可位于 [docs/licenses](docs/licenses)。
