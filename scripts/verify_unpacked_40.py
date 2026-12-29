"""Extract this project's public archive into a new, isolated local folder."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import time
import tempfile
import zipfile
from project_layout import DEV, RUN, DOCS, EXE_NAME, VERSION, ARCHIVE_NAME, RELEASE


def test():
    archive=RELEASE/ARCHIVE_NAME
    checksum=archive.with_suffix('.sha256').read_text(encoding='utf-8-sig').strip().split()[0]
    with archive.open('rb') as f:
        assert hashlib.file_digest(f,'sha256').hexdigest()==checksum
    parent=RUN/'temp'
    with tempfile.TemporaryDirectory(dir=parent,prefix='干净解压试用-') as temp:
        root=Path(temp)/'用户资料 & 本地解压 01'
        with zipfile.ZipFile(archive) as source:
            for name in source.namelist():
                path=PurePosixPath(name)
                assert path.parts[0]=='MediaForge' and '..' not in path.parts and ':' not in name
                assert not path.is_absolute() and (root/name).resolve().is_relative_to(root.resolve())
            source.extractall(root)
        portable=root/'MediaForge'
        assert (portable/EXE_NAME).is_file()
        assert not any((portable/n).exists() for n in ['data','output','logs','temp','运行数据','收款码'])
        for file in (DEV/'src').rglob('*.py'):
            assert file.read_bytes()==(portable/'源码'/file.relative_to(DEV)).read_bytes()
        clean=dict(os.environ,QT_PLUGIN_PATH='Z:/other/qt',QT_QPA_PLATFORM_PLUGIN_PATH='Z:/other/plugins',
                   QT_STYLE_OVERRIDE='not-on-this-pc',QT_QPA_PLATFORM='fake',LOCALAPPDATA=str(root/'本地配置'))
        clean.pop('PYTHONHOME',None)
        clean.pop('PYTHONPATH',None)
        start=time.monotonic()
        subprocess.run([sys.executable, str(DEV/'scripts/verify_portable.py'), '--folder', str(portable)],
                       env=clean, check=True, cwd=temp, timeout=185, stdout=subprocess.DEVNULL)
        result=json.loads((portable/'docs/成品启动验证.json').read_text(encoding='utf-8'))
        assert result['version']==VERSION and result['passed'] and result['exit_code']==0
        assert result['portable_media']['passed'] and result['desktop_workflow']['passed']
        assert Path(result['runtime_home']).resolve()==portable.resolve()
        assert not (portable/'data/instance.lock').exists()
        assert not (portable/'data/settings.json').exists()
        assert not list((portable/'temp').rglob('*.partial*'))
        result={'passed':True,'version':VERSION,'zip_sha256':checksum,'empty_profile':True,
                'source_equal':True,'no_development_path':True,'chinese_space_ampersand_directory':True,
                'elapsed_seconds':round(time.monotonic()-start,2),'quit_and_clean':True,
                'workflow':result['desktop_workflow'],'media':result['portable_media']}
    (DOCS/(VERSION.rsplit('.',1)[0]+'_全新解压验证.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Clean extraction, startup, batch and media passed',checksum)


if __name__=='__main__':
    test()
