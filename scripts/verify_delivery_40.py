"""Validate file membership, bytes, Win64 runtime, resources and release identity."""
from pathlib import Path, PurePosixPath
import hashlib
import json
import sys
import zipfile
import pefile
from PIL import Image
import zxingcpp

from project_layout import DEV, DOCS, RELEASE, PROJECT, PORTABLE, NAME, VERSION, EXE_NAME, ARCHIVE_NAME
from stage_source import DOCUMENTS
from mediaforge.product import AUTHOR


def fingerprint(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def verify_executable():
    exe=PORTABLE/EXE_NAME
    with pefile.PE(str(exe)) as binary:
        assert binary.FILE_HEADER.Machine == 0x8664
        props = {key:value.decode('utf-8') for infos in binary.FileInfo for info in infos
                 for table in getattr(info,'StringTable',[]) for key,value in table.entries.items()}
    for key,value in {'ProductName':NAME,'CompanyName':AUTHOR,'ProductVersion':VERSION,
                      'OriginalFilename':EXE_NAME,'FileDescription':NAME}.items():
        assert props[key.encode()]==value,key
    for relative in ['python312.dll','VCRUNTIME140.dll','VCRUNTIME140_1.dll',
                     'PySide6/MSVCP140.dll','PySide6/MSVCP140_1.dll','PySide6/MSVCP140_2.dll',
                     'PySide6/Qt6Core.dll','PySide6/Qt6Gui.dll','PySide6/Qt6Widgets.dll',
                     'PySide6/plugins/platforms/qwindows.dll','tools/ffmpeg.exe','tools/ffprobe.exe',
                     'tools/exiftool.exe']:
        p=PORTABLE/'_internal'/relative
        with pefile.PE(str(p),fast_load=True) as binary:
            assert binary.FILE_HEADER.Machine == 0x8664, relative
    return fingerprint(exe)


def qr_checks():
    codes=json.loads((DEV/'assets/support/manifest.json').read_text(encoding='utf-8'))['codes']
    def decode(path):
        with Image.open(path) as image:
            return {hashlib.sha256(value.bytes).hexdigest() for value in zxingcpp.read_barcodes(image)}
    for item in codes:
        asset=item['asset']
        original=PROJECT/'收款码'/item['original']
        if original.is_file():
            assert fingerprint(original)==item['source_sha256']
            assert item['payload_sha256'] in decode(original)
        for path in [DEV/'assets/support'/asset, PORTABLE/'_internal/assets/support'/asset,
                     PORTABLE/'源码/assets/support'/asset]:
            assert fingerprint(path)==item['asset_sha256'], path.name
            assert item['payload_sha256'] in decode(path)
        assert item['payload_sha256'] in decode(DOCS/('成品收款码_'+Path(asset).stem+'.png'))
    assert codes[0]['payload_sha256'] in decode(DOCS/'成品放大二维码.png')
    return len(codes)


def check_archive():
    bundle=RELEASE/ARCHIVE_NAME
    digest=fingerprint(bundle)
    assert bundle.with_suffix('.sha256').read_text(encoding='utf-8-sig').strip()==digest+'  '+ARCHIVE_NAME
    stage=DEV/'build'/'staging'/NAME
    expected={p.relative_to(stage).as_posix() for p in stage.rglob('*') if p.is_file()
              and not {'__pycache__','.pytest_cache'}.intersection(p.parts)}
    verified=set()
    with zipfile.ZipFile(bundle) as z:
        for record in z.infolist():
            parts=PurePosixPath(record.filename).parts
            assert parts[0]=='MediaForge' and len(parts)>1 and '..' not in parts
            name='/'.join(parts[1:])
            assert name not in verified and name in expected, name
            assert parts[1] in {EXE_NAME,'使用说明.txt','LICENSE.txt','兼容启动.cmd','licenses','_internal','源码'}
            assert not name.lower().endswith(('.pyc','/settings.json','/diagnostic-settings.json','.partial'))
            if name.lower().endswith('.log'):
                # Static NMEA fixtures distributed with ExifTool. No application logs.
                assert name in {'_internal/tools/exiftool_files/t/images/'+n for n in
                                ('Geotag.log','Geotag2.log','Geotag3.log')}
            if name.startswith('源码/docs/') and not name.startswith('源码/docs/licenses/'):
                assert '/'.join(parts[3:]) in DOCUMENTS
            if name.startswith('源码/tests/artifacts/'):
                assert name in {'源码/tests/artifacts/live-reference/keyPhoto.heic',
                                '源码/tests/artifacts/live-reference/pairedVideo.mov'}
            assert not ('zxing' in name.lower() and name.endswith(('.dll','.pyd')))
            with z.open(record) as f:
                actual=hashlib.file_digest(f,'sha256').hexdigest()
            assert actual==fingerprint(stage/name)==fingerprint(PORTABLE/name),name
            if parts[1]=='源码' and parts[2] in {'src','tests','scripts','assets','tools'}:
                assert actual==fingerprint(DEV/Path(*parts[2:])), name
            verified.add(name)
    assert verified==expected
    for p in (DEV/'src').rglob('*.py'):
        assert '源码/'+p.relative_to(DEV).as_posix() in verified
    assert not any(p.name.lower() in {'icuuc.dll','icuin.dll','icudt78.dll','qpdf.dll','qt6pdf.dll'}
                   for p in (PORTABLE/'_internal').rglob('*.dll'))
    return digest,len(verified),bundle.stat().st_size


def main():
    version=VERSION.rsplit('.',1)[0]
    assert json.loads((DOCS/(version+'_冻结代码校验.json')).read_text(encoding='utf-8'))['passed']
    for name in ('成品启动验证.json','移动目录验证.json'):
        result=json.loads((DOCS/name).read_text(encoding='utf-8'))
        assert result['passed'] and result['version']==VERSION and result['exit_code']==0
        assert result['gameplay_and_cleanup'] and result['match_and_switch']
        assert all(result['desktop_workflow'][key] for key in (
            'selected_only_exported', 'feed_review_cancel', 'original_result_viewer', 'preview_pixels_per_file'))
        assert result['portable_media']['passed']
    assert result['local_config_logs_temp'] and result['blocked_install_uses_profile']
    assert all(check['ok'] for check in result['safe_mode_conflicting_qt']['checks'])
    exe_hash=verify_executable()
    count=qr_checks()
    digest,files,size=check_archive()
    summary={'version':VERSION,'passed':True,'exe_sha256':exe_hash,'zip_sha256':digest,
             'size_bytes':size,'files_identical':files,'source_consistent':True,
             'runtime_x64':True,'qr_codes_rendered':count,'archive_from_clean_staging':True}
    (DOCS/(version+'_发布包校验.json')).write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print('Verified release:',files,'files,',size,'bytes, SHA256',digest)


if __name__=='__main__':
    main()
