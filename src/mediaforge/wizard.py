"""Three steps with an explicit batch scope, shared settings and a fixed action row."""
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QSignalBlocker, QSize
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QListWidget, QListWidgetItem, QLineEdit, QScrollArea, QMenu, QFileDialog, QAbstractItemView,
    QSizePolicy)
from .batch_widgets import DropPanel, StepLine, FileDelegate
from .motion import SmoothProgress
from .results import TERMINAL, open_results, choose_report, open_path, size_summary
from .simple import QuickForm
from .task_details import ElidedLabel
from .workflow import job_kind, make_request

NOT_READY = {'完成', '排队中', '处理中', '待读取'}


class SimplePage(QWidget):
    def __init__(self, window, store):
        super().__init__()
        self.window = window
        self.step = 0
        self.compact = False
        self.batch_jobs = []
        self.scope = None
        self.shown = {}
        self.items = {}
        self.summary_due = QTimer(self, singleShot=True, interval=75)
        self.summary_due.timeout.connect(self.update_summary)
        self.layout_box = box = QVBoxLayout(self)
        box.setContentsMargins(2, 6, 2, 2)
        box.setSpacing(10)
        self.steps = StepLine(window.motion)
        self.steps.previous.connect(lambda: self.set_step(0) if not self.locked() else None)
        box.addWidget(self.steps)
        self.drop = DropPanel(window)
        box.addWidget(self.drop, 1)

        self.tools = QWidget()
        row = QHBoxLayout(self.tools)
        row.setSpacing(6)
        row.setContentsMargins(0,0,0,0)
        self.add = QPushButton('添加文件')
        self.add.clicked.connect(window.choose_files)
        self.add.setToolTip('可一次选择多个文件（Ctrl+O）')
        self.folder = QPushButton('添加文件夹')
        self.folder.clicked.connect(window.choose_folder)
        self.folder.setToolTip('自动包含子文件夹（Ctrl+Shift+O）')
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText('搜索文件名或路径')
        self.search.setToolTip('搜索文件名或路径（Ctrl+F）')
        self.search.setMinimumWidth(65)
        self.search.textChanged.connect(self.filter_rows)
        self.filter = QComboBox()
        for name,key in [('全部',''),('图片','image'),('视频','video'),('Live Photo','live'),
                         ('待处理','待处理'),('已完成','完成'),('失败','失败'),('已取消','已取消')]:
            self.filter.addItem(name,key)
        self.filter.currentIndexChanged.connect(self.filter_rows)
        self.preview=QPushButton('预览')
        self.preview.setToolTip('预览原片，完成后可对照查看结果（空格）')
        self.preview.clicked.connect(lambda:window.preview_current())
        self.more = QPushButton('更多')
        self.more.setToolTip('全选、清理任务或导出本批清单')
        self.more.clicked.connect(lambda:self.menu(self.more.mapToGlobal(self.more.rect().bottomLeft())))
        for button in (self.add, self.folder, self.preview, self.more):
            button.setObjectName('batchTool')
        row.addWidget(self.add)
        row.addWidget(self.folder)
        row.addWidget(self.search,1)
        row.addWidget(self.filter)
        row.addWidget(self.preview)
        row.addWidget(self.more)
        box.addWidget(self.tools)

        self.result_summary = ElidedLabel()
        self.result_summary.setObjectName('batchSummary')
        box.addWidget(self.result_summary)
        self.progress = SmoothProgress()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        box.addWidget(self.progress)
        self.list = QListWidget()
        self.list.setObjectName('simpleFiles')
        self.list.setSelectionMode(QListWidget.ExtendedSelection)
        self.list.setUniformItemSizes(True)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setMinimumHeight(60)
        self.list.setMouseTracking(True)
        self.list.setItemDelegate(FileDelegate(self.list, self.shown))
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(lambda pos:self.menu(self.list.viewport().mapToGlobal(pos)))
        self.list.itemDoubleClicked.connect(self.double_click)
        self.list.itemSelectionChanged.connect(self.update_selection)
        self.list.installEventFilter(self)
        box.addWidget(self.list, 1)
        self.form = QuickForm(store)
        self.form.setObjectName('wizardOptions')
        self.form.setAttribute(Qt.WA_StyledBackground, True)
        self.form_scroll = QScrollArea()
        self.form_scroll.setWidgetResizable(True)
        self.form_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.form_scroll.setWidget(self.form)
        self.form.follow_expansion(self.form_scroll, window.motion)
        self.form.layout.setContentsMargins(16,12,16,12)
        box.addWidget(self.form_scroll, 1)
        self.save_row = QWidget()
        save = QHBoxLayout(self.save_row)
        save.setContentsMargins(0,0,0,0)
        self.location = QComboBox()
        self.location.addItems(['原目录归组', '指定目录'])
        self.location.currentIndexChanged.connect(self.update_location)
        self.folder_name = QLineEdit()
        self.folder_name.setPlaceholderText('文件夹名称，留空按日期命名')
        self.destination = QLineEdit()
        self.destination.setText(window.output.text())
        self._destination_override = False
        self.destination.textEdited.connect(self.override_destination)
        window.output.textChanged.connect(self.sync_destination)
        self.destination.setToolTip(self.destination.text())
        self.destination.textChanged.connect(self.destination.setToolTip)
        self.browse = QPushButton('选择')
        self.browse.clicked.connect(self.choose_location)
        for w in (self.location, self.folder_name, self.destination, self.browse):
            save.addWidget(w, int(isinstance(w,QLineEdit)))
        box.addWidget(self.save_row)

        self.detail = ElidedLabel()
        self.detail.setTextFormat(Qt.PlainText)
        self.detail.setObjectName('taskDetail')
        box.addWidget(self.detail)
        self.actions = actions = QHBoxLayout()
        actions.setSpacing(7)
        self.save_hint = ElidedLabel()
        self.save_hint.setObjectName('muted')
        actions.addWidget(self.save_hint, 1)
        self.back = self.button('上一步',lambda:self.set_step(0))
        self.schemes = self.button('常用方案',window.show_profiles)
        self.schemes.setToolTip('保存或套用本次素材类型的参数（Ctrl+Shift+P）')
        self.undo = self.button('撤销移除',window.undo_remove)
        self.undo.setToolTip('恢复最近一次从任务列表移除的素材（Ctrl+Z）')
        self.remove = self.button('移除选中',self.remove_selected)
        self.remove.setToolTip('只从列表移除，不会删除原文件（Delete）')
        self.only_selected = self.button('仅处理选中',self.select_scope)
        self.only_selected.setToolTip('只为选中的未完成任务设置输出参数')
        self.stop_scan = self.button('停止导入',window.stop_import)
        self.retry = self.button('重试失败',lambda:self.start(True))
        self.pause = self.button('暂停队列',window.toggle_pause)
        self.pause.setToolTip('完成当前文件后暂停，继续时从下一项开始')
        self.cancel = self.button('取消本批',window.cancel_batch)
        self.open = self.button('打开结果',self.open_results)
        self.open.setObjectName('primary')
        self.begin = self.button('下一步',self.next)
        self.begin.setObjectName('primary')
        box.addLayout(actions)
        self.update_location()
        self.refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.adjust_density()

    def adjust_density(self):
        if not hasattr(self,'begin'):
            return
        self.compact = self.height() < 405 or (self.height() < 490 and self.fontMetrics().height() > 32)
        narrow = self.width() < self.fontMetrics().horizontalAdvance('添加文件添加文件夹搜索文件或路径更多')+290
        self.preview.setVisible(not narrow or self.step==2)
        self.add.setText('文件' if narrow else '添加文件')
        self.folder.setText('文件夹' if narrow else '添加文件夹')
        self.search.setPlaceholderText('搜索' if narrow else '搜索文件名或路径')
        self.layout_box.setSpacing(6 if self.compact else 10)
        self.steps.setVisible(not self.compact or self.step == 0)
        if self.step == 1:
            self.result_summary.setVisible(not self.compact)
        if self.compact and self.step!=1:
            self.detail.hide()

    def eventFilter(self,obj,event):
        from PySide6.QtCore import QEvent
        if obj is self.list and event.type() == QEvent.KeyPress and event.key() == Qt.Key_Delete:
            self.remove_selected()
            return True
        return super().eventFilter(obj,event)

    def button(self, name, callback):
        button = QPushButton(name)
        button.clicked.connect(callback)
        self.actions.addWidget(button)
        return button

    def jobs(self):
        return [job for group in self.window.jobs.values() for job in group]

    def locked(self):
        return bool(self.window.busy or self.window.closing or self.window.inspectors
                    or getattr(self.window,'preparing',False))

    def update_location(self):
        custom = self.location.currentIndex()==1
        self.folder_name.setVisible(not custom)
        self.destination.setVisible(custom)
        self.browse.setVisible(custom)
        if self.step == 1:
            self.save_hint.setText('集中保存 · 重名自动编号' if custom else '在每个原目录旁新建文件夹')

    def override_destination(self, text):
        self._destination_override = bool(text)

    def sync_destination(self, text):
        if not self._destination_override:
            self.destination.setText(text)

    def choose_location(self):
        chosen = QFileDialog.getExistingDirectory(self, '选择本批输出目录',self.destination.text())
        if chosen:
            self.override_destination(chosen)
            self.destination.setText(chosen)

    def set_step(self, step):
        if self.window.busy and step != 2:
            return
        self.step = step
        if step == 0:
            self.scope = None
        self.detail.setText('')
        self.refresh()
        if step == 1:
            self.form_scroll.verticalScrollBar().setValue(0)

    def selected(self):
        return [self.shown[item.data(Qt.UserRole)] for item in self.list.selectedItems()
                if not item.isHidden() and item.data(Qt.UserRole) in self.shown]

    def select_scope(self):
        jobs = [job for job in self.selected() if job.status not in NOT_READY]
        if jobs and not self.locked():
            self.scope = {j.id for j in jobs}
            self.set_step(1)

    def next(self):
        if self.locked():
            return
        if self.step == 0:
            self.scope = {j.id for j in self.visible_pending()}
            if self.scope:
                self.set_step(1)
        elif self.step == 1:
            self.start()
        else:
            self.set_step(0)

    def reset_filter(self):
        with QSignalBlocker(self.search), QSignalBlocker(self.filter):
            self.search.clear()
            self.filter.setCurrentIndex(0)

    def visible_pending(self):
        return [job for key,job in self.shown.items()
                if job.status not in NOT_READY and not self.items[key].isHidden()]

    def update_row(self, job, force=False):
        item = self.items.get(job.id)
        if item is None:
            if not force:
                return
            item = QListWidgetItem()
            item.setData(Qt.UserRole,job.id)
            self.list.addItem(item)
            self.items[job.id] = item
        status = job.status
        text = f'{job.path.name}   ·   {status}'
        if text != item.text():
            item.setText(text)
        icon = self.window.thumbnails.get(job.id)
        if icon and icon.cacheKey() != item.icon().cacheKey():
            item.setIcon(icon)
        hint = str(job.path) + ('\n'+job.error if job.error else '\n'+str(job.output) if job.output else '')
        if hint != item.toolTip():
            item.setToolTip(hint)
        if not force:
            if self.filter.currentIndex():
                self._filter_item(item,job)
            self.list.viewport().update(self.list.visualItemRect(item))
            if self.step == 2 and not self.summary_due.isActive():
                self.summary_due.start()

    def _filter_item(self, item, job):
        query = self.search.text().strip().casefold()
        mode = self.filter.currentData()
        hide = bool((query and query not in str(job.path).casefold())
                    or (mode and mode not in (job_kind(job),job.status)))
        if hide != item.isHidden():
            if hide:
                item.setSelected(False)
            item.setHidden(hide)

    def filter_rows(self):
        with QSignalBlocker(self.list):
            for key,job in self.shown.items():
                self._filter_item(self.items[key],job)
        self.update_selection()

    def update_selection(self):
        if not hasattr(self, 'begin'):
            return
        selected = self.selected()
        locked = self.locked()
        ready = self.step == 0 and not locked
        self.preview.setEnabled(any(not item.isHidden() for item in self.items.values()))
        self.undo.setVisible(ready and bool(self.window.removed) and not selected)
        self.remove.setVisible(ready and bool(selected))
        self.only_selected.setVisible(ready and any(j.status not in NOT_READY for j in selected))
        if self.step == 0:
            count = len(self.visible_pending())
            self.begin.setEnabled(not locked and count > 0)
            self.begin.setText(f'下一步 · {count} 项' if count else '下一步')
            self.begin.setToolTip('对筛选范围内的所有未完成任务设置参数')
            if not self.window.inspectors:
                self.save_hint.setText(f'已选 {len(selected)} 项' if selected else
                                       f'共 {len(self.shown)} 项 · 待处理 {count} 项' if self.shown else
                                       '所有处理均在本机完成，原文件始终保留')
        job = selected[0] if len(selected)==1 else None
        if self.step != 1 and not self.window.inspectors:
            self.detail.setText(job.error or str(job.output or job.path) if job else '')
            self.detail.setVisible(bool(job) and not self.compact)

    def refresh(self):
        jobs = self.jobs()
        if self.window.busy and not self.window.is_metadata_batch():
            self.step = 2
        requested = self.batch_jobs if self.step==2 and self.batch_jobs else jobs
        keys = {job.id for job in requested}
        if self.step == 2 and self.steps.current != 2 or self.step == 0 and self.steps.current == 2:
            self.reset_filter()
        with QSignalBlocker(self.list):
            if not keys.intersection(self.items):
                self.items.clear()
                self.list.clear()
            else:
                for key in self.items.keys() - keys:
                    self.list.takeItem(self.list.row(self.items.pop(key)))
            self.shown.clear()
            for row,job in enumerate(requested):
                self.shown[job.id] = job
                self.update_row(job,True)
                # Reinsert just the displaced item after undo or switching list scopes.
                if self.list.item(row) is not self.items[job.id]:
                    old=self.list.row(self.items[job.id])
                    if old>=0:
                        item=self.list.takeItem(old)
                        self.list.insertItem(row,item)
        self.steps.set_step(self.step, not self.locked())
        self.adjust_density()
        picking = self.step == 0
        configuring = self.step == 1
        results = self.step == 2
        locked = self.locked()
        working = self.window.busy and not self.window.is_metadata_batch()
        scanning = bool(self.window.inspectors)
        empty = picking and not jobs
        self.drop.setVisible(empty)
        self.drop.setEnabled(not locked)
        self.tools.setVisible(not configuring and not empty)
        self.add.setVisible(picking)
        self.folder.setVisible(picking)
        self.add.setEnabled(not locked)
        self.folder.setEnabled(not locked)
        self.list.setVisible(not configuring and not empty)
        self.form_scroll.setVisible(configuring)
        self.form.setEnabled(not locked)
        self.save_row.setVisible(configuring)
        self.save_row.setEnabled(not locked)
        self.result_summary.setVisible(results or configuring and not self.compact)
        self.back.setVisible(configuring)
        self.back.setEnabled(not locked)
        self.schemes.setVisible(configuring)
        self.schemes.setEnabled(not locked)
        self.cancel.setVisible(results and working)
        self.pause.setVisible(results and working and len(self.batch_jobs)>1)
        self.stop_scan.setVisible(scanning)
        self.retry.setVisible(results and not locked and any(j.status=='失败' for j in requested))
        self.open.setVisible(results and not working and any(j.status=='完成' for j in requested))
        self.begin.setVisible(not empty and not working and not scanning)
        role = 'returnToList' if results and not self.open.isHidden() else 'primary'
        if self.begin.objectName()!=role:
            self.begin.setObjectName(role)
            self.begin.style().unpolish(self.begin)
            self.begin.style().polish(self.begin)
            self.begin.updateGeometry()
        self.progress.setVisible(results and bool(self.batch_jobs))
        self.detail.setVisible(False)
        self.begin.setEnabled(not locked)
        if configuring:
            chosen = [job for job in jobs if job.status not in NOT_READY
                      and (self.scope is None or job.id in self.scope)]
            self.form.set_jobs(chosen)
            self.begin.setEnabled(bool(chosen) and not locked)
            self.begin.setText('开始转换')
            from .models import human_size
            total = sum(j.info.size for j in chosen if j.info)
            same = '同类素材共用一组设置' if len(chosen)>1 else chosen[0].path.name if chosen else '暂无待处理项'
            volume = '  ·  ' + human_size(total) if total and all(j.info for j in chosen) else ''
            self.result_summary.setText(f'本次转换 {len(chosen)} 项{volume}    /    {same}')
            self.update_location()
        elif results:
            self.begin.setText('返回列表')
            self.update_summary()
        self.filter_rows()
        if scanning:
            self.import_feedback(self.window.status.text())

    def import_feedback(self, message):
        self.save_hint.setText(message)
        self.save_hint.setToolTip(message)

    def update_summary(self):
        if self.step != 2:
            return
        jobs = self.batch_jobs
        completed = sum(j.status=='完成' for j in jobs)
        failed = sum(j.status=='失败' for j in jobs)
        cancelled = sum(j.status=='已取消' for j in jobs)
        done = completed + failed + cancelled
        worker = self.window.worker
        if self.window.busy and getattr(worker,'paused',False):
            state = '队列已暂停' if worker.waiting else '当前文件完成后暂停'
        elif getattr(self.window,'preparing',False) and not self.window.busy:
            state = '导出前检查'
        elif self.window.busy:
            state = f'处理中  {min(done+1,len(jobs))} / {len(jobs)}'
        else:
            state = f'共 {len(jobs)} 项'
        self.pause.setText('继续处理' if getattr(worker,'paused',False) else '暂停队列')
        parts = [state, f'完成 {completed}']
        if failed:
            parts.append(f'失败 {failed}')
        if cancelled:
            parts.append(f'取消 {cancelled}')
        self.result_summary.setText('   ·   '.join(parts))
        if jobs:
            progress = sum(100 if j.status in TERMINAL else min(99,j.progress) for j in jobs)//len(jobs)
            status = '完成' if completed == len(jobs) else '失败' if done == len(jobs) else '处理中'
            self.progress.motion.reduced = self.window.reduce_motion.isChecked()
            self.progress.set_progress(progress, status)
            self.save_hint.setText((f'总进度 {min(progress,99)}%' if done<len(jobs) else size_summary(jobs))
                                   or '双击任务查看详情')

    def start(self, retry=False):
        if self.locked():
            return
        jobs = [j for j in self.batch_jobs if j.status=='失败'] if retry else list(self.form.media_jobs)
        if not jobs:
            return
        try:
            controller = getattr(self.window,'controller',None)
            if retry and getattr(self,'last_request',None) and {j.id for j in jobs} <= {i.job.id for i in self.last_request.items}:
                from .workflow import retry_request
                request = retry_request(self.last_request, prefix=getattr(controller,'preferences',{}).get('folder_prefix','转换结果'))
            else:
                if retry:
                    self.form.set_jobs(jobs)
                output = None
                if self.location.currentIndex():
                    path = self.destination.text().strip()
                    if not path or not Path(path).is_absolute():
                        raise ValueError('请选择一个完整的输出目录。')
                    output = Path(path)
                request = make_request(jobs, self.form.options(),
                    self.folder_name.text().strip() if not output else '', output=output,
                    prefix=getattr(controller,'preferences',{}).get('folder_prefix','转换结果'))
            self.last_request = request
            self.batch_jobs = jobs
            self.window.save_settings()
            if controller:
                controller.submit_request(request)
            else:
                self.window.execute_request(request)
            self.set_step(2)
        except Exception as error:
            self.detail.setText(str(error))
            self.detail.show()

    def double_click(self, item):
        job = self.shown.get(item.data(Qt.UserRole))
        if not job:
            return
        if job.status == '完成' and job.output:
            open_path(self, job.output)
        elif job.error:
            self.window.show_error(job)
        else:
            self.select_scope()

    def menu(self, pos):
        selected = self.selected()
        menu = QMenu(self)
        from .icons import apply_icon
        apply_icon(menu.addAction('快速预览    空格',lambda:self.window.preview_current()),'eye')
        menu.addSeparator()
        menu.addAction('全选当前列表    Ctrl+A', self.list.selectAll)
        menu.addAction('反选当前列表',self.invert_selection)
        menu.addAction('取消选择', self.list.clearSelection)
        if self.window.removed and not self.locked():
            menu.addAction('撤销上次移除    Ctrl+Z',self.window.undo_remove)
        if len(selected)==1:
            job = selected[0]
            menu.addAction('打开原文件所在目录', lambda:open_path(self,job.path.parent))
            if job.error:
                menu.addAction('查看失败原因', lambda:self.window.show_error(job))
        if not self.locked():
            menu.addSeparator()
            if self.step==0:
                menu.addAction('常用方案',self.window.show_profiles)
                menu.addAction('移除选中    Delete',self.remove_selected).setEnabled(bool(selected))
                menu.addAction('清理已完成项',self.window.clear_completed).setEnabled(any(j.status=='完成' for j in self.jobs()))
                menu.addAction('清空列表',self.window.clear_all_jobs)
            if self.step==2:
                menu.addAction('导出本批清单（CSV）',lambda:choose_report(self,self.batch_jobs))
        if self.window.busy and self.step==2:
            menu.addAction('取消当前文件，继续下一项',self.window.skip_current)
        menu.exec(pos)
        menu.deleteLater()

    def invert_selection(self):
        with QSignalBlocker(self.list):
            for item in self.items.values():
                if not item.isHidden():
                    item.setSelected(not item.isSelected())
        self.update_selection()

    def remove_selected(self):
        if self.step == 0 and not self.locked():
            self.window.remove_ids({job.id for job in self.selected()})

    def open_results(self):
        open_results(self, self.batch_jobs)
