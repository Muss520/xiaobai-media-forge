from pathlib import Path
import hashlib
import os
import sys
import uuid

_runtime_locations = {}


def find_home(home) -> Path:
    home=Path(home).resolve()
    for parent in (home,*list(home.parents)[:3]):
        if (parent/'project.marker').is_file():return parent
    return home


def app_home() -> Path:
    return find_home(Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[2])


def resource_home() -> Path:
    return Path(sys._MEIPASS) if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[2]


def portable_runtime(root: Path) -> Path:
    return root/'运行数据' if (root/'开发资料').is_dir() and (root/'project.marker').is_file() else root


def runtime_home(root=None) -> Path:
    root = Path(root).resolve() if root is not None else app_home()
    return _runtime_locations.get(root, portable_runtime(root))


def output_home(root=None) -> Path:
    root = Path(root).resolve() if root is not None else app_home()
    runtime = runtime_home(root)
    return (root if runtime == portable_runtime(root) else runtime) / 'output'


def documents_home(root=None) -> Path:
    root=Path(root) if root is not None else app_home()
    return root/'文档' if portable_runtime(root)!=root else root/'docs'


def setup_paths() -> Path:
    root = app_home()
    if root not in _runtime_locations:
        portable = portable_runtime(root)
        try:
            prepare_runtime(portable, root / 'output')
            runtime = portable
        except OSError:
            base = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local')
            identity = hashlib.sha256(os.path.normcase(str(root)).encode()).hexdigest()[:16]
            runtime = base / 'MediaForge' / identity
            prepare_runtime(runtime, runtime / 'output')
        _runtime_locations[root] = runtime
    runtime = _runtime_locations[root]
    os.environ['TEMP'] = str(runtime / 'temp')
    os.environ['TMP'] = str(runtime / 'temp')
    import tempfile
    tempfile.tempdir = str(runtime / 'temp')
    return root


def prepare_runtime(runtime: Path, output: Path) -> None:
    for directory in (*(runtime / name for name in ('data', 'logs', 'temp')), output):
        probe_writable(directory)


def tool_path(name: str) -> str:
    base = resource_home()
    path = base / 'tools' / f'{name}.exe'
    if not path.is_file():
        raise FileNotFoundError(f'缺少内置工具：{path.name}，请保持软件文件夹完整')
    return str(path)


def check_output_directory(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    try:
        probe_writable(folder, create=False)
    except OSError as error:
        raise ValueError(f'输出目录不可写：{folder}（{error}）') from error


def probe_writable(folder: Path, *, create: bool = True) -> None:
    if create:
        folder.mkdir(parents=True, exist_ok=True)
    check = folder / f'.write-check-{uuid.uuid4().hex}'
    with check.open('xb') as file:
        file.write(b'')
    check.unlink()


def bounded_stem(stem: str, max_units: int = 175) -> str:
    """Stay below NTFS component limits, including suffixes, numbering and sidecars."""
    encoded = stem.encode('utf-16-le', 'surrogatepass')
    if len(encoded) <= 2 * max_units:
        return stem
    token = hashlib.sha256(encoded).hexdigest()[:8]
    prefix = encoded[:2 * (max_units - 9)].decode('utf-16-le', 'ignore')
    return prefix.rstrip(' .') + '_' + token


def reserve_named(folder: Path, stem: str, extension='', *, directory=False, sidecar=False, cancel=None):
    """Return only paths successfully created by this process. Never clean up a failed reservation."""
    stem = bounded_stem(stem)
    index = 0
    while True:
        if cancel is not None and cancel.is_set():
            from .images import Cancelled
            raise Cancelled()
        suffix = '' if not index else f'_{index}'
        candidate = folder / f'{stem}{suffix}{extension}'
        index += 1
        if sidecar and candidate.with_name(candidate.name + '.xmp').exists():
            continue
        try:
            if directory:
                candidate.mkdir()
            else:
                with candidate.open('xb'):
                    pass
            return candidate
        except FileExistsError:
            continue


def reserve_output(source: Path, folder: Path, extension: str) -> Path:
    """Atomically reserve a new name; only this process owns its empty file."""
    from .formats import VIDEO_FORMATS, IMAGE_FORMATS
    if extension not in {*VIDEO_FORMATS, *IMAGE_FORMATS, 'livp'}:
        raise ValueError('不支持的输出格式')
    folder.mkdir(parents=True, exist_ok=True)
    return reserve_named(folder, bounded_stem(source.stem, 160) + '_converted', '.' + extension)


def temporary_output(destination: Path) -> Path:
    return destination.with_name(f'.{uuid.uuid4().hex}.partial{destination.suffix}')
