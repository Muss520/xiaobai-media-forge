"""A read-only, searchable session record. The queue and original jobs stay untouched."""
from PySide6.QtCore import Qt, QTimer, QSignalBlocker
from PySide6.QtGui import QShortcut, QKeySequence
from PySide6.QtWidgets import (QApplication,QComboBox,QDialog,QHBoxLayout,QLineEdit,
    QListWidget,QListWidgetItem,QPlainTextEdit,QPushButton,QSplitter,QVBoxLayout)
from .models import human_size
from .results import choose_report, open_path
from .task_details import ElidedLabel


class BatchReview(QDialog):
    def __init__(self, center):
        super().__init__(center,Qt.Window|Qt.WindowCloseButtonHint|Qt.WindowMaximizeButtonHint)
        self.setObjectName('batchReview')
        self.host = center.controller.window
        self.setWindowTitle('批次明细 · 小白媒体工坊')
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.jobs = ()
        self.visible_jobs = ()
        root = QVBoxLayout(self)
        self.heading = ElidedLabel()
        self.heading.setObjectName('sectionTitle')
        root.addWidget(self.heading)
        tools = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText('搜索文件名、目录或失败原因')
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.apply_filter)
        tools.addWidget(self.search,1)
        self.filter = QComboBox()
        self.filter.setAccessibleName('按结果筛选')
        self.filter.currentIndexChanged.connect(self.apply_filter)
        tools.addWidget(self.filter)
        root.addLayout(tools)
        self.split = QSplitter(Qt.Vertical)
        self.split.setChildrenCollapsible(False)
        self.split.setHandleWidth(8)
        self.listing = QListWidget()
        self.listing.setAlternatingRowColors(True)
        self.listing.setUniformItemSizes(True)
        self.listing.setTextElideMode(Qt.ElideMiddle)
        self.listing.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.listing.currentRowChanged.connect(self.show_selected)
        self.listing.itemDoubleClicked.connect(self.preview)
        self.listing.setMinimumHeight(65)
        self.listing.setToolTip('双击或按空格，对比原文件与导出结果')
        self.info = QPlainTextEdit()
        self.info.setReadOnly(True)
        self.info.setObjectName('recordInfo')
        self.info.setMinimumHeight(66)
        self.info.setTabChangesFocus(True)
        self.info.setAccessibleName('选中项的状态、路径与处理原因')
        self.split.addWidget(self.listing)
        self.split.addWidget(self.info)
        self.split.setSizes([260,140])
        root.addWidget(self.split,1)
        self.feedback = ElidedLabel()
        self.feedback.setObjectName('muted')
        root.addWidget(self.feedback)
        actions = QHBoxLayout()
        self.copy_btn = QPushButton('复制详情')
        self.copy_btn.clicked.connect(self.copy_selected)
        self.open_btn = QPushButton('打开目录')
        self.open_btn.clicked.connect(self.open_folder)
        self.preview_btn = QPushButton('预览')
        self.preview_btn.clicked.connect(self.preview)
        self.report = QPushButton('导出清单')
        self.report.setToolTip('仅导出当前筛选结果，包含完整路径和失败原因')
        self.report.clicked.connect(lambda:choose_report(self,self.visible_jobs))
        self.done_btn = QPushButton('完成')
        self.done_btn.setObjectName('primary')
        self.done_btn.clicked.connect(self.close)
        for button in (self.copy_btn,self.open_btn,self.preview_btn,self.report,self.done_btn):
            button.setAutoDefault(False)
            actions.addWidget(button)
        root.addLayout(actions)
        self.find_key=QShortcut(QKeySequence('Ctrl+F'),self)
        self.find_key.activated.connect(self.focus_search)
        self.preview_key=QShortcut(QKeySequence('Space'),self.listing,context=Qt.WidgetShortcut)
        self.preview_key.activated.connect(self.preview)
        self.reset_note=QTimer(self,singleShot=True,interval=1600)
        self.reset_note.timeout.connect(self.note)
        self.host.motion.watch_buttons(self)
        self.setMinimumWidth(465)
        self.fit_actions()
        area=self.screen().availableGeometry()
        self.resize(min(820,area.width()-48),min(610,area.height()-48))

    def fit_actions(self):
        short=self.width()<self.fontMetrics().horizontalAdvance('文')*16+245
        for b,label,narrow in ((self.copy_btn,'复制详情','复制'),(self.report,'导出清单','清单'),
                               (self.open_btn,'打开目录','目录')):
            b.setText(narrow if short else label)
            b.setAccessibleName(label)
            if not b.toolTip(): b.setToolTip(label)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self,'done_btn'):
            self.fit_actions()
            self.split.setOrientation(Qt.Horizontal if self.width()>920 else Qt.Vertical)

    def focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def load(self, record):
        if self.jobs is not record[1]:
            self.jobs = record[1]
            self.heading.setText(record[0])
            with QSignalBlocker(self.filter), QSignalBlocker(self.search):
                self.search.clear()
                self.filter.clear()
                self.filter.addItem(f'全部  {len(self.jobs)}','')
                for status in ('失败','已取消','完成'):
                    count=sum(j.status==status for j in self.jobs)
                    if count:
                        self.filter.addItem(f'{status}  {count}',status)
            self.apply_filter()
        if self.isMinimized(): self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def apply_filter(self,*_):
        selected=self.selected()
        status=self.filter.currentData()
        text=self.search.text().strip().casefold()
        def keep(job):
            if status and status!=job.status:
                return False
            if not text:
                return True
            values=(job.path, *job.inputs, *job.outputs, job.output or '', job.error)
            return any(text in str(v).casefold() for v in values)
        self.visible_jobs=tuple(job for job in self.jobs if keep(job))
        with QSignalBlocker(self.listing):
            self.listing.clear()
            row=0
            for index,job in enumerate(self.visible_jobs):
                if selected is job:
                    row=index
                item=QListWidgetItem(f'{job.status}    {job.path.name}')
                item.setToolTip(str(job.path))
                self.listing.addItem(item)
            self.listing.setCurrentRow(row if self.visible_jobs else -1)
        self.show_selected()

    def selected(self):
        row=self.listing.currentRow()
        return self.visible_jobs[row] if 0<=row<len(self.visible_jobs) else None

    def show_selected(self,*_):
        job=self.selected()
        for action in (self.copy_btn,self.open_btn,self.preview_btn,self.report):
            action.setEnabled(bool(job))
        self.note()
        if not job:
            self.info.setPlainText('没有匹配的记录，请调整筛选条件。')
            return
        lines=[]
        if job.error:
            lines.append(job.error.strip())
        if job.info:
            media=f'{job.info.width} × {job.info.height}    {human_size(job.info.size)}'
            if job.status=='完成':
                media+='  →  '+human_size(job.output_size)
            lines.append(media)
        lines += ['原件    '+str(p) for p in (job.inputs or (job.path,))]
        outputs=job.outputs or ((job.output,) if job.output else ())
        if job.status=='完成':
            lines += ['结果    '+str(p) for p in outputs]
        self.info.setPlainText('\n'.join(lines))
        self.open_btn.setToolTip('打开结果所在目录' if job.output else '打开原文件所在目录')

    def note(self):
        self.feedback.setText(f'显示 {len(self.visible_jobs)} / {len(self.jobs)} 项    ·    清单仅包含筛选结果')

    def copy_selected(self):
        if self.selected():
            QApplication.clipboard().setText(self.info.toPlainText())
            self.feedback.setText('已复制当前项详情，包含完整路径')
            self.reset_note.start()

    def open_folder(self):
        job=self.selected()
        if job:
            path=job.output or job.path
            open_path(self,path if path.is_dir() else path.parent)

    def preview(self,*_):
        job=self.selected()
        if job:
            self.host.preview_jobs(self.visible_jobs,job)
