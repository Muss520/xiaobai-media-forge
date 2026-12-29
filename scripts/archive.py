"""Package only freshly staged files. No user data is read from the live copy."""
from pathlib import Path
import hashlib
import sys
from tempfile import TemporaryDirectory
import zipfile
from project_layout import DEV, EXE_NAME, NAME, RELEASE, ARCHIVE_NAME


def create(folder, destination):
    if folder != (DEV/'build/staging'/NAME).resolve() or destination != (RELEASE/ARCHIVE_NAME).resolve():
        raise RuntimeError('Only the project staging folder can be published')
    for rel in [EXE_NAME, '兼容启动.cmd','源码/build.ps1','_internal/python312.dll',
                '_internal/PySide6/plugins/platforms/qwindows.dll', '使用说明.txt']:
        if not (folder/rel).is_file():
            raise FileNotFoundError(rel)
    with TemporaryDirectory(prefix='release-', dir=destination.parent) as scratch:
        temp = Path(scratch)/destination.name
        with zipfile.ZipFile(temp, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in sorted(folder.rglob('*')):
                rel = path.relative_to(folder)
                if path.is_symlink() or path.is_junction() or not path.resolve().is_relative_to(folder):
                    raise ValueError('Unexpected link in release: '+str(rel))
                if not path.is_file() or {'__pycache__','.pytest_cache'}.intersection(rel.parts):
                    continue
                if rel.parts[0] not in {'_internal', '源码', 'licenses', EXE_NAME, '兼容启动.cmd', '使用说明.txt', 'LICENSE.txt'}:
                    raise ValueError('Unexpected file in staging: '+str(rel))
                archive.write(path,'MediaForge/'+rel.as_posix())
        with zipfile.ZipFile(temp) as archive:
            bad=archive.testzip()
            if bad:
                raise IOError('ZIP data error for '+bad)
        with temp.open('rb') as f:
            digest = hashlib.file_digest(f, 'sha256').hexdigest()
        temp.with_suffix('.sha256').write_text(f'{digest}  {destination.name}\n', encoding='utf-8')
        temp.replace(destination)
        temp.with_suffix('.sha256').replace(destination.with_suffix('.sha256'))
    print(f'ZIP ready: {destination.name} ({destination.stat().st_size / 1024 / 1024:.1f} MiB)')


if __name__=='__main__':
    create(*(Path(p).resolve() for p in sys.argv[1:3]))
