def sketch_mark():
    import sys
    from pathlib import Path
    from PySide6.QtGui import QPixmap
    from PySide6.QtCore import Qt
    from .paths import app_home,resource_home
    return QPixmap(str(resource_home()/'assets/mediaforge.png')).scaled(52,52,Qt.KeepAspectRatio,Qt.FastTransformation)


def setup_fonts():
    import sys
    from pathlib import Path
    from PySide6.QtGui import QFontDatabase
    from .paths import app_home,resource_home
    base = resource_home()
    font = base / 'assets' / 'NotoSansCJKsc-Regular.otf'
    if font.exists():
        QFontDatabase.addApplicationFont(str(font))


from PySide6.QtWidgets import QTabBar
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPainter, QColor, QPen, QFont


class SideTabs(QTabBar):
    def tabSizeHint(self, index):
        width=getattr(self,'preferred_width',120)
        lines=2 if index==2 and width-55<self.fontMetrics().horizontalAdvance('Live Photo') else 1
        return QSize(width,max(getattr(self,'preferred_height',70),self.fontMetrics().height()*lines+24))

    def set_dimensions(self,width,height):
        self.preferred_width=width; self.preferred_height=height
        # On contraction QTabWidget can reuse an old, wider tabSizeHint.
        # Constrain both bounds before it recalculates the adjacent splitter.
        self.setFixedWidth(width)
        self.updateGeometry()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        for i in range(self.count()):
            rect = self.tabRect(i).adjusted(0, 3, -9, -3)
            selected = i == self.currentIndex()
            from PySide6.QtCore import QRectF
            from .icons import draw_glyph
            active = selected or rect.contains(self.mapFromGlobal(self.cursor().pos()))
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor('#e3e3e3' if selected else '#eeeeee' if active else '#f7f7f7'))
            painter.drawRoundedRect(rect,8,8)
            if selected and self.hasFocus():
                painter.setPen(QPen(QColor('#636363'),1,Qt.DashLine))
                painter.setBrush(Qt.NoBrush)
                painter.drawRoundedRect(rect.adjusted(3,3,-3,-3),6,6)
            tone='#181818' if selected else '#575757'
            label = ['视频', '图片', 'Live Photo'][i]
            fm=painter.fontMetrics()
            use_icon = rect.width() >= fm.horizontalAdvance(label)+46
            if use_icon:
                draw_glyph(painter,('film','photo','live')[i],
                           QRectF(rect.left()+12,rect.center().y()-9,19,19),tone)
            elif i==2 and fm.horizontalAdvance(label)+8>rect.width():
                label='Live\nPhoto' if fm.horizontalAdvance('Photo')+4<=rect.width() else 'Live'
            painter.setPen(QColor(tone))
            if use_icon:
                painter.drawText(rect.adjusted(40,0,-3,0),Qt.AlignVCenter|Qt.AlignLeft,label)
            else:
                painter.drawText(rect,Qt.AlignCenter,label)
        painter.end()


STYLE = '''
QWidget { background: #f7f7f7; color: #202020; font-family: "Noto Sans CJK SC", "Microsoft YaHei UI", "Segoe UI"; font-size: 13px; }
QMainWindow { background: #f5f5f5; }
QLabel#brand { font-size: 25px; font-weight: 600; color: #171717; }
QLabel#tagline, QLabel#muted { color: #606060; }
QLabel#tagline { font-size: 12px; }
QLabel#taskDetails { background: #ededed; border: 1px solid #d8d8d8; border-radius: 8px; padding: 10px 14px; color: #6b6b6b; line-height: 1.6; }
QLabel#sectionTitle { font-size: 17px; font-weight: 600; }
QLabel#badge { background: transparent; color: #636363; border: 1px solid #b7b7b7; border-radius: 3px; padding: 6px 12px; }
QLabel#dropHint { background: #ffffff; border: 1px dashed #979797; border-radius: 10px; padding: 8px; color: #5d5d5d; font-size: 15px; }
QPushButton, QToolButton { background: #ffffff; border: 1px solid #d0d0d0; border-radius: 7px; padding: 8px 12px; }
QPushButton:hover, QToolButton:hover { background: #ececec; border-color: #616161; }
QPushButton:pressed { background: #e1e1e1; }
QPushButton:disabled { background: #f5f5f5; color: #bfbfbf; border-color: #dbdbdb; }
QPushButton#primary { background: #202020; color: #ffffff; border: 1px solid #202020; min-width: 110px; }
QPushButton#primary:hover { background: #535353; }
QPushButton#primary:disabled { background: #e0e0e0; color: #656565; border-color: #e0e0e0; }
QPushButton#danger { color: #5b5b5b; }
QPushButton#headerAction { border:1px solid transparent; padding:5px 8px; background:transparent; color:#343434; }
QPushButton#headerAction:hover, QPushButton#headerAction:pressed { background:#e8e8e8; }
QPushButton#headerAction:focus { border:1px solid #777777; }
QListWidget { background:#ffffff; border:1px solid #dcdcdc; border-radius:8px; outline:none; }
QListWidget::item:selected { background:#e9e9e9; color:#1c1c1c; }
QListWidget:focus { border:1px solid #6a6a6a; }
QTabBar::tab:!selected:hover { background:#efefef; }
QToolButton#advancedToggle { text-align: left; background: transparent; border: none; border-bottom: 1px solid #d1d1d1; border-radius: 0; padding: 12px 0; color: #6b6b6b; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox { background: #ffffff; border: 1px solid #cdcdcd; border-radius: 5px; padding: 5px 8px; min-height: 24px; }
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border-color: #585858; }
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled { color: #b4b4b4; border-color: #dcdcdc; }
QComboBox QAbstractItemView { background: #ffffff; selection-background-color: #e3e3e3; selection-color: #242424; border: 1px solid #bcbcbc; }
QGroupBox { background: #f8f8f8; border: 1px solid #d8d8d8; border-radius: 8px; margin-top: 12px; padding-top: 12px; }
QGroupBox::title { subcontrol-origin: margin; left: 13px; padding: 0 5px; color: #727272; }
QCheckBox { spacing: 7px; }
QCheckBox::indicator { width: 15px; height: 15px; border: 1px solid #a4a4a4; border-radius: 2px; background: #ffffff; }
QCheckBox::indicator:checked { background: #676767; border: 1px solid #676767; }
QCheckBox::indicator:disabled { background: #e0e0e0; border-color: #cecece; }
QTabWidget::pane { border: none; padding-top: 12px; }
QTabBar::tab { background: transparent; border-bottom: 1px solid #cfcfcf; padding: 12px 26px; color: #626262; font-size: 15px; }
QTabBar::tab:selected { color: #333333; border-bottom: 2px solid #595959; }
QTabBar::tab:hover { color: #575757; }
QTabWidget#infoTabs::pane { padding-top: 4px; }
QTabWidget#mediaTabs::pane { padding:0; }
QTabWidget#taskTabs::pane { padding-top: 2px; }
QTabBar#playTabs::tab { padding:6px 8px; border:none; }
QTabWidget#settingsTabs QTabBar::tab { padding:9px 14px; }
QTabWidget#settingsTabs QTabBar::tab:selected { color:#171717; font-weight:600; border-bottom:2px solid #191919; }
QTabWidget#settingsTabs::pane { padding-top:6px; }
QTabBar#playTabs::tab:selected { color:#171717; border-bottom:2px solid #222222; }
QTabWidget#taskTabs QTabBar::tab { padding:5px 12px; }
QTabWidget#infoTabs QTabBar::tab { padding:6px 16px; color:#646464; }
QTabWidget#infoTabs QTabBar::tab:selected { font-weight:600; color:#191919; border-bottom:2px solid #191919; }
QWidget#infoSurface QPushButton { padding:5px 10px; }
QWidget#infoSurface QCheckBox { spacing:5px; }
QWidget#infoSurface QLabel#metadataPending { padding:3px 8px; border-radius:5px; }
QTableWidget { background: #ffffff; alternate-background-color: #f5f5f5; border: 1px solid #d8d8d8; border-radius: 8px; gridline-color: #e1e1e1; selection-background-color: #e2e2e2; selection-color: #242424; }
QTableWidget::item { padding: 8px; border-bottom: 1px solid #e4e4e4; }
QHeaderView::section { background: #ededed; color: #505050; padding: 7px 6px; border: none; border-bottom: 1px solid #d1d1d1; }
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { background: #f5f5f5; width: 7px; margin: 0; }
QScrollBar::handle:vertical { background: #c0c0c0; border-radius: 2px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: #f5f5f5; height: 7px; }
QScrollBar::handle:horizontal { background: #c0c0c0; border-radius: 2px; min-width: 30px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QProgressBar { background: #e3e3e3; color: #242424; border: none; border-radius: 2px; text-align: center; min-height: 8px; }
QProgressBar::chunk { background: #343434; border-radius: 2px; }
QToolTip { background: #f8f8f8; color: #242424; border: 1px solid #b2b2b2; padding: 6px; }
QSplitter::handle { background: #d8d8d8; width: 1px; }
QMenu { background: #ffffff; border: 1px solid #b6b6b6; }
QMenu::item:selected { background: #dfdfdf; }
'''

STYLE += """
QFrame#dropPanel { background:#ffffff; border:1px dashed #a7a7a7; border-radius:14px; }
QFrame#dropPanel[receiving="true"] { background:#ebebeb; border:2px dashed #292929; }
QFrame#dropPanel QLabel { background:transparent; }
QLabel#dropTitle { font-size:21px; font-weight:600; color:#171717; margin-top:4px; }
QLabel#smallNote { color:#656565; font-size:13px; margin-top:8px; }
QWidget#wizardOptions { background:#ffffff; border-radius:9px; border:1px solid #dcdcdc; }
QWidget#wizardOptions QWidget { background:transparent; }
QWidget#wizardOptions QComboBox, QWidget#wizardOptions QSpinBox, QWidget#wizardOptions QDoubleSpinBox, QWidget#wizardOptions QPushButton { background:#fcfcfc; }
QWidget#wizardOptions QComboBox QAbstractItemView { background:#ffffff; }
QLabel#metadataPending { background:#ededed; color:#535353; border-radius:5px; padding:3px 10px; }
QLabel#batchSummary { color:#272727; font-weight:500; }
QLabel#mediaGroupTitle { color:#252525; font-weight:600; padding:6px 0px; border-bottom:1px solid #dedede; }
QPushButton#batchTool { padding:5px 10px; }
QPushButton#modeButton { padding:7px 12px; }
QLabel#simpleDrop { color: #616161; background: #fafafa; border: 1px dashed #aaaaaa; border-radius: 16px; padding: 16px; font-size: 18px; }
QDialog#batchReview QPushButton#primary { min-width:52px; }
QDialog#batchReview QPushButton { padding-left:9px; padding-right:9px; }
QPlainTextEdit#recordInfo { background:#f1f1f1; border:1px solid #d7d7d7; border-radius:7px; padding:5px; }
QPlainTextEdit#recordInfo:focus { border-color:#666; }
QListView#feedFiles { background:#fff; border:1px solid #d6d6d6; border-radius:8px; padding:4px; outline:none; color:#222; }
QListView#feedFiles:focus { border-color:#595959; }
QListWidget#simpleFiles { background:#ffffff; border:1px solid #d6d6d6; border-radius:7px; padding:3px; }
QListWidget#simpleFiles { color: #242424; selection-background-color: #e0e0e0; selection-color: #232323; outline: none; }
QListWidget#simpleFiles::item:selected { color: #232323; background: #e0e0e0; border-radius: 6px; }
QListWidget#simpleFiles::item { padding: 12px 8px; border-bottom: 1px solid #e0e0e0; }
QDialog { background: #f5f5f5; }
QPushButton#modeButton { min-width: 84px; }
QPushButton#modeButton:checked { background: #222222; color: #fdfdfd; border-color: #222222; }
QLabel#customSummary { background: #e9e9e9; border-left: 2px solid #797979; padding: 12px; color: #5b5b5b; }
QLabel#inlineError { color: #333333; }
QLabel#taskDetail { color: #616161; }
QLabel#taskDetail[error="true"] { color: #333333; }
QLabel#wizardSteps { color: #5c5c5c; padding: 8px 0; }
QLabel#dropHint[receiving="true"] { background: #e1e1e1; border: 2px dashed #797979; }
"""

STYLE += 'QLabel#simpleDrop[receiving="true"] { background: #e3e3e3; border: 2px dashed #797979; }'


def presentation_style(preferences):
    import sys
    from pathlib import Path
    from .paths import app_home,resource_home
    base=resource_home()/'assets'
    down=(base/'chevron-down.svg').as_posix()
    up=(base/'chevron-up.svg').as_posix()
    check=(base/'check.svg').as_posix()
    left=(base/'chevron-left.svg').as_posix();right=(base/'chevron-right.svg').as_posix()
    size=preferences.get('font_points',12)
    compact=preferences.get('density')=='compact'
    padding=6 if compact else 8
    return STYLE+f'''
QWidget {{ font-size:{size}pt; }}
QLabel#sectionTitle {{ font-size:{min(20,size+1)}pt; }}
QLabel#dropTitle {{ font-size:{min(23,size+4)}pt; }}
QTabBar::tab {{ font-size:{max(12,min(16,size-1))}pt; }}
QTabWidget#infoTabs QTabBar::tab {{ padding:4px 13px; }}
QLabel {{ background:transparent; }}
QPushButton, QToolButton {{ padding:{padding}px 12px; }}
QComboBox {{ padding-right:4px; }}
QComboBox::drop-down {{ subcontrol-origin:border; subcontrol-position:top right; width:26px; border:none; background:transparent; }}
QComboBox::down-arrow {{ image:url("{down}"); width:14px; height:14px; }}
QSpinBox, QDoubleSpinBox {{ padding-right:28px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-origin:border; subcontrol-position:top right; width:24px; height:18px; border:none; background:transparent; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-origin:border; subcontrol-position:bottom right; width:24px; height:18px; border:none; background:transparent; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image:url("{up}"); width:12px; height:12px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image:url("{down}"); width:12px; height:12px; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {{ background:#e7e7e7; }}
QCheckBox::indicator:checked {{ image:url("{check}"); }}
QTabBar QToolButton {{ padding:0; width:22px; border:none; background:#f5f5f5; border-radius:0; }}
QTabBar QToolButton::left-arrow {{ image:url("{left}"); width:14px; height:14px; }}
QTabBar QToolButton::right-arrow {{ image:url("{right}"); width:14px; height:14px; }}
QSlider::groove:horizontal {{ height:4px; background:#d8d8d8; border-radius:2px; }}
QSlider::sub-page:horizontal {{ background:#616161; border-radius:2px; }}
QSlider::handle:horizontal {{ width:16px; margin:-6px 0; background:#ffffff; border:1px solid #616161; border-radius:8px; }}
QSlider::handle:horizontal:hover {{ background:#e7e7e7; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background:transparent; }}
QGroupBox {{ border:none; border-top:1px solid #d8d8d8; border-radius:0; background:transparent; margin-top:16px; padding-top:16px; }}
QGroupBox::title {{ background:#f5f5f5; subcontrol-origin:margin; left:0; padding:0 6px 0 0; color:#5c5c5c; }}
QMenu {{ padding:6px; border-radius:8px; }}
QMenu::item {{ padding:9px 22px 9px 12px; min-height:22px; border-radius:4px; }}
QMenu::item:selected {{ background:#e5e5e5; color:#242424; }}
QMenu::item:disabled {{ color:#a4a4a4; }}
QMenu::separator {{ height:1px; background:#d8d8d8; margin:5px 8px; }}
QTableWidget {{ border-radius:0; }}
QSplitter::handle {{ background:transparent; width:8px; }}
QSplitter::handle:hover {{ background:#dfdfdf; }}
'''

STYLE += """
QFrame#authorCard, QFrame#supportCard { background:#ffffff; border:1px solid #d8d8d8; border-radius:10px; }
QFrame#authorCard QLabel, QFrame#supportCard QLabel { border:none; background:transparent; }
QLabel#authorTitle { font-weight:600; }
QLabel#wechatHeading { color:#333333; font-weight:600; }
QLabel#alipayHeading { color:#333333; font-weight:600; }
QPushButton#qrPreview { background:white; padding:0; border:1px solid #dcdcdc; border-radius:6px; }
QPushButton#qrPreview:hover { border-color:#929292; }
QPushButton:focus, QToolButton:focus { border:1px solid #686868; }
QPushButton#primary:focus { border:2px solid #919191; }
QTabBar::tab:focus { color:#242424; }
QGroupBox#parameterSection { border:none; background:transparent; margin:0; padding:0; }
QLabel#parameterHeading { color:#5c5c5c; font-weight:500; border-bottom:1px solid #d8d8d8; padding:8px 0; }
QFrame#informationCard { background:#ffffff; border:1px solid #dcdcdc; border-radius:8px; }
QFrame#informationCard QLabel { border:none; background:transparent; }
QFrame#taskSummaryCard { background:#ededed; border:1px solid #d8d8d8; border-radius:8px; }
QFrame#taskSummaryCard QLabel { background:transparent; border:none; padding:0; color:#6b6b6b; }
QPushButton#compactAction { padding:3px 8px; min-width:0; }
QPushButton[toolbar="true"] { padding:5px 9px; }
QTableWidget#batchTable QHeaderView::section { padding:3px 5px; }
QTableWidget#batchTable::item { padding:4px; }
QTableWidget#batchTable::item:selected, QTableWidget#batchTable::item:selected:!active { background:#dbdbdb; color:#141414; }
QTableWidget#batchTable::item:hover:!selected { background:#eee; }
QScrollBar:vertical { width:10px; background:transparent; margin:3px 1px; }
QScrollBar::handle:vertical { background:#c2c2c2; border:2px solid #f5f5f5; border-radius:5px; min-height:34px; }
QScrollBar::handle:vertical:hover { background:#8b8b8b; }
QTableWidget:focus { outline:none; }
QTableWidget::item:focus { border:none; }
"""
