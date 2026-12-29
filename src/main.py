import logging
from logging.handlers import RotatingFileHandler
import sys
from mediaforge.paths import setup_paths,runtime_home,resource_home
from mediaforge.product import NAME,VERSION


def main():
    try:
        return run()
    except Exception as error:
        logging.exception('启动失败')
        if sys.platform == 'win32':
            from ctypes import windll
            windll.user32.MessageBoxW(
                None, f'{error}\n请先完整解压 ZIP，再打开 MediaForge 文件夹中的程序。', NAME + ' · 无法启动', 0x10)
        return 1


def run():
    root = setup_paths()
    handler = RotatingFileHandler(runtime_home() / 'logs' / 'mediaforge.log', maxBytes=2_000_000,
                                  backupCount=3, encoding='utf-8')
    logging.basicConfig(handlers=[handler], level=logging.INFO,
                        format='%(asctime)s %(levelname)s %(message)s')
    logging.info('加载桌面组件；运行数据=%s；系统=%s', runtime_home(), sys.getwindowsversion() if sys.platform == 'win32' else sys.platform)
    from mediaforge.compatibility import prepare_qt
    safe_mode = '--safe-mode' in sys.argv
    prepare_qt(safe_mode)
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtGui import QFont, QIcon
    app = QApplication(sys.argv)
    from mediaforge.motion import ScrollGuard
    app.scroll_guard = ScrollGuard(app)
    app.installEventFilter(app.scroll_guard)
    logging.info('桌面组件已就绪')
    app.setApplicationName(NAME)
    app.setOrganizationName('MediaForge')
    app.setFont(QFont('Microsoft YaHei UI', 10))
    try:
        icon = resource_home() / 'assets' / 'mediaforge.ico'
        if not icon.exists():
            from pathlib import Path
            icon = Path(getattr(sys, '_MEIPASS', root)) / 'assets' / 'mediaforge.ico'
        if icon.exists():
            app.setWindowIcon(QIcon(str(icon)))
        def exception_hook(kind, value, traceback):
            logging.error('未处理异常', exc_info=(kind, value, traceback))
            QMessageBox.critical(None, '程序错误', f'{value}\n详细记录已保存到软件日志。')
        sys.excepthook = exception_hook
        from mediaforge.controller import AppController, SingleInstance
        diagnostic='--verify-startup' in sys.argv
        from pathlib import Path
        from PySide6.QtCore import QTimer
        paths = [Path(arg).absolute() for arg in sys.argv[1:]
                 if arg and not arg.startswith('-') and not arg.startswith(('\\\\', '//'))]
        instance = SingleInstance(root, paths=paths)
        if not instance.primary and not diagnostic:
            return 0
        controller = AppController(app, safe_mode=safe_mode, settings_path=runtime_home()/'data'/'diagnostic-settings.json' if diagnostic else None)
        instance.activated.connect(controller.show_window)
        instance.files_requested.connect(controller.open_external)
        if paths and not diagnostic:
            QTimer.singleShot(0, lambda: controller.open_external(paths))
        window = controller.window
        window.show()
        logging.info('%s %s 启动；工作目录=%s',NAME,VERSION,root)
        if '--verify-compatibility' in sys.argv and safe_mode:
            from mediaforge.system_check import verify_compatibility
            verify_compatibility(controller)
        elif '--verify-startup' in sys.argv:
            from mediaforge.diagnostics import schedule_startup_check
            schedule_startup_check(app, window)
        result = app.exec()
        if instance:instance.close()
        logging.info('软件已退出')
        return result
    except Exception as error:
        logging.exception('窗口初始化失败')
        QMessageBox.critical(None, '无法启动', f'{error}\n请完整解压软件。完全退出后，可以运行同目录的「兼容启动.cmd」重试。')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
