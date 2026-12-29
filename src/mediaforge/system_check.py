"""On-demand, offline checks using only disposable test media."""
from dataclasses import dataclass, asdict
import json
import logging
from pathlib import Path
import platform
from tempfile import TemporaryDirectory
import threading

from PySide6.QtCore import QThread, QTimer, Qt, Signal, qVersion
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel,
                               QPlainTextEdit, QPushButton, QVBoxLayout)
from PIL import Image
from .images import Cancelled, check_cancel, process_image
from .models import ImageOptions
from .paths import runtime_home, tool_path, probe_writable
from .probe import probe, run_tool
from .product import NAME, DISPLAY_VERSION


@dataclass(frozen=True)
class Finding:
    name: str
    ok: bool
    detail: str

    def line(self):
        return f'{"通过" if self.ok else "需检查"}   {self.name}    {self.detail}'


def environment_summary(safe_mode):
    return (f'{NAME} {DISPLAY_VERSION}   ·   {"兼容启动" if safe_mode else "常规启动"}\n'
            f'{platform.system()} {platform.version()}   {platform.machine()}   ·   Qt {qVersion()}')


def check_system(output, cancel, publish, root=None):
    """Do not include user paths, file names or raw subprocess output in the shared report."""
    root = runtime_home() if root is None else Path(root)

    def verify(name, action, advice):
        check_cancel(cancel)
        try:
            detail = action()
            result = Finding(name, True, detail)
        except Cancelled:
            raise
        except Exception as exc:
            logging.warning('环境检查未通过：%s', name, exc_info=True)
            code = getattr(exc, 'winerror', None) or getattr(exc, 'errno', None)
            hint = f'系统错误 {code}' if code else type(exc).__name__
            result = Finding(name, False, f'{advice}（{hint}）')
        check_cancel(cancel)
        publish(result)

    def writable():
        for sub in ('data', 'logs', 'temp'):
            probe_writable(root / sub, create=False)
        return '配置、日志、缓存可写'

    def export_directory():
        if not output or not str(output).strip() or not Path(output).is_absolute():
            raise ValueError('无有效目录')
        location = Path(output)
        exists = location.is_dir()
        while not location.exists() and location.parent != location:
            location = location.parent
        probe_writable(location, create=False)
        return '可写入' if exists else '上级目录可写，导出时再创建子目录'

    def photo(fmt):
        with TemporaryDirectory(dir=root / 'temp', prefix='check-') as work:
            src = Path(work) / '自检 样本.png'
            dst = Path(work) / ('输出.' + fmt)
            Image.new('RGB', (96, 64), '#565656').save(src)
            process_image(probe(src, cancel), ImageOptions(format=fmt), dst, cancel, lambda p: None)
            with Image.open(dst) as image:
                image.load()
                if image.size != (96, 64):
                    raise ValueError('尺寸异常')
        return '编码、解码正常'

    def movie():
        with TemporaryDirectory(dir=root / 'temp', prefix='check-') as work:
            dst = Path(work) / '视频 测试.mp4'
            args = [tool_path('ffmpeg'), '-v', 'error', '-nostdin', '-f', 'lavfi', '-i',
                    'color=size=128x96:duration=0.4:rate=10', '-f', 'lavfi', '-i',
                    'anullsrc=r=44100:cl=stereo', '-t', '0.4', '-c:v', 'libx264',
                    '-threads', '1', '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(dst)]
            run_tool(args, cancel=cancel).check_returncode()
            info = probe(dst, cancel)
            if (info.width, info.height, info.video_codec, info.audio_codec) != (128, 96, 'h264', 'aac'):
                raise ValueError('输出参数异常')
            run_tool([tool_path('ffmpeg'), '-v', 'error', '-xerror', '-nostdin', '-i', str(dst),
                      '-f', 'null', '-'], cancel=cancel).check_returncode()
        return 'CPU 编码 H.264 + AAC、读取及解码正常'

    def tags():
        from .live import run_exif
        with TemporaryDirectory(dir=root / 'temp', prefix='check-') as work:
            example = Path(work) / '示例 照片.jpg'
            Image.new('RGB', (96, 64)).save(example)
            cmd = [tool_path('exiftool'), '-charset', 'filename=UTF8']
            run_exif([*cmd, '-overwrite_original', '-EXIF:Artist=MediaForge', str(example)], cancel)
            result = run_exif([*cmd, '-s3', '-EXIF:Artist', str(example)], cancel)
            if result.stdout.strip() != 'MediaForge':
                raise ValueError('信息未写入')
        return 'ExifTool 写入和读回正常'

    verify('运行数据', writable, '请检查磁盘空间和写入权限')
    verify('专业模式指定目录', export_directory, '请重新选择可写的本地输出目录')
    verify('PNG / JPEG', lambda: photo('jpg'), '请检查运行目录及图片组件')
    verify('常用视频', movie, '请检查 FFmpeg、ffprobe 是否齐全，尝试兼容启动')
    verify('媒体信息', tags, '请检查 ExifTool 及其同名资源目录是否完整')
    verify('HEIC', lambda: photo('heic'), '请完整解压 HEIF 组件，其他格式仍可独立使用')
    verify('AVIF', lambda: photo('avif'), '请检查 AVIF 组件，其他格式仍可独立使用')


class CheckWorker(QThread):
    finding = Signal(object)

    def __init__(self, output, parent):
        super().__init__(parent)
        self.output = output
        self.cancel_event = threading.Event()

    def run(self):
        try:
            check_system(self.output, self.cancel_event, self.finding.emit)
        except Cancelled:
            return
        except Exception:
            logging.exception('兼容性自检中断')
            self.finding.emit(Finding('自检', False, '自检未完成，请查看运行日志'))


class CheckDialog(QDialog):
    def __init__(self, controller):
        super().__init__(controller.window)
        self.controller = controller
        self.worker = None
        self.findings = []
        self.setWindowTitle('兼容性自检 · ' + NAME)
        self.resize(700, 510)
        root = QVBoxLayout(self)
        root.setSpacing(12)
        self.message = QLabel()
        self.message.setWordWrap(True)
        root.addWidget(self.message)
        hint = QLabel('使用临时样本在本机测试。复制的报告不含素材、文件路径或账户信息。')
        hint.setObjectName('muted')
        hint.setWordWrap(True)
        root.addWidget(hint)
        self.report = QPlainTextEdit()
        self.report.setReadOnly(True)
        root.addWidget(self.report, 1)
        actions = QHBoxLayout()
        self.rerun = QPushButton('重新检查')
        self.copy = QPushButton('复制报告')
        self.copy.setObjectName('primary')
        close = QPushButton('关闭')
        self.rerun.clicked.connect(self.start)
        self.copy.clicked.connect(self.copy_report)
        close.clicked.connect(self.close)
        actions.addWidget(self.rerun)
        actions.addStretch()
        actions.addWidget(close)
        actions.addWidget(self.copy)
        root.addLayout(actions)

    def start(self):
        if self.worker and self.worker.isRunning():
            return
        self.findings = []
        self.rerun.setEnabled(False)
        self.copy.setEnabled(False)
        self.message.setText('正在测试本机的文件读写与媒体引擎…')
        window = self.controller.window
        self.report.setPlainText(environment_summary(window.safe_mode) + '\n')
        if self.worker:
            self.worker.deleteLater()
        self.worker = CheckWorker(window.output.text().strip(), self)
        self.worker.finding.connect(self.record)
        self.worker.finished.connect(self.done_check)
        self.worker.start()

    def record(self, finding):
        self.findings.append(finding)
        self.report.appendPlainText(finding.line())

    def done_check(self):
        issues = sum(not finding.ok for finding in self.findings)
        if self.worker.cancel_event.is_set():
            text = '已停止检查'
        elif issues:
            text = f'{issues} 项需要检查，详见下方建议'
        else:
            text = f'已通过 {len(self.findings)} 项本机测试'
        self.message.setText(text)
        self.rerun.setEnabled(True)
        self.copy.setEnabled(bool(self.findings))

    def copy_report(self):
        QApplication.clipboard().setText(self.report.toPlainText())
        self.message.setText('已复制自检报告，可粘贴给帮助排查问题的人。')

    def reject(self):
        if self.worker:
            self.worker.cancel_event.set()
        super().reject()


def verify_compatibility(controller):
    """Exercise the actual safe-mode UI in an isolated relocated build."""
    def launch():
        controller.open_checkup()
        dialog = controller.check_dialog

        def finish():
            window = controller.window
            details = {
                'safe_mode': window.safe_mode, 'visible': window.isVisible(),
                'no_audio': not controller.sounds.effects, 'no_gpu_probe': not window.hardware_enabled,
                'no_pet': not controller.pet.isVisible(),
                'checks': [asdict(entry) for entry in dialog.findings],
            }
            (runtime_home() / 'logs' / 'compatibility.json').write_text(
                json.dumps(details, ensure_ascii=False, indent=2), encoding='utf-8')
            controller.request_exit()
        dialog.worker.finished.connect(finish)
    QTimer.singleShot(150, launch)
