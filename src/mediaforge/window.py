import json
import logging
from dataclasses import asdict
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QColor, QIcon, QPixmap, QImage
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QTabWidget, QTableWidget, QTableWidgetItem, QHeaderView, QFileDialog,
                               QScrollArea, QSplitter, QLineEdit, QProgressBar, QMessageBox,
                               QAbstractItemView, QMenu, QFrame, QCheckBox, QStackedWidget,QLayout)
from .models import Job, human_size, IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
from .options import VideoPanel, ImagePanel, LivePanel
from .paths import setup_paths, check_output_directory,runtime_home,documents_home,output_home
from .queue import BatchWorker, Inspector, HardwareDetector, PairMatcher
from .theme import STYLE, setup_fonts, sketch_mark, SideTabs
from .video import build_command
from .motion import Motion, SmoothProgress
from .workflow import ParameterStore
from .wizard import SimplePage
from .library import LibraryActions
from .intake import Scan
from .results import open_results, open_path, choose_report
from .product import NAME,DISPLAY_VERSION


class MainWindow(LibraryActions, QMainWindow):
    def __init__(self, settings_path=None, safe_mode=False):
        super().__init__()
        setup_fonts()
        self.home = setup_paths()
        self.settings_path = Path(settings_path) if settings_path else runtime_home() / 'data' / 'settings.json'
        self.setup_library()
        self.profiles={}
        self._loading_profile=False
        self.professional_search = {}
        self._format_captions = {}
        self.scope_actions = {}
        self.jobs = {'video': [], 'image': [], 'live': []}
        self.ui_mode = "simple"
        self.motion = Motion(self)
        self.drop_hints = {}
        self.details = {}
        self.task_scrollers={}
        self.thumbnails = {}
        self.tables = {}
        self.panels = {}
        self.desktop_preferences = {}
        from .preferences import normalize_ui
        self.ui_preferences=normalize_ui({})
        self.splitters={}
        self._applying_splitters=False
        self.inspectors = []
        self.worker = None
        self.detector = None
        self.busy = False
        self.safe_mode = safe_mode
        self.hardware_enabled = not safe_mode
        self.closing = False
        self.setWindowTitle(NAME+' '+DISPLAY_VERSION+' · 转换 / 媒体信息')
        available = self.screen().availableGeometry()
        self.resize(max(980, min(1480, available.width() - 40)),
                    max(640, min(940, available.height() - 40)))
        self.setMinimumSize(680, 410)
        self.setAcceptDrops(True)
        self.setStyleSheet(STYLE)
        container = QWidget()
        self.setCentralWidget(container)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(20, 14, 20, 14)
        layout.setSpacing(10)
        self.top_layout = layout
        self.top_header = header = QHBoxLayout()
        self._header_variant = None
        self.mark = mark = QLabel()
        mark.setPixmap(sketch_mark())
        mark.setFixedSize(56, 56)
        mark.setAlignment(Qt.AlignCenter)
        header.addWidget(mark)
        titles = QVBoxLayout()
        titles.setSpacing(1)
        self.brand = brand = QLabel(NAME)
        brand.setObjectName('brand')
        self.subtitle = subtitle = QLabel('图片、视频与 Live Photo   ·   本地处理')
        subtitle.setObjectName('tagline')
        titles.addWidget(brand)
        titles.addWidget(subtitle)
        header.addLayout(titles)
        header.addStretch()
        self.tasks_button = QPushButton('任务中心')
        self.tasks_button.setToolTip('追加文件、管理等待批次、查看本次记录（Ctrl+J）')
        self.tasks_button.clicked.connect(lambda: self.controller.show_tasks())
        header.addWidget(self.tasks_button)
        self.tasks_button.hide()
        self.help_button = QPushButton('使用说明')
        self.help_button.clicked.connect(self.show_help)
        header.addWidget(self.help_button)
        self.settings_button=QPushButton('设置')
        self.settings_button.clicked.connect(lambda:self.controller.show_settings() if getattr(self,'controller',None) else None)
        header.addWidget(self.settings_button)
        for header_button in (self.tasks_button, self.help_button, self.settings_button):
            header_button.setObjectName('headerAction')
        layout.addLayout(header)
        self.mode_bar = QWidget()
        self.mode_bar.setObjectName('modeBar')
        mode_row = QHBoxLayout(self.mode_bar)
        mode_row.setContentsMargins(0,0,0,0)
        mode_row.setSpacing(6)
        from .navigation import ModeButton
        self.simple_button = ModeButton('小白模式','wand',self.motion)
        self.advanced_button = ModeButton('专业模式','tune',self.motion)
        self.information_button = ModeButton('信息模式','info',self.motion)
        for button, mode in ((self.simple_button, 'simple'), (self.advanced_button, 'advanced'),(self.information_button,'information')):
            button.setCheckable(True)
            button.setObjectName('modeButton')
            button.clicked.connect(lambda checked=False, mode=mode: self.set_ui_mode(mode))
            mode_row.addWidget(button)
        from .task_details import ElidedLabel
        self.mode_hint = ElidedLabel()
        self.mode_hint.setText('选格式、选预设，即可开始。体积上限可留空。')
        self.mode_hint.setObjectName('muted')
        mode_row.addWidget(self.mode_hint, 1)
        mode_row.addStretch(1)
        self.reduce_motion = QCheckBox('减少动画')
        self.reduce_motion.toggled.connect(self.set_reduced_motion)
        mode_row.addWidget(self.reduce_motion)
        layout.addWidget(self.mode_bar)
        self.view_stack = QStackedWidget()
        from PySide6.QtWidgets import QSizePolicy
        self.view_stack.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
        layout.addWidget(self.view_stack, 1)
        self.advanced_page = QWidget()
        layout = QVBoxLayout(self.advanced_page)
        layout.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        self.tabs.setObjectName('mediaTabs')
        self.tabs.setTabBar(SideTabs())
        self.tabs.setTabPosition(QTabWidget.West)
        self.tabs.addTab(self.make_page('video'), '视频处理')
        self.tabs.addTab(self.make_page('image'), '图片处理')
        self.tabs.addTab(self.make_page('live'), 'Live Photo')
        self.tabs.setTabToolTip(2, 'Live Photo · 实况照片')
        self.tabs.currentChanged.connect(self.mode_changed)
        layout.addWidget(self.tabs, 1)
        destination = QHBoxLayout()
        self.sibling_output = QCheckBox('原目录归组')
        self.sibling_output.setToolTip('在原文件旁新建结果文件夹；关闭时使用指定目录。')
        destination.addWidget(self.sibling_output)
        self.destination_label = QLabel('输出目录')
        destination.addWidget(self.destination_label)
        self.output = QLineEdit(str(output_home(self.home)))
        self.output.setMinimumHeight(30)
        self.output.setAccessibleName('输出目录')
        self.output.setToolTip(self.output.text())
        destination.addWidget(self.output, 1)
        self.browse = QPushButton('选择目录')
        self.browse.clicked.connect(self.choose_output)
        destination.addWidget(self.browse)
        self.open_folder = QPushButton('打开输出文件夹')
        self.open_folder.clicked.connect(self.open_output)
        destination.addWidget(self.open_folder)
        layout.addLayout(destination)
        self.output_error = QLabel()
        self.output_error.setObjectName('inlineError')
        self.output_error.hide()
        layout.addWidget(self.output_error)
        self.output.textChanged.connect(lambda: self.output_error.hide())
        self.output.textChanged.connect(self.output.setToolTip)
        footer = QHBoxLayout()
        status_column = QVBoxLayout()
        self.status = ElidedLabel()
        self.status.setText('添加素材并选择输出格式，原文件始终保留。')
        self.hardware_status = ElidedLabel()
        self.hardware_status.setText('硬件编码器：准备检测 · CPU 始终可用')
        self.hardware_status.setObjectName('muted')
        status_column.addWidget(self.status)
        self.feedback = QLabel()
        self.feedback.setObjectName('muted')
        self.feedback.hide()
        status_column.addWidget(self.feedback)
        self.feedback_timer = QTimer(self)
        self.feedback_timer.setSingleShot(True)
        self.feedback_timer.timeout.connect(self.hide_feedback)
        status_column.addWidget(self.hardware_status)
        footer.addLayout(status_column, 1)
        self.compact_preview = QPushButton('预览')
        self.compact_preview.setToolTip('预览所选素材（空格）')
        self.compact_preview.clicked.connect(lambda:self.preview_current())
        self.compact_details = QPushButton('详情')
        self.compact_details.setToolTip('打开完整任务详情（Alt+Enter）')
        self.compact_details.clicked.connect(self.open_task_details)
        for button in (self.compact_preview,self.compact_details):
            button.setObjectName('compactAction')
            button.hide()
            footer.addWidget(button)
        self.pause = QPushButton('暂停队列')
        self.pause.clicked.connect(self.toggle_pause)
        self.pause.setToolTip('等待当前文件完成后暂停，取消时无需先继续')
        footer.addWidget(self.pause)
        self.cancel_current = QPushButton('取消当前')
        self.cancel_current.setObjectName('danger')
        self.cancel_current.clicked.connect(self.skip_current)
        self.cancel_all = QPushButton('取消全部')
        self.cancel_all.setObjectName('danger')
        self.cancel_all.clicked.connect(self.cancel_work)
        self.start = QPushButton('开始处理')
        self.start.setObjectName('primary')
        self.start.clicked.connect(lambda: self.start_batch())
        footer.addWidget(self.cancel_current)
        footer.addWidget(self.cancel_all)
        for button in self.scope_actions.values():
            footer.addWidget(button)
        footer.addWidget(self.start)
        layout.addLayout(footer)
        if safe_mode:
            self.setWindowTitle(self.windowTitle() + '  ·  兼容启动（临时偏好）')
            self.reduce_motion.setChecked(True)
            self.hardware_status.setText('兼容启动 · CPU 编码 · 暂停声音和自动检测')
            self.desktop_preferences = {'visible': False, 'sounds': False}
        else:
            self.load_settings()
        self.sibling_output.toggled.connect(self.refresh_controls)
        self.parameter_store = ParameterStore(self.panels, self)
        self.parameter_store.changed.connect(self.update_formats)
        self.simple_page = SimplePage(self, self.parameter_store)
        self.view_stack.addWidget(self.simple_page)
        self.view_stack.addWidget(self.advanced_page)
        from .information import InformationPage
        self.information_page=InformationPage(self)
        self.view_stack.addWidget(self.information_page)
        self.set_ui_mode("simple", False)
        self.motion.watch_buttons(self)
        self.apply_appearance()
        QTimer.singleShot(0,self.apply_splitters)
        self.refresh_controls()
        from PySide6.QtGui import QShortcut,QKeySequence
        self.bind_library_keys()
        self.profile_key=QShortcut(QKeySequence('Ctrl+Shift+P'),self)
        self.profile_key.activated.connect(self.show_profiles)
        self.queue_shortcut=QShortcut(QKeySequence('Ctrl+J'), self)
        self.queue_shortcut.activated.connect(self.tasks_button.click)
        self.add_shortcut=QShortcut(QKeySequence('Ctrl+O'),self)
        self.add_shortcut.activated.connect(self.add_current_files)
        self.help_shortcut=QShortcut(QKeySequence('F1'),self)
        self.help_shortcut.activated.connect(self.show_help)
        self.help_button.setToolTip('打开完整使用说明（F1）')
        self.settings_button.setToolTip('界面、桌面小白、声音与保存偏好（Ctrl+,）')
        self.mode_keys=[]
        for i,button in enumerate((self.simple_button,self.advanced_button,self.information_button),1):
            shortcut=QShortcut(QKeySequence('Ctrl+'+str(i)),self)
            shortcut.activated.connect(button.click)
            self.mode_keys.append(shortcut)
            button.setToolTip(button.text()+f'（Ctrl+{i}）')
        self.settings_key=QShortcut(QKeySequence('Ctrl+,'),self)
        self.settings_key.activated.connect(self.settings_button.click)
        QTimer.singleShot(700, self.start_hardware_detection)

    @property
    def kind(self):
        return ('video', 'image', 'live')[self.tabs.currentIndex()]

    def make_page(self, kind):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Horizontal)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 10, 0)
        left_layout.setSpacing(8)
        left_layout.setSizeConstraint(QLayout.SetMinAndMaxSize)
        intake = QHBoxLayout()
        hint = QLabel('拖入文件或文件夹')
        hint.setAlignment(Qt.AlignCenter)
        hint.setObjectName('dropHint')
        hint.setMinimumWidth(0)
        from PySide6.QtWidgets import QSizePolicy
        hint.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.drop_hints[kind] = hint
        intake.addWidget(hint,1)
        folder = QPushButton('添加文件夹')
        folder.setObjectName('folder_'+kind)
        folder.setToolTip('递归添加文件夹（Ctrl+Shift+O）')
        folder.clicked.connect(self.choose_folder)
        intake.addWidget(folder)
        self.scope_actions[kind] = QPushButton('处理选中')
        self.scope_actions[kind].clicked.connect(lambda:self.start_batch(selected_only=True))
        left_layout.addLayout(intake)
        add = QPushButton('＋ 添加文件')
        add.setObjectName('add_' + kind)
        add.clicked.connect(self.choose_files)
        remove = QPushButton('移除选中')
        remove.setObjectName('remove_' + kind)
        remove.clicked.connect(self.remove_selected)
        clear = QPushButton('清空列表')
        clear.setObjectName('clear_' + kind)
        clear.clicked.connect(self.clear_jobs)
        retry = QPushButton('重试失败')
        retry.setObjectName('retry_' + kind)
        retry.clicked.connect(lambda: self.start_batch(retry_only=True))
        from .responsive import ActionToolbar
        left_layout.addWidget(ActionToolbar([add,remove,clear,retry]))
        search = QLineEdit()
        search.setPlaceholderText('搜索文件或状态')
        search.setClearButtonEnabled(True)
        search.setToolTip('按文件名、路径或状态筛选（Ctrl+F）')
        search.textChanged.connect(lambda value,k=kind:self.filter_professional(k))
        self.professional_search[kind] = search
        intake.insertWidget(0,search,1)
        search.hide()
        if kind == 'live':
            pair_button = QPushButton('手动配对照片与 MOV')
            pair_button.setObjectName('pair_live')
            pair_button.clicked.connect(self.choose_pair)
            self.live_intake = intake
            self.pair_button = pair_button
            pair_button.setToolTip('手动配对照片与 MOV')
            self.pair_row = pair_row = QHBoxLayout()
            pair_row.addWidget(pair_button)
            pair_row.addStretch()
            left_layout.addLayout(pair_row)
        table = QTableWidget(0, 7)
        table.setObjectName('batchTable')
        table.setHorizontalHeaderLabels(['文件名称', '原始大小', '分辨率', '输出格式', '进度 / 状态', '状态', '压缩结果'])
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setAlternatingRowColors(True)
        table.setShowGrid(False)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(48)
        table.setIconSize(__import__('PySide6.QtCore', fromlist=['QSize']).QSize(60, 42))
        table.verticalHeader().setDefaultSectionSize(66)
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Interactive)
        table.setColumnWidth(0,200)
        header.setMinimumSectionSize(80)
        for col in range(1, 7):
            header.setSectionResizeMode(col, QHeaderView.Interactive)
            table.setColumnWidth(col,{1:85,2:110,3:80,4:100,5:80,6:140}[col])
        table.setWordWrap(False)
        table.setTextElideMode(Qt.ElideMiddle)
        table.setMinimumWidth(294)
        table.setMinimumHeight(130)
        from .batch_widgets import ProgressDelegate
        table.setItemDelegateForColumn(4, ProgressDelegate(table))
        table.itemSelectionChanged.connect(lambda kind=kind: self.selection_changed(kind))
        table.itemSelectionChanged.connect(lambda kind=kind: self.update_actions(kind))
        table.cellDoubleClicked.connect(lambda row, col, kind=kind: self.show_job(kind, row))
        table.setContextMenuPolicy(Qt.CustomContextMenu)
        table.customContextMenuRequested.connect(lambda pos, kind=kind: self.context_menu(kind, pos))
        self.tables[kind] = table
        table.viewport().installEventFilter(self)
        left_layout.addWidget(table, 1)
        from .task_details import TaskDetails
        detail = TaskDetails()
        detail.preview.clicked.connect(lambda:self.preview_current())
        detail.hide()
        self.details[kind] = detail
        left_layout.addWidget(detail)
        note = QLabel('双击已完成任务可打开成品；双击失败任务查看原因。相同文件名自动编号。')
        note.setObjectName('muted')
        note.setWordWrap(True)
        left_layout.addWidget(note)
        note.hide();table.setToolTip(note.text())
        task_scroll=QScrollArea();task_scroll.setWidgetResizable(True);task_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        task_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded);task_scroll.setWidget(left);task_scroll.setMinimumWidth(360)
        self.task_scrollers[kind]=task_scroll;splitter.addWidget(task_scroll)
        task_scroll.viewport().installEventFilter(self)
        panel = VideoPanel() if kind == 'video' else ImagePanel() if kind == 'image' else LivePanel()
        self.panels[kind] = panel
        panel.layout.removeWidget(panel.heading)
        line = QHBoxLayout()
        line.addWidget(panel.heading,1)
        profiles=QPushButton('常用方案')
        profiles.setObjectName('compactAction')
        profiles.setToolTip('保存和应用本类素材的输出设置（Ctrl+Shift+P）')
        profiles.clicked.connect(lambda:self.show_profiles())
        line.addWidget(profiles)
        panel.layout.insertLayout(0,line)
        # ParameterStore coalesces dependent combo changes after they have
        # settled. Do not take a snapshot while codecs are being rebuilt.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setViewportMargins(0,0,8,0)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(330)
        splitter.addWidget(scroll)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([860, 420])
        splitter.setChildrenCollapsible(False)
        self.splitters[kind]=splitter
        splitter.splitterMoved.connect(lambda pos,index,k=kind:self.remember_splitter(k))
        layout.addWidget(splitter)
        return page

    def show_profiles(self):
        if self.ui_mode=='information' or not self.can_import() or self.inspectors:
            return
        from .profiles import ProfileDialog
        if self.ui_mode=='advanced':
            kinds=(self.kind,)
        elif self.simple_page.step==1:
            kinds=self.simple_page.form.kinds
        else:
            kinds=[k for k,group in self.jobs.items() if group] or tuple(self.jobs)
        ProfileDialog(self,kinds).open()

    def add_current_files(self):
        if self.ui_mode=='information':self.information_page.choose_files()
        elif not self.busy and not self.closing and not getattr(self,'preparing',False):self.choose_files()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.adapt_header()

    def showEvent(self, event):
        super().showEvent(event)
        handle = self.windowHandle()
        if handle and not getattr(self, '_screen_bound', False):
            self._screen_bound = True
            handle.screenChanged.connect(self.fit_screen)
        QTimer.singleShot(0, self.fit_screen)

    def fit_screen(self, *_):
        if not self.isVisible() or self.isMaximized() or self.isFullScreen() or self.isMinimized():
            return
        area = self.screen().availableGeometry()
        frame = self.frameGeometry()
        if area.contains(frame):
            return
        self.resize(min(self.width(),area.width()-max(8,frame.width()-self.width())),
                    min(self.height(),area.height()-max(32,frame.height()-self.height())))
        frame = self.frameGeometry()
        self.move(max(area.x(), min(frame.x(),area.right()+1-frame.width())),
                  max(area.y(), min(frame.y(),area.bottom()+1-frame.height())))

    def adapt_header(self):
        if not hasattr(self, 'hardware_status'):
            return
        width, height = self.width(), self.height()
        line = self.fontMetrics().height()
        short = height < 574 or height < 622 and line > 31
        dense = short or width < 790 or line > 27 and width < 1000
        symbols = not short or width >= (824 if line>31 else 738)
        tools = width >= (1020 if line>31 else 850) or not short and width >= 760
        inline_pair = height < 735 or line > 28
        margin = 10 if short or width < 850 else 20
        variant = short, dense, symbols, tools, inline_pair, margin
        if self._header_variant != variant:
            self._header_variant = variant
            # Move the same controls between rows. Connections and tab focus survive reflow.
            self.top_layout.removeWidget(self.mode_bar)
            self.top_header.removeWidget(self.mode_bar)
            if short:
                self.top_header.insertWidget(2,self.mode_bar)
            else:
                self.top_layout.insertWidget(1,self.mode_bar)
            vertical = 6 if short else 14
            self.top_layout.setContentsMargins(margin, vertical, margin, vertical)
            self.top_layout.setSpacing(5 if short else 10)
            self.top_header.setSpacing(5 if short else 10)
            self.brand.setVisible(not short)
            self.subtitle.setVisible(not short)
            self.tasks_button.setText('队列' if dense else '任务中心')
            self.help_button.setText('帮助' if dense else '使用说明')
            self.reduce_motion.setVisible(not short)
            self.live_intake.removeWidget(self.pair_button)
            self.pair_row.removeWidget(self.pair_button)
            if inline_pair:
                self.live_intake.addWidget(self.pair_button)
            else:
                self.pair_row.insertWidget(0,self.pair_button)
            self.pair_button.setText('配对' if inline_pair else '手动配对照片与 MOV')
            for kind in self.tables:
                button = self.findChild(QPushButton,'folder_'+kind)
                button.setText('文件夹' if short or kind=='live' and inline_pair else '添加文件夹')
            for button in (self.simple_button,self.advanced_button,self.information_button):
                button.set_appearance(short,symbols)
            from .icons import icon
            for button, symbol in ((self.tasks_button,'queue'),(self.help_button,'book'),(self.settings_button,'gear')):
                button.setIcon(icon(symbol) if tools else QIcon())
                button.setCursor(Qt.PointingHandCursor)
        self.mark.setVisible(not short or width >= (930 if line>31 else 786))
        self.hardware_status.setVisible(not short and not (height < 700 and line > 26))
        self.destination_label.setVisible(width >= 970 and not short)
        self.mode_hint.setVisible(not dense and width >= 40*self.fontMetrics().horizontalAdvance('宽')+160)
        bar = self.tabs.tabBar()
        minimum_nav = max(86, min(96, bar.fontMetrics().horizontalAdvance('Photo') + 16))
        nav = min(self.ui_preferences.get('navigation_width',150), max(minimum_nav,width-772))
        nav_h = 54 if short else 60 if self.ui_preferences.get('density')=='compact' else 78
        if (nav, nav_h) != (getattr(bar,'preferred_width',0),getattr(bar,'preferred_height',0)):
            bar.set_dimensions(nav,nav_h)

    def open_task_details(self):
        if self.ui_mode=='advanced' and self.tables[self.kind].selectionModel().hasSelection():
            self.details[self.kind].open_details()

    def fit_task_details(self, kind):
        if kind not in self.task_scrollers or not hasattr(self,'compact_details'):
            return
        table = self.tables[kind]
        chosen = table.selectionModel().hasSelection()
        detail = self.details[kind]
        scroll = self.task_scrollers[kind]
        column = scroll.widget().layout()
        # Use the natural height of every non-table row even when the detail
        # card was collapsed. Toggling it must not change the threshold.
        other_rows = []
        for i in range(column.count()):
            entry = column.itemAt(i)
            if entry.widget() not in (table,detail) and not entry.isEmpty():
                other_rows.append(entry.minimumSize().height())
        used = sum(other_rows) + column.spacing()*len(other_rows)
        header = table.horizontalHeader()
        nominal = table.verticalHeader().defaultSectionSize()
        available = scroll.viewport().height() - used
        one_row = nominal + header.sizeHint().height() + 6
        # At the largest type sizes a tiny screen can lose the entire first
        # line of data to the column labels. Detailed mode keeps its headings.
        hide_header = (not self.ui_preferences.get('detailed_columns',False)
                       and available < one_row and self.isVisible())
        header.setVisible(not hide_header)
        table.setMinimumHeight(nominal + 8 if hide_header else max(min(130,available),one_row))
        minimum = used + column.spacing() + max(130,one_row) + detail.minimumSizeHint().height() + 8
        compact = scroll.viewport().height() < minimum
        detail.setVisible(chosen and not compact)
        if self.kind == kind:
            self.compact_preview.setVisible(chosen and compact)
            self.compact_details.setVisible(chosen and compact)

    def fit_columns(self, table):
        from PySide6.QtCore import QSize
        width = table.viewport().width()
        if width < 100:
            return
        detail = self.ui_preferences.get('detailed_columns',False)
        font = table.fontMetrics()
        status = max(122, font.horizontalAdvance('处理中 · 100%') + 26)
        size = max(88, font.horizontalAdvance('999.9 MB') + 18)
        # The name and status are always visible. A compact caption keeps
        # useful space for the actual filename on narrow, high-DPI displays.
        short = not detail and width < status + 200
        if short:
            status = max(104, font.horizontalAdvance('100%')+42)
        table.horizontalHeaderItem(4).setText('进度' if short else '进度 / 状态')
        tight = width < status + size + font.horizontalAdvance('文件名最长') + 75
        table.setColumnHidden(1, not detail and tight)
        heading = '原始大小' if detail or size >= font.horizontalAdvance('原始大小') + 20 else '大小'
        table.horizontalHeaderItem(1).setText(heading)
        table.setColumnWidth(1, size)
        table.setColumnWidth(4, status)
        table.setIconSize(QSize(40,32) if tight and not detail else QSize(54,42))
        if detail:
            other = sum(table.columnWidth(col) for col in range(1,7) if not table.isColumnHidden(col))
            table.setColumnWidth(0, max(200,width-other-2))

    def eventFilter(self,obj,event):
        from PySide6.QtCore import QEvent
        if event.type()==QEvent.Resize:
            for kind, scroll in self.task_scrollers.items():
                if obj is scroll.viewport():
                    self.fit_task_details(kind)
            for table in self.tables.values():
                if obj is table.viewport():
                    self.fit_columns(table)
        return super().eventFilter(obj,event)

    def choose_pair(self):
        if self.busy:
            return
        image, _ = QFileDialog.getOpenFileName(self, '选择 Live 静态照片', str(self.home), '照片 (*.heic *.heif *.jpg *.jpeg)')
        if not image:
            return
        movie, _ = QFileDialog.getOpenFileName(self, '选择对应 MOV 动态视频', str(Path(image).parent), '动态视频 (*.mov)')
        if not movie:
            return
        inputs = (Path(image).resolve(), Path(movie).resolve())
        if any(j.inputs == inputs for j in self.jobs['live']):
            self.status.setText('这组 Live 配对已经在列表中。')
            return
        self.add_scan(Scan(pairs=[inputs]))

    def selection_changed(self, kind):
        if self._loading_profile or kind not in self.panels:
            return
        rows = self.tables[kind].selectionModel().selectedRows()
        self.fit_task_details(kind)
        if not rows:
            self.details[kind].setText('选中一个任务，查看素材信息、输出参数和预计体积。')
            return
        if rows[0].row() >= len(self.jobs[kind]):
            return
        job = self.jobs[kind][rows[0].row()]
        info = job.info
        if not info:
            self.details[kind].setText(job.path.name + '\n' + (job.error or '正在读取素材信息…'))
            return
        options = job.parameters if job.parameters and job.status in {'处理中', '完成'} else self.panels[kind].snapshot()
        if not hasattr(options,'format'):options=self.panels[kind].snapshot()
        from .output_summary import source_lines, output_lines
        lines = [job.path.name, *source_lines(info)]
        if info.bit_depth>8 or info.color_transfer in {'smpte2084','arib-std-b67'}:
            lines.append(f'源：{info.bit_depth} 位 / {info.color_transfer or "色彩信息未知"}；请确认输出位深和显示变化。')
        lines.extend(output_lines(info, options))
        if job.status == '完成':
            lines.append('已导出：' + human_size(job.output_size) + '  ·  ' + str(job.output))
        elif job.error:
            lines.append(job.error)
        from .task_details import parameter_details
        lines.extend(parameter_details(options))
        self.details[kind].setText('\n'.join(lines))

    def inspected(self, id, info, error):
        kind, job = self.find_job(id)
        if job:
            job.info, job.error = info, error
            job.status = '失败' if error else '待处理'
            self.render_job(kind, job)
            self._import_read += 1
            if self._import_read % 8 == 0 or self._import_read == self._import_total:
                self.import_status(f'正在读取素材  {self._import_read} / {self._import_total}')
            if self.tables[kind].currentRow() == self._rows[id]:
                self.selection_changed(kind)

    @staticmethod
    def thumbnail_icon(image):
        # Windows styles otherwise apply the selection colour to the photo.
        pixmap = QPixmap.fromImage(image)
        icon = QIcon(pixmap)
        icon.addPixmap(pixmap, QIcon.Selected)
        return icon

    def thumbnail_ready(self, id, image):
        kind, job = self.find_job(id)
        if job and not image.isNull():
            self.thumbnails[id] = self.thumbnail_icon(image)
            self.render_job(kind, job)

    def render_job(self, kind, job):
        table = self.tables[kind]
        row = self._rows.get(job.id)
        self._job_index[job.id] = (kind, job)
        if row is None:
            row = table.rowCount()
            table.insertRow(row)
            for col in range(7):
                table.setItem(row, col, QTableWidgetItem())
            table.item(row, 0).setData(Qt.UserRole, job.id)
            self._rows[job.id] = row
            if row == 0:
                self.motion.fade(self.drop_hints[kind])
        source_size = job.info.size if job.info else 0
        result = '—'
        if job.status == '完成' and source_size:
            difference = (1 - job.output_size / source_size) * 100
            result = human_size(job.output_size) + (f' · 减少 {difference:.1f}%' if difference >= 0 else f' · 增大 {-difference:.1f}%')
        values = [job.path.name, human_size(source_size) if source_size else '—',
                  f'{job.info.width} × {job.info.height}' if job.info else '—',
                  self.format_caption(kind,job),
                  '', job.status, result]
        for col, value in enumerate(values):
            if col != 4:
                table.item(row, col).setText(value)
        table.item(row, 0).setToolTip(str(job.path))
        table.item(row, 3).setToolTip(values[3])
        if job.id in self.thumbnails:
            table.item(row, 0).setIcon(self.thumbnails[job.id])
        table.item(row, 5).setToolTip(job.error or job.status)
        table.item(row, 6).setToolTip(str(job.output) if job.output else '')
        table.item(row,4).setData(Qt.UserRole, (job.status, job.progress))
        table.item(row,4).setToolTip(job.error or job.status)
        color = '#4e4e4e' if job.status == '完成' else '#444444' if job.status == '失败' else '#838383'
        table.item(row, 5).setForeground(QColor(color))
        if hasattr(self, "simple_page"):
            self.simple_page.update_row(job)

    def format_caption(self, kind, job=None):
        from .models import LiveOptions
        fixed = job.parameters if job and job.status in {'处理中','完成'} else None
        if isinstance(fixed, LiveOptions):
            if fixed.mode=='both':
                return fixed.format.upper() + ' + ' + ('MOV' if fixed.video_copy else fixed.video.format.upper())
            return '配对文件夹' if fixed.format=='folder' else fixed.format.upper()
        if job and job.output:
            return job.output.suffix[1:].upper() or '文件夹'
        if fixed and hasattr(fixed,'format'):
            return fixed.format.upper()
        panel = self.panels[kind]
        fmt = panel.format.currentData() or ''
        if kind=='live' and panel.mode.currentData()=='both':
            movie = panel.video_output.currentData() or 'original_mov'
            return fmt.upper() + ' + ' + ('MOV' if movie=='original_mov' else movie.upper())
        return '配对文件夹' if fmt=='folder' else fmt.upper()

    def update_formats(self, kind):
        if not self.busy and not self._loading_profile:
            caption = self.format_caption(kind)
            if self._format_captions.get(kind) != caption:
                # Changing a codec or quality must not repaint thousands of file rows.
                self._format_captions[kind] = caption
                table = self.tables[kind]
                for job in self.jobs[kind]:
                    row = self._rows.get(job.id)
                    if row is not None and not job.output and job.status not in {'处理中','完成'}:
                        item = table.item(row,3)
                        if item and item.text()!=caption:
                            item.setText(caption)
                            item.setToolTip(caption)
            self.selection_changed(kind)

    def is_metadata_batch(self):
        return getattr(getattr(self.worker,'request',None),'origin','') == 'information'

    def toggle_pause(self):
        worker = self.worker
        if not self.busy or not worker or self.closing:
            return
        worker.set_paused(not worker.paused)
        self.pause.setText('继续处理' if worker.paused else '暂停队列')
        self.status.setText('当前文件完成后暂停，可随时继续' if worker.paused else '正在处理…')
        self.simple_page.update_summary()
        if getattr(self,'controller',None):
            self.controller.pet.update_progress()

    def skip_current(self):
        if self.busy and self.worker and not self.worker.waiting:
            self.worker.cancel(False)

    def cancel_batch(self):
        if self.worker and self.busy:
            self.worker.cancel()

    def cancel_work(self):
        if getattr(self,'controller',None):
            self.controller.cancel_all()
        elif self.worker and self.busy:
            self.worker.cancel(True)

    def remember_batch(self, worker):
        if getattr(worker.request,'origin','') != 'information':
            self.simple_page.batch_jobs = list(worker.jobs)
            self.simple_page.last_request = worker.request
        self.pause.setText('暂停队列')
        self.status.setText(f'正在处理 {len(worker.jobs)} 项 · 本批次设置已锁定')

    def execute_request(self, request):
        if self.busy:
            return
        self.busy = True
        self.worker = BatchWorker.from_request(request)
        self.remember_batch(self.worker)
        self.worker.updated.connect(self.job_updated)
        self.worker.summary.connect(self.batch_summary)
        self.worker.finished.connect(self.batch_finished)
        self.worker.start()
        self.refresh_controls()

    def start_batch(self, retry_only=False, selected_only=False):
        if not self.can_import() or self.inspectors:
            return
        table = self.tables[self.kind]
        scope = self.selected_jobs(self.kind) if selected_only else [
            job for row,job in enumerate(self.jobs[self.kind]) if not table.isRowHidden(row)]
        pending = [job for job in scope if (job.status == '失败' if retry_only else job.status != '完成')]
        if not pending:
            self.status.setText('没有待处理任务。已完成任务不会重复执行。')
            return
        try:
            folder = None
            if not self.sibling_output.isChecked():
                output_text = self.output.text().strip()
                if not output_text:
                    raise ValueError('请选择输出目录')
                folder = Path(output_text).resolve()
                check_output_directory(folder)
            options = self.panels[self.kind].snapshot()
        except Exception as error:
            self.output_error.setText('输出目录：' + str(error))
            self.output_error.show()
            self.output.setFocus()
            return
        panel = self.panels[self.kind]
        panel.error_label.clear()
        video = options.video if self.kind == 'live' and options.mode == 'video' else options if self.kind == 'video' else None
        if video and ((video.mode == 'size' and video.target_bytes <= 0) or (video.mode == 'bitrate' and video.bitrate <= 0)):
            panel.error_label.setText('请输入大于 0 的体积上限或视频码率。')
            self.set_ui_mode('advanced')
            control = panel.video_panel.bitrate.number if self.kind == 'live' else panel.bitrate.number if video.mode == 'bitrate' else panel.target_bytes.number
            control.setFocus()
            return
        self.save_settings()
        controller = getattr(self, 'controller', None)
        if controller or self.sibling_output.isChecked():
            from .workflow import make_request
            request = make_request(pending, {self.kind: options}, output=None if self.sibling_output.isChecked() else folder, origin='advanced',prefix=getattr(controller,'preferences',{}).get('folder_prefix','转换结果'))
            if controller:
                controller.submit_request(request)
            else:
                self.execute_request(request)
            return
        self.busy = True
        self.worker = BatchWorker(pending, options, folder)
        self.remember_batch(self.worker)
        self.worker.updated.connect(self.job_updated)
        self.worker.summary.connect(self.batch_summary)
        self.worker.finished.connect(self.batch_finished)
        self.worker.start()
        self.status.setText(f'正在处理 {len(pending)} 个文件 · 本批次参数已固定')
        self.refresh_controls()

    def job_updated(self, id, status, progress, error, output, output_size):
        if self.is_metadata_batch():
            return
        kind, job = self.find_job(id)
        if job:
            # Worker owns the task state. Queued progress notifications can be
            # older than its latest verified result; never write them back.
            self.render_job(kind, job)
            if self.tables[kind].currentRow() == self._rows.get(job.id):
                self.selection_changed(kind)

    def batch_summary(self, completed, failed, cancelled):
        self.status.setText(f'处理结束：完成 {completed} 个，失败 {failed} 个，取消 {cancelled} 个。')
        self.feedback_timer.stop()
        self.motion.fade(self.status)

    def hide_feedback(self):
        effect = self.feedback.graphicsEffect()
        if effect:
            self.motion.animate(effect, b'opacity', 0., self.feedback.hide)
        else:
            self.feedback.hide()

    def batch_finished(self):
        if self.worker and getattr(self.worker, 'request', None):
            for item in self.worker.request.items:
                if item.sibling and item.job.output:
                    self._known_outputs.add(item.job.output.parent)
        self.busy = False
        for kind, search in self.professional_search.items():
            if search.text():
                self.filter_professional(kind)
        self.refresh_controls()

    def refresh_controls(self):
        if hasattr(self, 'simple_page'):
            self.simple_page.refresh()
        for kind, hint in self.drop_hints.items():
            count = len(self.jobs[kind])
            hint.setVisible(not count)
            self.professional_search[kind].setVisible(bool(count))
            self.professional_search[kind].setPlaceholderText(f'{count} 项 · 搜索文件或状态')
        unlocked = not self.busy and not self.closing and not getattr(self,'preparing',False)
        self.tabs.tabBar().setEnabled(unlocked)
        for kind in ('video', 'image', 'live'):
            self.panels[kind].setEnabled(unlocked)
            self.update_actions(kind)
            for action in ('add','folder'):
                self.findChild(QPushButton, action+'_'+kind).setEnabled(unlocked and not self.inspectors)
        self.findChild(QPushButton, 'pair_live').setEnabled(unlocked and not self.inspectors)
        self.output.setEnabled(unlocked and not self.sibling_output.isChecked())
        self.browse.setEnabled(unlocked and not self.sibling_output.isChecked())
        self.pause.setVisible(self.busy and bool(self.worker) and len(self.worker.jobs)>1)
        self.pause.setEnabled(self.busy and not self.closing)
        self.start.setVisible(not self.busy)
        self.cancel_current.setEnabled(self.busy and not self.closing)
        self.cancel_all.setEnabled(self.busy and not self.closing)
        self.cancel_current.setVisible(self.busy)
        self.cancel_all.setVisible(self.busy)
        self.sibling_output.setEnabled(unlocked)
        self.open_folder.setText('打开结果' if self.sibling_output.isChecked() else '打开目录')

    def mode_changed(self):
        if hasattr(self, 'start'):
            self.refresh_controls()
            self.fit_task_details(self.kind)
            self.motion.fade(self.drop_hints[self.kind])

    def choose_output(self):
        folder = QFileDialog.getExistingDirectory(self, '选择输出目录', self.output.text())
        if folder:
            self.output.setText(folder)

    def open_output(self):
        if self.sibling_output.isChecked():
            jobs = [j for j in self.jobs[self.kind] if j.output and j.status=='完成']
            if jobs:
                open_results(self, jobs)
            else:
                self.status.setText('本类任务还没有结果，转换后可打开各原目录旁的结果文件夹。')
            return
        if not self.output.text().strip():
            self.output_error.setText('请先选择输出目录。')
            self.output_error.show()
            return
        try:
            folder = Path(self.output.text()).resolve()
            folder.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        except OSError as error:
            QMessageBox.warning(self, '无法打开目录', str(error))

    def show_error(self, job):
        from .preflight import classify_error
        category = job.error_category or classify_error(job.error)
        explanation = {
            'permission': '请改用可写的输出目录，或关闭正在占用文件的程序。',
            'target_size': '请提高体积上限，或调整分辨率后再试。',
            'live_metadata': '检查照片与 MOV 是否是同一组。也可以选择普通照片＋视频。',
            'hardware': '请尝试 CPU 编码，并检查设备驱动。',
        }.get(category,'请核对原文件能否打开，并检查输出设置。')
        message = QMessageBox(self)
        message.setTextFormat(Qt.PlainText)
        message.setWindowTitle('任务详情')
        message.setText(job.path.name[:90])
        message.setInformativeText((job.error or job.status)[:200]+'\n\n'+explanation)
        message.setDetailedText(str(job.path)+'\n'+job.error)
        message.exec()

    def show_job(self, kind, row):
        job = self.jobs[kind][row]
        if job.output and job.output.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(job.output)))
        elif job.error:
            self.show_error(job)
        else:
            self.preview_current(job)

    def context_menu(self, kind, pos):
        table = self.tables[kind]
        row = table.rowAt(pos.y())
        if row < 0:
            if self.removed and self.can_import() and not self.inspectors:
                menu=QMenu(self)
                menu.addAction('撤销上次移除    Ctrl+Z',self.undo_remove)
                menu.exec(table.viewport().mapToGlobal(pos))
                menu.deleteLater()
            return
        job = self.jobs[kind][row]
        menu = QMenu(self)
        from .icons import apply_icon
        apply_icon(menu.addAction('快速预览    空格',lambda:self.preview_current(job)),'eye')
        def selected_details():
            if job in self.jobs[kind]:
                table.selectRow(self.jobs[kind].index(job))
                self.open_task_details()
        apply_icon(menu.addAction('完整详情    Alt+Enter',selected_details),'info')
        menu.addAction('打开结果 / 查看原因', lambda: self.show_job(kind, row)).setEnabled(bool(job.output or job.error))
        menu.addAction('打开原文件所在目录', lambda: open_path(self,job.path.parent))
        if self.can_import() and not self.inspectors:
            menu.addSeparator()
            menu.addAction('仅处理选中',lambda:self.start_batch(selected_only=True))
            menu.addAction('移除选中    Delete',self.remove_selected)
            if self.removed:
                menu.addAction('撤销上次移除    Ctrl+Z',self.undo_remove)
            menu.addAction('清理本类已完成项',lambda:self.remove_ids({j.id for j in self.jobs[kind] if j.status=='完成'}))
            menu.addAction('导出本类清单（CSV）',lambda:choose_report(self,self.jobs[kind]))
        menu.exec(table.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def start_hardware_detection(self):
        if not self.hardware_enabled or self.closing:
            return
        self.detector = HardwareDetector()
        self.detector.detected.connect(self.hardware_detected)
        self.detector.start()
        self.hardware_status.setText('硬件编码器：后台实际编码检测中 · CPU 始终可用')

    def hardware_detected(self, available):
        self.panels['video'].set_hardware(available)
        self.panels['live'].video_panel.set_hardware(available)
        labels = sorted(available)
        self.hardware_status.setText('硬件编码器：' + (' / '.join(labels) if labels else '未检测到可用硬件编码器') + ' · CPU 可用')

    def dragEnterEvent(self, event):
        if self.can_import() and any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()
            self.set_drop_highlight(True)

    def dragLeaveEvent(self, event):
        self.set_drop_highlight(False)
        event.accept()

    def dropEvent(self, event):
        self.set_drop_highlight(False)
        if self.import_mime(event.mimeData()):
            event.acceptProposedAction()

    def set_drop_highlight(self, active):
        for hint in self.drop_hints.values():
            hint.setProperty('receiving', active)
            hint.style().unpolish(hint)
            hint.style().polish(hint)
        self.motion.fade(self.drop_hints[self.kind])
        if hasattr(self, 'simple_page'):
            hint = self.information_page.drop if self.ui_mode == 'information' else self.simple_page.drop
            hint.setProperty('receiving',active)
            hint.animate_mark(active)
            hint.style().unpolish(hint)
            hint.style().polish(hint)
            self.motion.fade(hint)

    def set_ui_mode(self, mode, animate=True):
        if mode not in ('simple', 'advanced','information'):
            return
        self.ui_mode = mode
        if hasattr(self, 'simple_page'):
            self.view_stack.setCurrentWidget(self.simple_page if mode == 'simple' else self.advanced_page if mode=='advanced' else self.information_page)
            self.setMinimumSize(680 if mode == 'simple' else 812, 410)
            available = self.screen().availableGeometry()
            if mode == 'simple' and not self.isVisible():
                self.resize(min(820, available.width()-40), min(700, available.height()-52))
            elif mode != 'simple' and not self.isMaximized() and not self.isFullScreen():
                if self.width() < 920:
                    self.resize(max(self.width(), min(980, available.width()-32)), self.height())
                    self.fit_screen()
            self.simple_page.form.sync()
            self.simple_page.adjust_density()
        self.simple_button.setChecked(mode == 'simple')
        self.advanced_button.setChecked(mode == 'advanced')
        self.information_button.setChecked(mode=='information')
        self.mode_hint.setText('按步骤批量转换' if mode == 'simple' else '精调参数 · 跨模式保留' if mode=='advanced' else '编辑信息 · 原画质副本')
        for panel in self.panels.values():
            panel.set_ui_mode('advanced' if mode=='information' else mode, animate)
        if mode=='advanced':
            self.fit_task_details(self.kind)
        if animate:
            self.motion.fade(self.mode_hint)
            if hasattr(self,'view_stack'):
                self.motion.fade(self.view_stack.currentWidget())

    def set_reduced_motion(self, reduced):
        self.motion.set_reduced(reduced)
        for panel in self.panels.values():
            panel.motion.set_reduced(reduced)
            panel.set_ui_mode(self.ui_mode, False)
        if reduced:
            for effect in self.findChildren(__import__('PySide6.QtWidgets', fromlist=['QGraphicsOpacityEffect']).QGraphicsOpacityEffect):
                effect.setOpacity(1.)

    def load_settings(self):
        try:
            data = json.loads(self.settings_path.read_text(encoding='utf-8'))
            if not isinstance(data, dict):
                raise ValueError('设置文件应为对象')
            if (data.get('output_is_default') is not True and isinstance(data.get('output'), str)
                    and data['output'].strip() and '\x00' not in data['output']):
                self.output.setText(data['output'])
            from .preferences import normalize_ui,normalize_desktop
            from .profiles import clean_profiles
            self.profiles=clean_profiles(data.get('profiles',{}))
            self.desktop_preferences = normalize_desktop(data.get('desktop', {}))
            self.ui_preferences=normalize_ui(data.get('ui',{}))
            self.sibling_output.setChecked(data.get('sibling_output') is True)
            raw_ui=data.get('ui') if isinstance(data.get('ui'),dict) else {}
            presets=raw_ui.get('presets') if isinstance(raw_ui.get('presets'),dict) else {}
            reduced=raw_ui.get('reduce_motion',False)
            self.reduce_motion.setChecked(reduced if type(reduced) is bool else False)
            for kind in ('video', 'image', 'live'):
                panel = self.panels[kind]
                preset = presets.get(kind, 'balanced')
                panel.presets.setCurrentIndex(max(0, panel.presets.findData(preset)))
                try:
                    raw = data.get(kind)
                    panel.restore(raw if isinstance(raw, dict) else {})
                    panel.refresh_summary()
                except (ValueError, TypeError, AttributeError, OverflowError, KeyError):
                    logging.warning('%s 偏好部分损坏，继续载入其他设置', kind, exc_info=True)
        except FileNotFoundError:
            pass
        except Exception:
            logging.warning('配置损坏，恢复默认设置', exc_info=True)

    def save_settings(self):
        if self.safe_mode:
            return True
        try:
            data = {'version': 5, 'desktop': getattr(getattr(self, 'controller', None), 'preferences', getattr(self, 'desktop_preferences', {})), 'sibling_output': self.sibling_output.isChecked(), 'ui': {**self.ui_preferences,'reduce_motion': self.reduce_motion.isChecked(), 'presets': {kind: panel.presets.currentData() for kind, panel in self.panels.items()}}, 'output': self.output.text(), **{kind: asdict(self.panels[kind].snapshot()) for kind in ('video', 'image', 'live')}}
            data['profiles'] = self.profiles
            data['output_is_default'] = Path(self.output.text()) == output_home(self.home)
            data['live']['format_memory']=dict(self.panels['live'].format_memory)
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.settings_path.with_suffix('.json.tmp')
            temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
            temp.replace(self.settings_path)
            return True
        except OSError:
            logging.exception('无法保存配置')
            self.status.setText('配置保存失败，请检查软件文件夹的写入权限。')
            return False

    def apply_appearance(self):
        from .theme import presentation_style
        from PySide6.QtWidgets import QFormLayout
        self.setStyleSheet(presentation_style(self.ui_preferences))
        compact=self.ui_preferences['density']=='compact'
        for table in self.tables.values():
            table.verticalHeader().setDefaultSectionSize(max(52 if compact else 66,table.fontMetrics().height()+32))
            table.setMinimumHeight(max(130, table.horizontalHeader().sizeHint().height()+table.verticalHeader().defaultSectionSize()+6))
            for col in (2,3,5,6):table.setColumnHidden(col,not self.ui_preferences.get('detailed_columns',False))
            table.horizontalHeader().setSectionResizeMode(0,QHeaderView.Interactive if self.ui_preferences.get('detailed_columns',False) else QHeaderView.Stretch)
            table.horizontalHeader().setMinimumSectionSize(80)
            table.setColumnWidth(0,200)
            table.setColumnWidth(4,max(135,table.fontMetrics().horizontalAdvance('待处理 · 100%')+28))
            table.setColumnWidth(1,max(90,table.fontMetrics().horizontalAdvance('原始大小')+24))
            other=sum(table.columnWidth(col) for col in range(1,7) if not table.isColumnHidden(col))
            table.setColumnWidth(0,max(160,table.viewport().width()-other-2))
            self.fit_columns(table)
        self.adapt_header()
        QTimer.singleShot(0, lambda: self.fit_task_details(self.kind) if not self.closing else None)
        for caption in self.information_page.common_body.findChildren(QLabel,'fieldName'):
            caption.setFixedWidth(max(98,caption.fontMetrics().horizontalAdvance('设备品牌')+14))
        for form in self.findChildren(QFormLayout):
            form.setVerticalSpacing(self.ui_preferences.get('spacing',12))
            for row in range(form.rowCount()):
                item=form.itemAt(row,QFormLayout.LabelRole)
                label=item.widget() if item else None
                if isinstance(label,QLabel):
                    # Rows may switch to a stacked layout on resize. Don't constrain
                    # the label to the width it had before stacking.
                    label.setWordWrap(False)
                    label.setMinimumWidth(0)
                    label.setMaximumWidth(16777215)
        for widget in self.findChildren(__import__('PySide6.QtWidgets',fromlist=['QCheckBox']).QCheckBox):
            if hasattr(widget,'heightForWidth') and widget.__class__.__name__=='WrappedCheckBox':widget.updateGeometry()
        self.output.setToolTip(self.output.text())
        if hasattr(self,'simple_page'):
            self.simple_page.adjust_density()

    def apply_splitters(self):
        self._applying_splitters=True
        for kind,splitter in self.splitters.items():
            ratio=self.ui_preferences['splitters'].get(kind,.67)
            total=max(800,sum(splitter.sizes()))
            splitter.setSizes([round(total*ratio),round(total*(1-ratio))])
        self._applying_splitters=False

    def remember_splitter(self,kind):
        if self._applying_splitters:return
        sizes=self.splitters[kind].sizes()
        if sum(sizes):
            self.ui_preferences['splitters'][kind]=max(.25,min(.8,sizes[0]/sum(sizes)))
            self.save_settings()

    def show_help(self):
        path = documents_home() / '使用说明.txt'
        if not path.exists():
            path = Path(__import__('sys').executable).parent / '使用说明.txt'
        if path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        else:
            QMessageBox.information(self, '使用说明', '添加或拖入文件 → 选择输出格式和参数 → 开始处理。\n原文件保留。失败任务双击查看原因。\n硬件编码故障时选择 CPU 后重试。')

    def closeEvent(self, event):
        previews=self.close_preview()
        controller = getattr(self, 'controller', None)
        if controller and not controller.exiting:
            self.save_settings()
            if controller.preferences.get('visible',True):
                controller.pet.show()
            if controller.pet.isVisible() or controller.tray.isVisible():
                self.hide()
            else:
                # Kiosk shells may have no notification area. Leave a way back.
                self.showMinimized()
            event.ignore()
            return
        self.closing = True
        if hasattr(self,'information_page'):self.information_page.stop()
        if self.busy:
            self.worker.cancel(True)
        for inspector in self.inspectors:
            inspector.cancel_event.set()
        if self.detector:
            self.detector.cancel_event.set()
        threads = [*previews, *self.inspectors, self.worker, self.detector,*getattr(getattr(self,'information_page',None),'loaders',[])]
        if any(thread and thread.isRunning() for thread in threads):
            self.status.setText('正在停止后台任务并清理临时文件…')
            self.refresh_controls()
            event.ignore()
            QTimer.singleShot(150, self.close)
        else:
            self.save_settings()
            event.accept()
