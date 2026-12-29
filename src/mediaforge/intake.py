"""Shared, cancellable discovery for Explorer, the wizard, the pet and metadata."""
from dataclasses import dataclass, field
from pathlib import Path
import logging
import os
import re
import stat
import threading
import time

from PySide6.QtCore import QThread, Signal
from .formats import IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
from .images import Cancelled, check_cancel

SUPPORTED = VIDEO_EXTENSIONS | IMAGE_EXTENSIONS | {'.livp'}
PHOTOS = {'.heic', '.heif', '.jpg', '.jpeg'}


def may_pair(paths):
    extensions = {p.suffix.lower() for p in paths}
    return '.mov' in extensions and bool(extensions & PHOTOS)


def _natural(name):
    return tuple(int(token) if token.isascii() and token.isdigit() else token.casefold()
                 for token in re.split(r'([0-9]+)', name))


@dataclass
class Scan:
    paths: list[Path] = field(default_factory=list)
    pairs: list[tuple[Path, Path]] = field(default_factory=list)
    duplicates: int = 0
    skipped: int = 0
    unreadable: int = 0
    warning: str = ''

    def summary(self):
        parts = []
        if self.duplicates:
            parts.append(f'去重 {self.duplicates} 项')
        if self.skipped:
            parts.append(f'跳过 {self.skipped} 个非媒体文件或目录')
        if self.unreadable:
            parts.append(f'{self.unreadable} 项无法访问，请检查权限')
        if self.warning:
            parts.append(self.warning)
        return ' · '.join(parts)


def discover(paths, cancel, prefix='转换结果', progress=None, excluded=()):
    """Do not descend through links, Windows junctions, or auto-created result trees.

    An explicitly selected folder is still scanned, even if it was an output.
    """
    result = Scan()
    seen, visited, excluded = set(), set(), set(excluded)
    auto = re.compile(r'(?:转换结果|' + re.escape(prefix) + r')_\d{8}_\d{6}(?:_\d+)?$', re.I)
    stack = [(Path(p).absolute(), True) for p in reversed(paths)]
    next_update = 0.
    while stack:
        check_cancel(cancel)
        path, explicit = stack.pop()
        if progress and time.monotonic() >= next_update:
            progress(f'扫描文件夹 · 找到 {len(result.paths)} 份素材')
            next_update = time.monotonic() + .15
        try:
            entry = path.stat(follow_symlinks=explicit)
            if not explicit:
                attributes = getattr(entry, 'st_file_attributes', 0)
                if (path.name.startswith('.') or stat.S_ISLNK(entry.st_mode)
                        or attributes & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM)
                        or (stat.S_ISDIR(entry.st_mode) and
                            (path.is_junction() or auto.fullmatch(path.name) or path in excluded))):
                    result.skipped += 1
                    continue
            if stat.S_ISDIR(entry.st_mode):
                identity = (entry.st_dev, entry.st_ino) if entry.st_ino else path.resolve()
                if identity in visited:
                    result.duplicates += 1
                    continue
                visited.add(identity)
                with os.scandir(path) as children:
                    names = []
                    for child in children:
                        check_cancel(cancel)
                        names.append(child.name)
                stack.extend((path / name, False) for name in sorted(names, key=_natural, reverse=True))
            elif stat.S_ISREG(entry.st_mode) and path.suffix.lower() in SUPPORTED:
                canonical = path.resolve()
                if canonical in seen:
                    result.duplicates += 1
                else:
                    seen.add(canonical)
                    result.paths.append(canonical)
            else:
                result.skipped += 1
        except (OSError, RuntimeError, ValueError):
            logging.warning('无法访问导入项 %s', path, exc_info=True)
            result.unreadable += 1
    return result


def collect(paths, cancel, prefix='转换结果', progress=None, excluded=()):
    result = discover(paths, cancel, prefix, progress, excluded)
    if may_pair(result.paths):
        from .live import match_pairs
        if progress:
            progress(f'已找到 {len(result.paths)} 个文件 · 正在识别 Live Photo')
        try:
            result.pairs, result.paths = match_pairs(result.paths, cancel)
        except Cancelled:
            raise
        except Exception:
            logging.warning('自动配对失败，保留独立素材', exc_info=True)
            result.warning = '配对信息读取失败，已作为独立文件添加'
    return result


class ScanWorker(QThread):
    ready = Signal(object)
    progress = Signal(str)

    def __init__(self, paths, prefix='转换结果', excluded=()):
        super().__init__()
        self.paths = paths
        self.prefix = prefix
        self.excluded = excluded
        self.cancel_event = threading.Event()

    def run(self):
        try:
            result = collect(self.paths, self.cancel_event, self.prefix, self.progress.emit, self.excluded)
            if not self.cancel_event.is_set():
                self.ready.emit(result)
        except Cancelled:
            return
        except Exception as error:
            logging.exception('文件夹导入失败')
            self.ready.emit(Scan(warning=f'无法完成导入 · {error}'))
