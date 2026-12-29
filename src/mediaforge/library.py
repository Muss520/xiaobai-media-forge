"""Main window commands for importing, selecting and removing batches."""
from pathlib import Path

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QFileDialog, QLineEdit, QTextEdit, QPlainTextEdit,
                               QAbstractSpinBox, QPushButton)
from .models import Job
from .intake import Scan, ScanWorker, discover, may_pair
from .queue import Inspector
from .workflow import job_kind


class LibraryActions:
    def setup_library(self):
        self._job_index = {}
        self._rows = {}
        self._import_read, self._import_total = 0, 0
        self._import_note = ''
        self._recent_folder = ''
        self._known_outputs = set()
        self._shortcuts = []
        self.viewer = None
        self.removed = []

    def bind_library_keys(self):
        commands = [('Ctrl+Shift+O', self.choose_folder), ('Ctrl+F', self.find_in_current_mode),
                    ('Alt+Return',self.open_task_details), ('Alt+Enter',self.open_task_details)]
        for seq, action in commands:
            key = QShortcut(QKeySequence(seq), self)
            key.activated.connect(action)
            self._shortcuts.append(key)
        for view in (self.simple_page.list,*self.tables.values()):
            undo=QShortcut(QKeySequence('Ctrl+Z'),view,context=Qt.WidgetShortcut)
            undo.activated.connect(self.undo_remove)
            self._shortcuts.append(undo)
            key=QShortcut(QKeySequence('Space'),view,context=Qt.WidgetShortcut)
            key.activated.connect(self.preview_current)
            self._shortcuts.append(key)
        quick=QShortcut(QKeySequence('Ctrl+P'),self)
        quick.activated.connect(self.preview_current)
        self._shortcuts.append(quick)
        for kind, table in self.tables.items():
            key = QShortcut(QKeySequence.Delete, table, context=Qt.WidgetShortcut)
            key.activated.connect(self.remove_selected)
            self._shortcuts.append(key)

    def preview_current(self,job=None):
        if self.closing:
            return
        component=0
        if self.ui_mode=='information':
            from dataclasses import replace
            page=self.information_page
            jobs=[]
            for source in page.jobs:
                out=page.outputs.get(source.id)
                jobs.append(replace(source,output=out.output,outputs=out.outputs) if out and out.status=='完成' else source)
            selected=page.job
            component=page.component.currentIndex()
        elif self.ui_mode=='advanced':
            table=self.tables[self.kind]
            group=self.jobs[self.kind]
            jobs=[j for row,j in enumerate(group) if not table.isRowHidden(row)]
            selected=group[table.currentRow()] if 0<=table.currentRow()<len(group) else None
            selection=self.selected_jobs(self.kind)
            if selection and selected not in selection:
                selected=selection[0]
        else:
            page=self.simple_page
            jobs=[page.shown[key] for i in range(page.list.count())
                  if not (item:=page.list.item(i)).isHidden() and (key:=item.data(Qt.UserRole)) in page.shown]
            selected=page.shown.get(page.list.currentItem().data(Qt.UserRole)) if page.list.currentItem() else None
            selection=page.selected()
            if selection and selected not in selection:
                selected=selection[0]
        if not jobs:
            return
        self.preview_jobs(jobs,job or selected or jobs[0],component)

    def preview_jobs(self,jobs,job,component=0):
        if self.closing or not jobs:
            return
        if self.viewer is None:
            from .viewer import PreviewDialog
            self.viewer=PreviewDialog(self)
        self.viewer.launch(jobs,job,component)

    def close_preview(self):
        if not self.viewer:
            return []
        if self.viewer.isVisible():
            self.viewer.reject()
        else:
            self.viewer.retire()
        return list(self.viewer.readers)

    def find_in_current_mode(self):
        if self.ui_mode == 'information':
            control = self.information_page.search
        elif self.ui_mode == 'simple':
            control = self.simple_page.search
        else:
            control = self.professional_search[self.kind]
        if control.isVisible():
            control.setFocus()
            control.selectAll()

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Undo) and not isinstance(QApplication.focusWidget(),
                (QLineEdit,QTextEdit,QPlainTextEdit,QAbstractSpinBox)) and self.ui_mode!='information' and self.removed:
            self.undo_remove()
            event.accept()
            return
        if event.matches(QKeySequence.Paste):
            editor = isinstance(QApplication.focusWidget(),(QLineEdit,QTextEdit,QPlainTextEdit,QAbstractSpinBox))
            if not editor and self.import_mime(QApplication.clipboard().mimeData()):
                event.accept()
                return
        super().keyPressEvent(event)

    def import_mime(self, mime):
        if not mime or not mime.hasUrls() or not self.can_import():
            return False
        paths = [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile() and u.toLocalFile()]
        if paths:
            self.import_paths(paths)
        return bool(paths)

    def can_import(self):
        return not self.closing and not self.busy and not getattr(self,'preparing',False)

    def import_paths(self, paths):
        if not paths or not self.can_import():
            return
        if self.ui_mode == 'information':
            self.information_page.add_paths(paths)
        else:
            self.add_files(paths)

    def choose_folder(self):
        if not self.can_import():
            return
        chosen = QFileDialog.getExistingDirectory(self, '添加文件夹（包含子文件夹）', self._recent_folder)
        if chosen:
            self._recent_folder = chosen
            self.import_paths([Path(chosen)])

    def choose_files(self):
        from .intake import SUPPORTED
        if not self.can_import():
            return
        pattern = '媒体文件 (' + ' '.join('*' + x for x in sorted(SUPPORTED)) + ')'
        files, _ = QFileDialog.getOpenFileNames(self, '添加媒体文件', self._recent_folder, pattern + ';;所有文件 (*)')
        if files:
            self._recent_folder = str(Path(files[0]).parent)
            self.add_files([Path(file) for file in files])

    def add_files(self, files, paired=False):
        if not self.can_import() or not files:
            return
        if getattr(self,'controller',None):
            self.controller.stop_play()
        if not self.inspectors:
            self._import_read, self._import_total = 0, 0
            self._import_note = ''
        if self.simple_page.step:
            self.simple_page.set_step(0)
        self.simple_page.reset_filter()
        paths = [Path(p) for p in files]
        # Single-file drags get an immediate row. Traversal and matching stay off the UI thread.
        if (len(paths) == 1 and paths[0].suffix and not str(paths[0]).startswith('\\\\')
                and paths[0].is_file()):
            import threading
            self.add_scan(discover(paths, threading.Event()))
            return
        prefix = getattr(getattr(self,'controller',None),'preferences',{}).get('folder_prefix','转换结果')
        worker = ScanWorker(paths, prefix, tuple(self._known_outputs))
        worker.progress.connect(self.import_status)
        worker.ready.connect(self.add_scan)
        self._watch_import(worker)
        self.import_status('正在整理素材…')
        self.refresh_controls()

    def import_status(self, text):
        self.status.setText(text)
        self.simple_page.import_feedback(text)

    def _watch_import(self, worker):
        self.inspectors.append(worker)
        worker.finished.connect(lambda w=worker:self.inspector_finished(w))
        worker.start()

    def add_scan(self, scan):
        sender = self.sender()
        if self.closing or isinstance(sender, ScanWorker) and sender.cancel_event.is_set():
            return
        known = {tuple(job.inputs) or (job.path,) for jobs in self.jobs.values() for job in jobs}
        new = []
        kinds = set()
        for entries in (scan.pairs, ((path,) for path in scan.paths)):
            for parts in entries:
                if parts in known:
                    scan.duplicates += 1
                    continue
                known.add(parts)
                job = Job(parts[0], inputs=parts if len(parts)>1 else (), status='待读取')
                kind = job_kind(job)
                kinds.add(kind)
                self.jobs[kind].append(job)
                new.append(job)
                self.render_job(kind, job)
        self._import_total += len(new)
        if new:
            if self.kind not in kinds:
                self.tabs.setCurrentIndex(next(i for i,k in enumerate(('video','image','live')) if k in kinds))
            for kind in kinds:
                self.professional_search[kind].clear()
            self._inspect(new)
        self._import_note = scan.summary()
        self.refresh_controls()
        self.import_status(f'已添加 {len(new)} 项' + (' · '+self._import_note if self._import_note else ''))

    def _inspect(self, jobs):
        worker = Inspector(jobs)
        worker.inspected.connect(self.inspected)
        worker.thumbnail.connect(self.thumbnail_ready)
        self._watch_import(worker)

    def find_job(self, id):
        if id in self._job_index:
            return self._job_index[id]
        for kind, group in self.jobs.items():
            for job in group:
                if job.id == id:
                    self._job_index[id] = kind, job
                    return kind, job
        return None, None

    def stop_import(self):
        for worker in self.inspectors:
            worker.cancel_event.set()
        self.import_status('正在停止导入…')

    def inspector_finished(self, worker):
        if worker in self.inspectors:
            self.inspectors.remove(worker)
        stopped = worker.cancel_event.is_set()
        if stopped and isinstance(worker, Inspector):
            self.remove_ids({j.id for j in worker.jobs if j.status=='待读取'}, during_import=True)
        worker.deleteLater()
        self.refresh_controls()
        if not self.inspectors:
            count = sum(map(len,self.jobs.values()))
            text = f'已停止导入 · 保留 {count} 项' if stopped else f'已加入 {self._import_total} 项'
            if self._import_note:
                text += ' · ' + self._import_note
            self.import_status(text)
            if getattr(self, "controller", None) and not self.closing:
                self.controller.pet.resume_idle()

    def remove_ids(self, ids, during_import=False):
        if during_import:
            # A pet conversion can overlap inspection. Retire only unread entries
            # from the cancelled import, never a running or already probed job.
            ids = {j.id for group in self.jobs.values() for j in group
                   if j.id in ids and j.status == '待读取'}
        elif self.busy or getattr(self,'preparing',False) or self.inspectors:
            return
        if not ids:
            return
        if not during_import:
            captured=[(kind,i,j,self.thumbnails.get(j.id) if len(ids)<=300 else None)
                      for kind,jobs in self.jobs.items() for i,j in enumerate(jobs) if j.id in ids]
            if not captured:
                return
            self.removed=captured
        for kind, jobs in self.jobs.items():
            keep = [j for j in jobs if j.id not in ids]
            if len(jobs) == len(keep):
                continue
            self.jobs[kind] = keep
            table = self.tables[kind]
            with QSignalBlocker(table):
                if not keep:
                    table.setRowCount(0)
                else:
                    for row in range(table.rowCount()-1,-1,-1):
                        if table.item(row,0).data(Qt.UserRole) in ids:
                            table.removeRow(row)
                for row in range(table.rowCount()):
                    self._rows[table.item(row,0).data(Qt.UserRole)] = row
            self.selection_changed(kind)
        for key in ids:
            self.thumbnails.pop(key,None)
            self._rows.pop(key,None)
            self._job_index.pop(key,None)
        page = self.simple_page
        if any(job.id in ids for job in page.batch_jobs):
            page.batch_jobs = [j for j in page.batch_jobs if j.id not in ids]
            page.last_request = None
            if not page.batch_jobs and page.step==2:
                page.set_step(0)
        if page.step != 1:
            page.form.media_jobs = []
        self.refresh_controls()
        if not during_import:
            self.import_status(f'已从列表移除 {len(self.removed)} 项 · 按 Ctrl+Z 撤销')

    def undo_remove(self):
        if (not self.removed or self.inspectors or not self.can_import() or self.ui_mode=='information'
                or self.ui_mode=='simple' and self.simple_page.step==1):
            return
        known={tuple(job.inputs) or (job.path,) for group in self.jobs.values() for job in group}
        count=0
        affected=set()
        for kind,index,job,image in self.removed:
            group=tuple(job.inputs) or (job.path,)
            if group in known:
                continue
            known.add(group)
            affected.add(kind)
            self.jobs[kind].insert(index,job)
            if image is not None:
                self.thumbnails[job.id]=image
            count+=1
        self.removed=[]
        for kind in affected:
            table=self.tables[kind]
            with QSignalBlocker(table):
                table.setRowCount(0)
                for j in self.jobs[kind]:
                    self._rows.pop(j.id,None)
                    self.render_job(kind,j)
            self.filter_professional(kind)
        self.simple_page.reset_filter()
        self.simple_page.set_step(0)
        self.refresh_controls()
        self.import_status(f'已恢复 {count} 项' if count else '这些素材已重新加入，未重复添加')

    def selected_jobs(self, kind):
        table = self.tables[kind]
        rows = {idx.row() for idx in table.selectionModel().selectedRows() if not table.isRowHidden(idx.row())}
        return [j for i,j in enumerate(self.jobs[kind]) if i in rows]

    def remove_selected(self):
        self.remove_ids({job.id for job in self.selected_jobs(self.kind)})

    def clear_jobs(self):
        self.remove_ids({job.id for job in self.jobs[self.kind]})

    def clear_completed(self):
        self.remove_ids({job.id for group in self.jobs.values() for job in group if job.status=='完成'})

    def clear_all_jobs(self):
        self.remove_ids({job.id for group in self.jobs.values() for job in group})

    def filter_professional(self, kind):
        table = self.tables[kind]
        query = self.professional_search[kind].text().strip().casefold()
        with QSignalBlocker(table):
            table.clearSelection()
            for row,job in enumerate(self.jobs[kind]):
                table.setRowHidden(row, bool(query and query not in str(job.path).casefold() and query not in job.status))
        self.selection_changed(kind)
        self.update_actions(kind)

    def update_actions(self, kind):
        if not hasattr(self, 'start'):
            return
        locked = not self.can_import() or bool(self.inspectors)
        table = self.tables[kind]
        jobs = self.jobs[kind]
        selected = bool(table.selectionModel().hasSelection())
        for name, condition in [('remove',selected), ('clear',bool(jobs)),
                                ('retry', any(j.status=='失败' and not table.isRowHidden(i)
                                              for i,j in enumerate(jobs)))]:
            self.findChild(QPushButton,name+'_'+kind).setEnabled(not locked and condition)
        eligible = selected and any(job.status != '完成' for job in self.selected_jobs(kind))
        self.scope_actions[kind].setVisible(not locked and eligible and self.kind==kind)
        self.scope_actions[kind].setEnabled(not locked and eligible)
        if self.kind == kind:
            count = sum(j.status!='完成' and not table.isRowHidden(i) for i,j in enumerate(jobs))
            self.start.setEnabled(not locked and count>0)
            self.start.setText(f'开始处理 · {count}' if count else '开始处理')
