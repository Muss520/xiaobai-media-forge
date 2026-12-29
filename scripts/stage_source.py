"""Stage a reproducible public source tree without files from a live installation."""
from pathlib import Path
import shutil
import sys

from project_layout import DEV, DOCS, EXE_NAME, VERSION

SERIES = VERSION.rsplit('.',1)[0]
SCRIPTS = {
    'archive.py','make_version_info.py','project_layout.py','prune_bundle.py','stage_source.py',
    'make_companion_sounds.py','verify_portable.py','verify_moved.py','verify_compiled_36.py',
    'verify_36_ui.py','verify_37_ui.py','verify_38_ui.py','verify_40_ui.py','verify_delivery_40.py',
    'verify_stress_40.py','verify_unpacked_40.py','verify_polish_40.py',
}
DOCUMENTS = {'使用说明.txt', 'LICENSE.txt', f'{SERIES}_验收报告.md'}
STANDARD = {'build.ps1','requirements.lock.txt','requirements-dev.lock.txt','pytest.ini'}


def transfer(root, path, dst):
    if not path.resolve().is_relative_to(root.resolve()) or path.is_symlink():
        raise RuntimeError('The source tree contains a link: '+path.name)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path,dst)


def stage(folder):
    if (folder.parent != (DEV/'build'/'staging').resolve() or not (folder/EXE_NAME).is_file()
            or not (folder/'_internal'/'python312.dll').is_file()):
        raise ValueError('Expected a newly built PyInstaller output folder')
    source=folder/'源码'
    if source.exists():
        raise ValueError('Use a fresh staging directory for each build')
    for name in STANDARD:
        transfer(DEV,DEV/name,source/name)
    for path in (DEV/'src').rglob('*.py'):
        transfer(DEV,path,source/path.relative_to(DEV))
    for path in (DEV/'tests').glob('*.py'):
        transfer(DEV,path,source/path.relative_to(DEV))
    for path in (DEV/'tests/artifacts/live-reference').iterdir():
        if path.is_file() and path.suffix.lower() in {'.heic','.mov','.jpg'}:
            transfer(DEV,path,source/path.relative_to(DEV))
    for script in SCRIPTS:
        transfer(DEV, DEV/'scripts'/script,source/'scripts'/script)
    for name in ['ffmpeg-manifest.json','exiftool-manifest.json']:
        transfer(DEV,DEV/'tools'/name,source/'tools'/name)
    for path in (DEV/'assets').rglob('*'):
        if path.is_file() and path.suffix.lower() in {'.ico','.png','.svg','.wav','.json'}:
            transfer(DEV,path,source/path.relative_to(DEV))
    # The large font and multimedia engines are already in _internal.
    for name in DOCUMENTS:
        transfer(DOCS,DOCS/name,source/'docs'/name)
        if name.endswith('.txt'):
            for dst in [source,folder]:
                transfer(DOCS,DOCS/name,dst/name)
    for dst in [folder,source,source/'docs']:
        shutil.copytree(DOCS/'licenses',dst/'licenses',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    print('Assembled application, tests and documented dependencies in clean staging.')


if __name__=='__main__':
    stage(Path(sys.argv[1]).resolve())
