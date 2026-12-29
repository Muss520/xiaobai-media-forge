"""Session-only task control. Waiting plans can move, active plans stay immutable."""
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QSignalBlocker
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QPushButton, QTabWidget, QVBoxLayout, QWidget)

from .results import TERMINAL, choose_report, open_results, size_summary
from .task_details import ElidedLabel

ORIGIN = {'simple':'小白模式', 'advanced':'专业模式', 'pet':'快捷投喂', 'information':'信息模式'}


def remember_result(request):
    # Keep independent result data, without images, edits, full metadata or pending drafts.
    jobs = tuple(replace(item.job, parameters=None, metadata_report=[],
                         info=replace(item.job.info, metadata={}) if item.job.info else None)
                 for item in request.items)
    success, failed, skipped = (sum(j.status == state for j in jobs)
                                for state in ('完成','失败','已取消'))
    time = datetime.now().strftime('%H:%M:%S')
    caption = f'{time}    {ORIGIN.get(request.origin, "任务")}    完成 {success}'
    if failed:
        caption += f'   失败 {failed}'
    if skipped:
        caption += f'   取消 {skipped}'
    return caption, jobs


class TaskCenter(QDialog):
    def __init__(self, controller):
        super().__init__(controller.window, Qt.Window | Qt.WindowMaximizeButtonHint | Qt.WindowCloseButtonHint)
        self.controller = controller
        self.setWindowTitle('任务中心 · 小白媒体工坊')
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAcceptDrops(True)
        self.timer = QTimer(self, interval=250)
        self.timer.timeout.connect(self.refresh)
        self.queue_ids, self.history_ids = None, None
        self.review_dialog = None
        self.root = root = QVBoxLayout(self)
        root.setContentsMargins(18,16,18,16)
        root.setSpacing(10)
        self.status = ElidedLabel()
        self.status.setObjectName('sectionTitle')
        self.current = ElidedLabel()
        self.current.setObjectName('muted')
        summary = QHBoxLayout()
        summary.addWidget(self.status, 2)
        summary.addWidget(self.current, 3)
        root.addLayout(summary)
        controls = QHBoxLayout()
        self.pause = self.action(controls, '暂停队列', controller.window.toggle_pause)
        self.skip = self.action(controls, '跳过当前', controller.window.skip_current)
        self.cancel = self.action(controls, '取消本批', self.cancel_active)
        self.pause.setToolTip('当前文件完成后暂停，继续时从下一项开始')
        self.skip.setToolTip('终止正在处理的一项并清理未完成文件')
        self.cancel.setToolTip('仅取消当前批次中尚未完成的项目')
        controls.addStretch()
        root.addLayout(controls)
        self.tabs = QTabWidget()
        self.tabs.setObjectName('taskTabs')
        from PySide6.QtWidgets import QSizePolicy
        self.tabs.setMinimumHeight(144)
        self.tabs.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        root.addWidget(self.tabs, 1)
        waiting = QWidget()
        self.tabs.addTab(waiting, '等待处理')
        queue = QVBoxLayout(waiting)
        self.listing = self.list_widget(queue)
        self.listing.currentRowChanged.connect(self.buttons)
        bar = QHBoxLayout()
        self.earlier = self.action(bar, '上移', lambda: self.move_request(-1))
        self.later = self.action(bar, '下移', lambda: self.move_request(1))
        bar.addStretch()
        self.remove = self.action(bar, '取消选中批次', self.cancel_selected)
        queue.addLayout(bar)
        completed = QWidget()
        self.tabs.addTab(completed, '本次记录')
        history = QVBoxLayout(completed)
        self.history = self.list_widget(history)
        self.history.setObjectName('sessionHistory')
        self.history.currentRowChanged.connect(self.buttons)
        self.history.itemDoubleClicked.connect(self.review_history)
        self.history.setToolTip('双击查看文件明细、失败原因和前后对比')
        self.saved = ElidedLabel()
        history.addWidget(self.saved)
        row = QHBoxLayout()
        self.clear = self.action(row, '清空记录', self.clear_history)
        self.clear.setToolTip('仅移除本次记录中的条目，保留任务列表和所有结果文件')
        row.addStretch()
        self.review = self.action(row, '查看明细', self.review_history)
        self.review.setToolTip('查找失败项或预览导出结果')
        self.report = self.action(row, '导出清单', self.write_history)
        self.open = self.action(row, '打开结果', self.open_history)
        history.addLayout(row)
        self.tip = QLabel()
        self.tip.setWordWrap(True)
        self.tip.setObjectName('muted')
        root.addWidget(self.tip)
        footer = QHBoxLayout()
        from .icons import apply_icon
        self.add_btn=self.action(footer,'添加文件',self.add_files)
        self.folder_btn=self.action(footer,'添加文件夹',self.add_folder)
        apply_icon(self.add_btn,'files')
        apply_icon(self.folder_btn,'folder')
        footer.addStretch()
        self.action(footer, '完成', self.close).setObjectName('primary')
        root.addLayout(footer)
        self.tabs.currentChanged.connect(self.buttons)
        self.setMinimumWidth(465)
        area = self.screen().availableGeometry()
        self.tip.setVisible(area.height()>=590)
        self.resize(min(760, area.width()-50),min(600,area.height()-60))
        self.refresh()
        if controller.history and not controller.active_worker and not controller.pending:
            self.tabs.setCurrentIndex(1)
        self.timer.start()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        tight = self.height() < 540 or self.height() < 575 and self.fontMetrics().height()>28
        self.root.setSpacing(6 if tight else 10)
        self.root.setContentsMargins(*( (10,6,10,6) if tight else (18,16,18,16) ))
        self.tip.setVisible(not tight)
        short = self.width() < self.fontMetrics().horizontalAdvance('文')*16+195
        for btn,full,brief in ((self.pause,'暂停队列','暂停'),(self.skip,'跳过当前','跳过'),(self.cancel,'取消本批','取消本批')):
            if btn!=self.pause or not self.controller.active_worker:
                btn.setText(brief if short else full)
        self.remove.setText('取消选中' if short else '取消选中批次')
        self.add_btn.setText('文件' if short else '添加文件')
        self.folder_btn.setText('文件夹' if short else '添加文件夹')
        for button,text in ((self.clear,'清空记录'),(self.review,'查看明细'),(self.report,'导出清单'),(self.open,'打开结果')):
            button.setText((text[:2] if button==self.clear else text[-2:]) if short else text)
            button.setAccessibleName(text)
            if not button.toolTip():
                button.setToolTip(text)

    @staticmethod
    def action(row, text, callback):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(callback)
        row.addWidget(button)
        return button

    @staticmethod
    def list_widget(layout):
        widget = QListWidget()
        widget.setMinimumHeight(42)
        widget.setTextElideMode(Qt.ElideMiddle)
        widget.setAlternatingRowColors(True)
        widget.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        layout.addWidget(widget, 1)
        return widget

    @staticmethod
    def fill(widget, entries):
        selected = widget.currentItem()
        token = selected.data(Qt.UserRole) if selected else None
        with QSignalBlocker(widget):
            widget.clear()
            if not entries:
                empty = QListWidgetItem('暂无记录' if widget.objectName() == 'sessionHistory' else '暂时没有等待中的批次')
                empty.setFlags(Qt.NoItemFlags)
                widget.addItem(empty)
                return
            chosen = 0
            for index, (key, text, hint) in enumerate(entries):
                item = QListWidgetItem(text)
                item.setToolTip(hint)
                item.setData(Qt.UserRole, key)
                widget.addItem(item)
                if token == key:
                    chosen = index
            widget.setCurrentRow(chosen)

    def refresh(self):
        c = self.controller
        worker = c.active_worker
        if worker:
            jobs = worker.jobs
            ready = sum(j.status in TERMINAL for j in jobs)
            current = next((j for j in jobs if j.status == '处理中'), None)
            status = '已暂停' if worker.waiting else '本项后暂停' if worker.paused else '处理中'
            if worker.cancel_all.is_set():
                status = '正在取消'
            self.status.setText(f'{status}    {ready} / {len(jobs)} 项已处理')
            self.current.setText(f'{min(99,current.progress)}%    {current.path.name}' if current else
                                 '点击继续处理下一项' if worker.waiting else '整理任务中…')
        else:
            self.status.setText('正在预检' if c.checks else '当前空闲')
            self.current.setText('处理结果可以在「本次记录」中查看' if c.history else '拖放文件或文件夹，确认参数后即可排队')
        tight = self.width() < self.fontMetrics().horizontalAdvance('文')*16+195
        self.pause.setText(('继续' if tight else '继续处理') if worker and worker.paused else ('暂停' if tight else '暂停队列'))
        active = bool(worker and not worker.cancel_all.is_set())
        self.pause.setEnabled(active and len(worker.jobs)>1)
        self.cancel.setEnabled(active)
        self.skip.setEnabled(active and not worker.waiting and any(j.status=='处理中' for j in worker.jobs))
        keys = tuple(id(r) for r in c.pending)
        if keys != self.queue_ids:
            self.queue_ids = keys
            self.tabs.setTabText(0, f'等待处理 · {len(keys)}')
            entries = []
            for request in c.pending:
                first = request.items[0].job.path
                name = ORIGIN.get(request.origin, '任务')
                text = f'{name}    {len(request.items)} 项    {first.name}'
                entries.append((str(id(request)),text,str(first)))
            self.fill(self.listing, entries)
        keys = tuple(id(entry) for entry in c.history)
        if keys != self.history_ids:
            self.history_ids = keys
            self.fill(self.history, [(str(id(entry)),entry[0],str(entry[1][0].path)) for entry in c.history])
        self.buttons()

    def selected(self, listing, collection):
        item = listing.currentItem()
        if item:
            key = item.data(Qt.UserRole)
            return next((obj for obj in collection if str(id(obj)) == key), None)

    def buttons(self):
        c = self.controller
        waiting = self.tabs.currentIndex() == 0
        for control in (self.pause,self.skip,self.cancel):
            control.setVisible(waiting or bool(c.active_worker))
        plan = self.selected(self.listing, c.pending)
        row = self.listing.currentRow()
        self.earlier.setEnabled(bool(plan and row > 0))
        self.later.setEnabled(bool(plan and 0 <= row < len(c.pending)-1))
        self.remove.setEnabled(plan is not None)
        item = self.selected(self.history, c.history)
        self.review.setEnabled(bool(item))
        self.report.setEnabled(bool(item))
        self.open.setEnabled(bool(item and any(j.output for j in item[1])))
        self.clear.setEnabled(bool(c.history))
        self.saved.setText(size_summary(item[1]) if item else '')
        self.saved.setVisible(bool(self.saved.full_text))
        self.tip.setText('记录仅在本次运行中保留，最多 20 批。清空记录不会删除文件。'
                         if self.tabs.currentIndex() else '可以随时追加文件。每批单独确认设置，调整顺序只影响等待中的批次。')

    def move_request(self, direction):
        queue = self.controller.pending
        plan = self.selected(self.listing, queue)
        if plan:
            row = next(i for i, item in enumerate(queue) if item is plan)
            target = row + direction
            if 0 <= target < len(queue):
                queue[row], queue[target] = queue[target], queue[row]
        self.refresh()

    def cancel_active(self):
        worker = self.controller.active_worker
        if worker:
            worker.cancel()
        self.refresh()

    def cancel_selected(self):
        plan = self.selected(self.listing, self.controller.pending)
        if plan:
            self.controller.cancel_waiting(plan)
        self.refresh()

    def clear_history(self):
        if self.review_dialog:
            self.review_dialog.close()
        self.controller.history.clear()
        self.refresh()

    def review_history(self,*_):
        record=self.selected(self.history,self.controller.history)
        if not record:
            return
        if self.review_dialog is None:
            from .batch_review import BatchReview
            self.review_dialog=card=BatchReview(self)
            card.finished.connect(lambda _:setattr(self,'review_dialog',None) if self.review_dialog is card else None)
        self.review_dialog.load(record)

    def open_history(self):
        item = self.selected(self.history, self.controller.history)
        if item:
            open_results(self, item[1])

    def write_history(self):
        item = self.selected(self.history, self.controller.history)
        if item:
            choose_report(self, item[1])

    def add_files(self):
        from .intake import SUPPORTED
        paths, _ = QFileDialog.getOpenFileNames(self, '追加素材', '', '媒体文件 (' +
                                                 ' '.join('*'+s for s in sorted(SUPPORTED)) + ')')
        if paths:
            self.controller.import_files([Path(p) for p in paths])

    def add_folder(self):
        path = QFileDialog.getExistingDirectory(self, '追加文件夹（包含子文件夹）')
        if path:
            self.controller.import_files([Path(path)])

    def dragEnterEvent(self, event):
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            event.acceptProposedAction()
            self.controller.import_files(paths)
