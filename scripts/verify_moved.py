from project_layout import DEV,PROJECT,RUN,DOCS,PORTABLE,RELEASE,EXE_NAME
"""Verify the complete portable folder without locating the project marker."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

root = Path(__file__).resolve().parents[1]
with TemporaryDirectory(prefix='portable-move-', dir=RUN / 'temp') as scratch:
    moved = Path(scratch) / 'MediaForge'
    assert moved.resolve().is_relative_to((RUN / 'temp').resolve())
    shutil.copytree(PORTABLE, moved, ignore=shutil.ignore_patterns('data','logs','temp','output','__pycache__'))
    subprocess.run([sys.executable, str(root / 'scripts' / 'verify_portable.py'), '--folder', str(moved)], check=True)
    result = json.loads((moved / 'docs' / '成品启动验证.json').read_text(encoding='utf-8'))
    settings = json.loads((moved / 'data' / 'diagnostic-settings.json').read_text(encoding='utf-8'))
    assert Path(settings['output']).resolve() == (moved / 'output').resolve()
    assert (moved / 'logs' / 'mediaforge.log').exists()
    assert (moved / 'temp').is_dir()
    assert Path(result['runtime_home']).resolve()==moved.resolve()
    result['local_config_logs_temp'] = True
    assert (moved / '兼容启动.cmd').is_file()
    config = moved / 'data' / 'settings.json'
    assert not config.exists(), '移动测试目录不应复制原有配置'
    original = b'{"partial":'
    config.write_bytes(original)
    clean = dict(os.environ, QT_QPA_PLATFORM='missing-platform', QT_STYLE_OVERRIDE='unknown',
                 QT_PLUGIN_PATH='Z:/foreign-qt', QT_QPA_PLATFORM_PLUGIN_PATH='Z:/plugins',
                 QT_SCALE_FACTOR='3', PATH=os.environ['SystemRoot'] + r'\System32')
    clean.pop('PYTHONPATH', None)
    subprocess.run([str(moved / EXE_NAME), '--safe-mode', '--verify-compatibility'],
                   env=clean, cwd=RUN / 'temp', check=True, timeout=90)
    report = json.loads((moved / 'logs' / 'compatibility.json').read_text(encoding='utf-8'))
    assert all(report[key] for key in ('safe_mode', 'visible', 'no_audio', 'no_gpu_probe', 'no_pet')), report
    assert len(report['checks']) >= 7 and all(f['ok'] for f in report['checks']), report
    assert config.read_bytes() == original
    result['safe_mode_conflicting_qt'] = report
    # Simulate an unwritable install data path without changing host ACLs.
    blocked = Path(scratch) / 'BlockedMediaForge'
    shutil.copytree(PORTABLE, blocked, ignore=shutil.ignore_patterns('data','logs','temp','output'))
    (blocked / 'data').write_text('keep', encoding='utf-8')
    profile = Path(scratch) / 'Profile'
    env = dict(os.environ, LOCALAPPDATA=str(profile))
    subprocess.run([sys.executable, str(root / 'scripts' / 'verify_portable.py'), '--folder', str(blocked)], env=env, check=True)
    fallback = json.loads((blocked / 'docs' / '成品启动验证.json').read_text(encoding='utf-8'))
    actual = Path(fallback['runtime_home'])
    assert actual.is_relative_to(profile) and (actual/'logs'/'mediaforge.log').is_file()
    settings = json.loads((actual/'data'/'diagnostic-settings.json').read_text(encoding='utf-8'))
    assert Path(settings['output']) == actual/'output'
    assert (blocked/'data').read_text(encoding='utf-8') == 'keep'
    result['blocked_install_uses_profile'] = True
    (DOCS / '移动目录验证.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
print('Relocation and local configuration verification passed')
