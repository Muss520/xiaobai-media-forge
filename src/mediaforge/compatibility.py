"""Early startup helpers. Keep this module independent of any Qt imports."""
import os
from pathlib import Path
import sys


def prepare_qt(safe=False, *, bundle=None, environment=None):
    """Keep global Qt/Anaconda plugin settings out of this Windows distribution."""
    env = os.environ if environment is None else environment
    if bundle is None and sys.platform == 'win32' and getattr(sys, 'frozen', False):
        bundle = Path(sys._MEIPASS)
    if bundle is not None:
        plugins = Path(bundle) / 'PySide6' / 'plugins'
        if not (plugins / 'platforms' / 'qwindows.dll').is_file():
            raise RuntimeError('缺少 Windows 界面组件 qwindows.dll。请重新完整解压发布包。')
        for key in ('QT_STYLE_OVERRIDE', 'QT_QPA_PLATFORMTHEME', 'QT_QPA_GENERIC_PLUGINS',
                    'QT_PLUGIN_PATH', 'QT_QPA_PLATFORM_PLUGIN_PATH', 'QT_QPA_PLATFORM'):
            env.pop(key, None)
        env['QT_PLUGIN_PATH'] = str(plugins)
        env['QT_QPA_PLATFORM_PLUGIN_PATH'] = str(plugins / 'platforms')
        env['QT_QPA_PLATFORM'] = 'windows'
    if safe:
        for key in ('QT_SCALE_FACTOR', 'QT_SCREEN_SCALE_FACTORS', 'QT_FONT_DPI',
                    'QT_DEVICE_PIXEL_RATIO', 'QT_AUTO_SCREEN_SCALE_FACTOR'):
            env.pop(key, None)
        env['QT_OPENGL'] = 'software'
        env['QT_QUICK_BACKEND'] = 'software'


def explain_system_error(error):
    """Suggest local recovery without hiding the underlying OS error."""
    code = getattr(error, 'winerror', None)
    advice = {
        2: '文件已被移走，或内置组件不完整。请检查文件并重新完整解压软件。',
        3: '找不到目录，请检查移动磁盘或共享文件夹是否连接。',
        5: '当前用户没有权限，请换到可读写的本地文件夹。',
        32: '文件正在被占用，请关闭使用该文件的其他程序再重试。',
        33: '文件被锁定，请关闭使用它的程序后重试。',
        112: '磁盘可用空间不足，请释放空间或换一个保存位置。',
        126: '组件加载失败，请重新完整解压，并通过兼容启动检查环境。',
        193: '系统无法加载此程序，请核对 Windows 位数及软件文件完整性。',
        206: '路径过长，请缩短文件名或选择层级更浅的输出目录。',
        225: '系统阻止了此文件，请检查 Windows 安全中心的保护历史记录。',
        623: '系统未能启动内置工具，请重启 Windows 后在本地文件夹运行兼容性自检。',
        740: '系统要求提升权限，请检查文件属性中的兼容性设置及组织策略。',
    }.get(code)
    return f'{advice}\n{error}' if advice else str(error)
