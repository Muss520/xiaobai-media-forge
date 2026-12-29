"""Desktop lifecycle and one sequential queue shared by window and cat."""
import hashlib
import threading
from collections import deque
from pathlib import Path
from PySide6.QtCore import QObject, QThread, Signal, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QSystemTrayIcon, QMenu
from .paths import runtime_home,resource_home
from .models import Job, IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
from .workflow import job_kind
from .queue import BatchWorker


class ImportWorker(QThread):
    ready = Signal(object,object,str)

    def __init__(self, paths, prefix='转换结果', excluded=()):
        
        super().__init__()
        self.prefix, self.excluded = prefix, excluded
        self.paths = paths
        self.cancel_event = threading.Event()

    def run(self):
        from .probe import probe
        from .live import inspect_live
        from .intake import collect
        from .previews import thumbnail
        previews = {}
        try:
            scan = collect(self.paths,self.cancel_event,self.prefix,self.excluded)
            pairs, remaining = scan.pairs, scan.paths
            jobs = [Job(photo,inputs=(photo,video)) for photo,video in pairs] + [Job(p) for p in remaining]
            for job in jobs:
                if self.cancel_event.is_set():
                    return
                try:
                    job.info = inspect_live(job.path,job.inputs,self.cancel_event) if job_kind(job)=='live' else probe(job.path,self.cancel_event)
                    job.status = '待处理'
                    try:
                        previews[job.id] = thumbnail(job,self.cancel_event)
                    except Exception:
                        pass
                except Exception as error:
                    job.status, job.error = '失败', str(error)
            if not self.cancel_event.is_set():
                self.ready.emit(jobs,previews,scan.summary())
        except Exception as error:
            if not self.cancel_event.is_set():
                self.ready.emit([],{},str(error))


class AppController(QObject):
    def __init__(self, app, settings_path=None, quit_application=True, safe_mode=False):
        super().__init__()
        from .window import MainWindow
        from .pet import DesktopCat
        self.app = app
        self.quit_application = quit_application
        app.setQuitOnLastWindowClosed(False)
        self.window = MainWindow(settings_path, safe_mode=safe_mode)
        self.window.controller = self
        from .preferences import normalize_desktop
        self.preferences = normalize_desktop(self.window.desktop_preferences)
        from .sounds import SoundBank
        self.sounds=SoundBank(self.preferences,self,disabled=safe_mode)
        self.check_dialog = None
        self.settings_dialog=None
        self.exiting = False
        self.pending = deque()
        self.history = deque(maxlen=20)
        self.task_center = None
        self.window.tasks_button.show()
        self.incoming = deque()
        self.loaders = []
        self.active_worker = None
        self.dialog = None
        self.feedback = None
        self.checks = []
        self.cancelling = False
        self.return_dialogs = []
        self.play_dialog=None
        self.pet = DesktopCat(self)
        self.pet.filesDropped.connect(self.import_files)
        self.pet.activated.connect(self.show_window)
        self.pet.positionChanged.connect(self.save_position)
        self.pet.reduced = self.window.reduce_motion.isChecked()
        self.window.reduce_motion.toggled.connect(self.set_motion)
        position = self.preferences.get('position')
        if isinstance(position,list) and len(position)==2 and all(isinstance(i,int) for i in position):
            self.pet.move(*position)
        else:
            rect = self.pet.screen().availableGeometry()
            self.pet.move(rect.right()-130,rect.bottom()-140)
        self.pet.clamp_position()
        if self.preferences.get('visible',True):
            self.pet.show()
        self.tray = QSystemTrayIcon(self.window.windowIcon() if not self.window.windowIcon().isNull() else QIcon(str(resource_home()/'assets/mediaforge.ico')),self)
        from .product import NAME
        self.tray.setToolTip(NAME+' · 关窗后台驻留，右键彻底退出')
        self.tray.setContextMenu(self.menu())
        self.tray.activated.connect(lambda reason: self.show_window() if reason == QSystemTrayIcon.DoubleClick else None)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        def watch_screen(screen):
            screen.availableGeometryChanged.connect(lambda rect: self.pet.clamp_position())
            screen.availableGeometryChanged.connect(self.window.fit_screen)
            self.pet.clamp_position()
        for screen in self.app.screens():
            watch_screen(screen)
        self.app.screenAdded.connect(watch_screen)
        self.app.screenRemoved.connect(lambda screen: self.pet.clamp_position())

    def menu(self):
        menu = QMenu(self.window)
        menu.setStyleSheet(self.window.styleSheet())
        from .product import NAME
        menu.addAction('打开'+NAME,self.show_window)
        menu.addAction('查看任务',self.show_tasks)
        menu.addAction('设置',self.show_settings)
        menu.addAction('兼容性自检', self.open_checkup)
        gestures=menu.addMenu('和小白互动')
        for label,action in [('摸摸头','pet'),('蹭蹭手','rub'),('喂零食','snack'),('叫一声','meow'),('开心小跳','joy'),('摇尾巴','tail'),('伸个懒腰','stretch'),('休息一会','sleep')]:
            item=gestures.addAction(label,lambda checked=False,a=action:self.pet.interact(a));item.setEnabled(self.can_play() and self.play_dialog is None)
        play=menu.addMenu('小白游乐场')
        for label,mode in [('逗猫棒','wand'),('抛接小球 · 30秒','ball'),('记忆翻牌','pairs')]:
            item=play.addAction(label,lambda checked=False,m=mode:self.select_game(m));item.setEnabled(self.can_play() and self.pet.isVisible() and self.preferences.get('games_enabled',True))
        from .cat_style import STYLES,style_icon
        from PySide6.QtGui import QActionGroup
        wardrobe=menu.addMenu('小白装扮')
        styles=QActionGroup(wardrobe)
        for key,title in STYLES.items():
            item=wardrobe.addAction(title)
            item.setIcon(style_icon(self.pet,key))
            item.setCheckable(True)
            item.setData(key)
            styles.addAction(item)
            item.triggered.connect(lambda checked=False,k=key:self.dress_cat(k))
        menu.addSeparator()
        toggle=menu.addAction('隐藏小白' if self.pet.isVisible() else '显示小白',self.toggle_pet)
        pause=menu.addAction('暂停队列',self.window.toggle_pause)
        cancel=menu.addAction('取消所有处理',self.cancel_all)
        def update():
            toggle.setText('隐藏小白' if self.pet.isVisible() else '显示小白')
            for item in styles.actions():
                item.setChecked(item.data()==self.preferences.get('cat_style','classic'))
            pause.setText('继续处理' if getattr(self.active_worker,'paused',False) else '暂停队列')
            pause.setEnabled(bool(self.active_worker and len(self.active_worker.jobs)>1))
            cancel.setEnabled(bool(self.active_worker or self.pending or self.checks))
            for item in gestures.actions():item.setEnabled(self.can_play() and self.pet.isVisible() and self.play_dialog is None)
            for item in play.actions():item.setEnabled(self.can_play() and self.pet.isVisible() and self.preferences.get('games_enabled',True))
        menu.aboutToShow.connect(update)
        update()
        menu.addSeparator()
        menu.addAction('彻底退出',self.request_exit)
        from .icons import apply_icon
        labels = ['screen','queue','gear','checkup','paw','games','heart','eye','pause','stop','exit']
        for item,symbol in zip((a for a in menu.actions() if not a.isSeparator()),labels):
            apply_icon(item,symbol)
        for item,symbol in zip(play.actions(),('wand','ball','pairs')):
            apply_icon(item,symbol)
        for item,symbol in zip(gestures.actions(),('paw','heart','fish','audio','wand','paw','refresh','pause')):
            apply_icon(item,symbol)
        return menu

    def dress_cat(self,key,*,persist=True):
        from .cat_style import STYLES
        self.preferences['cat_style']=key if key in STYLES else 'classic'
        self.pet.set_scale(self.pet.scale)
        if self.settings_dialog:
            self.settings_dialog.wardrobe.select(self.preferences['cat_style'])
        if persist:
            self.window.save_settings()

    def can_play(self):
        return getattr(getattr(self,'pet',None),'state','idle')=='idle' and not (self.exiting or self.active_worker or self.window.busy or getattr(self.window,'preparing',False)
                    or self.dialog or self.loaders or self.window.inspectors or self.checks or self.pending or self.incoming
                    or getattr(getattr(self.window,'information_page',None),'loaders',[]))

    def select_game(self,mode):
        from .play_session import MODES
        self.open_play(mode)
        if self.play_dialog and self.can_play():
            self.play_dialog.modes.setCurrentIndex(MODES.index(mode))

    def open_play(self,mode='wand'):
        if not self.can_play() or not self.pet.isVisible() or not self.preferences.get('games_enabled',True):return
        if self.play_dialog:
            self.play_dialog.raise_();self.play_dialog.activateWindow();return
        from .play import PlayDialog
        self.pet.timer.stop();self.pet.state_reset.stop();self.pet.reaction.hide()
        dialog=PlayDialog(self,mode);self.play_dialog=dialog
        dialog.finished.connect(lambda result,d=dialog:self.stop_play(d))
        self.window.motion.watch_buttons(dialog);dialog.show();dialog.reposition()

    def stop_play(self,expected=None):
        dialog=self.play_dialog
        if expected is not None and expected is not dialog:return
        self.play_dialog=None
        if dialog:
            from shiboken6 import isValid
            if isValid(dialog):
                dialog.deactivate()
                if dialog.isVisible():dialog.close()
            self.sounds.stop_group('game')
            if hasattr(self,'pet'):self.pet.unblink()

    def open_checkup(self):
        if self.exiting:
            return
        if self.check_dialog is None:
            from .system_check import CheckDialog
            self.check_dialog = CheckDialog(self)
        dialog = self.check_dialog
        if not dialog.isVisible():
            dialog.start()
        dialog.showNormal()
        dialog.raise_()
        dialog.activateWindow()

    def show_settings(self):
        if self.exiting:return
        from shiboken6 import isValid
        if self.settings_dialog is not None and isValid(self.settings_dialog):
            self.settings_dialog.sync(); self.settings_dialog.showNormal()
            self.settings_dialog.raise_(); self.settings_dialog.activateWindow(); return
        from .settings import SettingsDialog
        card=SettingsDialog(self); self.settings_dialog=card
        def closed(*args):
            if self.settings_dialog is card:self.settings_dialog=None
        card.finished.connect(closed); card.destroyed.connect(closed)
        self.window.motion.watch_buttons(card)
        card.show(); card.raise_(); card.activateWindow()

    def apply_appearance(self):
        self.window.apply_appearance()
        from shiboken6 import isValid
        cards=[self.settings_dialog,self.dialog,self.feedback,*self.return_dialogs,*self.checks]
        cards.extend([self.play_dialog,getattr(self,'check_dialog',None),getattr(self, 'task_center', None)])
        for card in cards:
            if card is not None and isValid(card):card.setStyleSheet(self.window.styleSheet())
        # Keep compact progress independent of the chosen application font size.
        self.pet.progress_card.setStyleSheet(self.window.styleSheet()+'QWidget#petProgress { background:#ffffff; border:1px solid #b2b2b2; border-radius:7px; } QLabel { font-size:12px; }')
        if self.play_dialog:self.play_dialog.fit_screen()

    def reposition_cards(self):
        from shiboken6 import isValid
        rect=self.pet.screen().availableGeometry()
        if self.play_dialog:self.play_dialog.reposition()
        for card in [self.dialog,self.feedback,*self.checks,*self.return_dialogs]:
            if card is not None and isValid(card) and card.isVisible():
                card.move(max(rect.left(),min(self.pet.x()-card.width()-10,rect.right()-card.width()+1)),
                          max(rect.top(),min(self.pet.y()+self.pet.height()-card.height(),rect.bottom()-card.height()+1)))
        self.pet.update_progress()

    def show_tasks(self):
        if self.exiting:
            return
        from .task_center import TaskCenter
        if not self.task_center:
            card = TaskCenter(self)
            self.task_center = card
            card.finished.connect(lambda: setattr(self, 'task_center', None) if self.task_center is card else None)
        card = self.task_center
        card.showNormal() if card.isMinimized() else card.show()
        card.raise_()
        card.activateWindow()

    def cancel_waiting(self, plan):
        index = next((i for i, item in enumerate(self.pending) if item is plan), None)
        if index is None:
            return
        del self.pending[index]
        for item in plan.items:
            job = item.job
            job.status, job.error, job.progress = '已取消', '排队任务已取消', 0
            if plan.origin != 'information':
                self.window.render_job(job_kind(job), job)
        self.pet.update_progress()
        self.window.refresh_controls()

    def open_external(self, paths):
        """Explorer drops only import files. Processing still needs confirmation."""
        if not paths or self.exiting:
            return
        self.show_window()
        if self.window.can_import() and self.window.simple_page.step != 1:
            self.window.import_paths(paths)
        else:
            self.import_files(paths)

    def show_window(self):
        if not self.exiting:
            if self.window.isMinimized():
                from PySide6.QtCore import Qt
                self.window.setWindowState(self.window.windowState() & ~Qt.WindowMinimized)
            self.window.show()
            self.window.raise_()
            self.window.activateWindow()

    def toggle_pet(self):
        shown = not self.pet.isVisible()
        self.pet.setVisible(shown)
        self.preferences['visible'] = shown
        self.pet.update_progress()
        self.window.save_settings()
        if self.settings_dialog:self.settings_dialog.sync()

    def save_position(self):
        self.preferences['position'] = [self.pet.x(),self.pet.y()]
        self.window.save_settings()

    def set_motion(self,reduced):
        self.pet.reduced = reduced
        self.pet.unblink()
        if self.play_dialog:self.play_dialog.timer.setInterval(100 if reduced else 33)

    def import_files(self,paths):
        if self.exiting:
            return
        self.stop_play()
        self.pet.set_state('receiving')
        worker = ImportWorker(paths,self.preferences['folder_prefix'],tuple(self.window._known_outputs))
        self.loaders.append(worker)
        worker.ready.connect(self.imported)
        worker.finished.connect(lambda w=worker: self.loader_finished(w))
        worker.start()

    def loader_finished(self,worker):
        self.loaders.remove(worker)
        worker.deleteLater()
        self.pet.resume_idle()

    def imported(self,jobs,previews,warning):
        if self.exiting:
            return
        for id,image in previews.items():
            self.window.thumbnails[id] = self.window.thumbnail_icon(image)
        if jobs:
            self.sounds.play('receive')
            self.incoming.append(jobs)
            self.open_next_dialog()
        if warning or not jobs:
            self.tray.showMessage('小白提示',warning or '没有可转换的媒体文件')
        if not jobs:
            self.pet.set_state('working' if self.active_worker else 'idle')

    def open_next_dialog(self):
        if self.dialog is not None or not self.incoming or self.exiting:
            return
        from .simple import QuickDialog
        if self.feedback:
            self.feedback.close()
            self.feedback = None
        self.dialog = QuickDialog(self.incoming.popleft(),self.preferences.get('quick',{}))
        self.dialog.set_prefix(self.preferences.get('folder_prefix','转换结果'))
        self.dialog.form.follow_expansion(self.dialog.scroll, self.window.motion)
        self.dialog.setStyleSheet(self.window.styleSheet())
        self.dialog.confirmed.connect(self.confirm_quick)
        dialog=self.dialog
        dialog.finished.connect(lambda result,d=dialog:self.dialog_closed(d))
        dialog.destroyed.connect(lambda *args,d=dialog:self.dialog_closed(d))
        self.dialog.show()
        self.pet.set_state('receiving')
        self.window.motion.watch_buttons(self.dialog)
        self.window.motion.fade(self.dialog)
        rect = self.pet.screen().availableGeometry()
        self.dialog.move(max(rect.left(),min(self.pet.x()-self.dialog.width()-10,rect.right()-self.dialog.width())),max(rect.top(),min(self.pet.y()-self.dialog.height()+70,rect.bottom()-self.dialog.height())))

    def dialog_closed(self,dialog):
        if self.dialog is not dialog:
            return
        self.dialog = None
        QTimer.singleShot(0,self.open_next_dialog)
        self.pet.set_state('working' if self.active_worker else 'idle')

    def confirm_quick(self,request):
        form = self.dialog.form
        quick = self.preferences.setdefault('quick', {})
        for kind in form.kinds:
            panel = form.store.panels[kind]
            last_video=quick.get(kind,{}).get('video_format','original_mov')
            quick[kind] = {'format': panel.format.currentData(), 'preset': panel.presets.currentData()}
            if kind == 'live':
                quick[kind].update(mode=panel.mode.currentData(), video_format=panel.video_output.currentData() if panel.mode.currentData()=='both' else last_video)
        if self.settings_dialog:self.settings_dialog.sync_quick()
        self.window.save_settings()
        self.submit_request(request)

    def submit_request(self,request):
        if self.exiting or not request.items:
            return
        self.stop_play()
        from .preflight import RequestCheck
        check=RequestCheck(request,self)
        self.checks.append(check)
        self.window.preparing=True
        self.window.refresh_controls()
        def finished():
            if check in self.checks:
                self.checks.remove(check)
            self.window.preparing=bool(self.checks)
            if self.checks and not self.exiting and not self.cancelling:
                first = self.checks[0]
                if not first.closing and not first.worker.isRunning() and not first.details_ready:
                    first.begin()
            from shiboken6 import isValid
            if isValid(self.window) and isValid(self.window.simple_page):
                self.window.refresh_controls()
                if not self.exiting:
                    self.pet.resume_idle()
        check.destroyed.connect(finished)
        if len(self.checks) == 1:
            check.begin()

    def enqueue(self,request):
        if self.exiting or not request.items:
            return
        self.stop_play()
        reserved = {item.job.id for plan in self.pending for item in plan.items}
        if self.active_worker:
            reserved.update(j.id for j in self.active_worker.jobs)
        if any(item.job.id in reserved for item in request.items):
            self.window.status.setText('该任务已在队列中，请等本次处理结束再重试。')
            return
        known = {j.id for group in self.window.jobs.values() for j in group}
        for item in request.items:
            job = item.job
            job.progress, job.output, job.output_size = 0, None, 0
            job.outputs, job.error, job.error_category = (), '', ''
            if request.origin=='information':
                job.status,job.parameters='排队中',item.parameters
                continue
            kind = job_kind(job)
            if job.id not in known:
                known.add(job.id)
                self.window.jobs[kind].append(job)
            job.status,job.parameters = '排队中',item.parameters
            self.window.render_job(kind,job)
        self.pending.append(request)
        self.run_next()
        self.pet.update_progress()

    def run_next(self):
        if self.active_worker or not self.pending or self.exiting:
            return
        self.active_worker = BatchWorker.from_request(self.pending.popleft())
        self.window.worker = self.active_worker
        self.window.busy = True
        self.window.remember_batch(self.active_worker)
        self.sounds.play('start')
        self.pet.set_state('working')
        self.active_worker.updated.connect(self.window.job_updated)
        self.pet.update_progress()
        self.active_worker.summary.connect(self.summary)
        self.active_worker.finished.connect(self.finished)
        self.window.refresh_controls()
        self.active_worker.start()

    def summary(self,completed,failed,cancelled):
        self.window.batch_summary(completed,failed,cancelled)
        if self.exiting:
            return
        from .task_center import remember_result
        self.history.appendleft(remember_result(self.active_worker.request))
        state = 'failed' if failed else 'idle' if cancelled else 'complete'
        self.pet.set_state(state)
        if state != 'idle':
            self.sounds.play(state)
        from .product import NAME
        if self.preferences.get('notifications',True):self.tray.showMessage(NAME,f'完成 {completed}，失败 {failed}，取消 {cancelled} · 双击小猫查看结果')
        if self.preferences.get('open_results',False) and not self.exiting:
            from .results import open_results
            open_results(self.window,self.active_worker.jobs,automatic=True)
        if not self.exiting and (self.active_worker.request.origin == 'pet' or failed):
            self.show_result(self.active_worker.request,completed,failed,cancelled)

    def show_result(self,request,completed,failed,cancelled):
        from PySide6.QtCore import Qt, QUrl
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QPushButton
        from .workflow import make_request
        if self.feedback:
            self.feedback.close()
        card=QDialog(self.window,Qt.Tool|Qt.WindowStaysOnTopHint)
        card.setAttribute(Qt.WA_ShowWithoutActivating)
        card.setAttribute(Qt.WA_DeleteOnClose)
        card.destroyed.connect(lambda: setattr(self,'feedback',None) if self.feedback is card else None)
        card.setWindowTitle('小白处理结果')
        card.setStyleSheet(self.window.styleSheet())
        layout=QVBoxLayout(card)
        layout.addWidget(QLabel(f'完成 {completed} · 失败 {failed} · 取消 {cancelled}'))
        folders=list(dict.fromkeys(item.job.output if item.job.output.is_dir() else item.job.output.parent for item in request.items if item.job.status=='完成' and item.job.output))
        if folders:
            button=QPushButton('打开结果')
            button.setObjectName('primary')
            from .results import open_results
            button.clicked.connect(lambda: open_results(self.window, [item.job for item in request.items]))
            layout.addWidget(button)
        failed_jobs=[item.job for item in request.items if item.job.status=='失败']
        if failed_jobs:
            from PySide6.QtWidgets import QPlainTextEdit
            details = QPlainTextEdit()
            details.setReadOnly(True)
            details.setPlainText('\n\n'.join(f'{job.path.name}：{job.error}' for job in failed_jobs))
            details.setMinimumHeight(118)
            details.setMaximumHeight(210)
            details.hide()
            detail_button=QPushButton('查看失败原因')
            def expand_errors():
                details.setVisible(not details.isVisible())
                detail_button.setText('收起失败原因' if details.isVisible() else '查看失败原因')
                card.adjustSize()
                self.reposition_cards()
            detail_button.clicked.connect(expand_errors)
            layout.addWidget(detail_button)
            layout.addWidget(details)
            retry=QPushButton('按本次需求重试')
            def retry_failed():
                from .workflow import retry_request
                self.submit_request(retry_request(request,prefix=self.preferences.get('folder_prefix','转换结果')))
                card.close()
            retry.clicked.connect(retry_failed)
            layout.addWidget(retry)
            from .models import VideoOptions, ImageOptions, LiveOptions
            over_limit = {item.job.id for item in request.items
                          if item.job.status == '失败' and item.job.error_category == 'target_size'
                          and isinstance(item.parameters, (ImageOptions, VideoOptions, LiveOptions))
                          and item.parameters.target_bytes}
            if over_limit:
                from dataclasses import replace
                retry_size=QPushButton('取消体积上限并重试')
                def without_size():
                    from .workflow import retry_request
                    def transform(value):
                        if isinstance(value,LiveOptions):
                            return replace(value,target_bytes=0,image=replace(value.image,target_bytes=0),video=replace(value.video,target_bytes=0,mode='quality'))
                        return replace(value,target_bytes=0,**({'mode':'quality'} if isinstance(value,VideoOptions) else {}))
                    self.submit_request(retry_request(request, transform, prefix=self.preferences.get('folder_prefix','转换结果'), include=over_limit))
                    card.close()
                retry_size.clicked.connect(without_size)
                layout.addWidget(retry_size)
            def uses_hardware(value):
                if isinstance(value, VideoOptions):
                    return value.encoder != 'cpu' and not value.remux
                if isinstance(value, LiveOptions):
                    return (value.mode == 'video' or value.mode == 'both' and not value.video_copy) and uses_hardware(value.video)
                return False
            accelerated = {item.job.id for item in request.items if item.job.status == '失败' and uses_hardware(item.parameters)}
            if accelerated:
                cpu=QPushButton('改用 CPU 重试')
                def cpu_retry():
                    from dataclasses import replace
                    from .workflow import retry_request
                    def transform(value):
                        return replace(value,encoder='cpu') if isinstance(value,VideoOptions) else replace(value,video=replace(value.video,encoder='cpu')) if isinstance(value,LiveOptions) else value
                    self.submit_request(retry_request(request, transform, prefix=self.preferences.get('folder_prefix','转换结果'), include=accelerated))
                    card.close()
                cpu.clicked.connect(cpu_retry)
                layout.addWidget(cpu)
        close=QPushButton('收起')
        close.clicked.connect(card.close)
        layout.addWidget(close)
        card.resize(300,140)
        rect=self.pet.screen().availableGeometry()
        card.move(max(rect.left(),min(self.pet.x()-310,rect.right()-300)),max(rect.top(),min(self.pet.y()-160,rect.bottom()-140)))
        self.feedback=card
        card.show()
        self.window.motion.fade(card)

    def finished(self):
        old = self.active_worker
        self.active_worker = None
        self.window.batch_finished()
        self.window.worker = None
        if old:
            old.deleteLater()
        self.run_next()
        self.pet.update_progress()

    def cancel_all(self):
        self.cancelling = True
        for check in list(self.checks):
            check.worker.cancel_event.set()
            check.close()
        for request in self.pending:
            for item in request.items:
                item.job.status,item.job.error = '已取消','排队任务已取消'
                if request.origin!='information':self.window.render_job(job_kind(item.job),item.job)
        self.pending.clear()
        self.cancelling = False
        if self.active_worker:
            self.active_worker.cancel(True)
        elif not self.exiting:
            self.pet.resume_idle()

    def request_exit(self):
        if not self.exiting:
            self.exiting = True
            self.stop_play();self.sounds.stop_all()
            self.window.closing = True
            self.window.refresh_controls()
            self.cancel_all()
            self.incoming.clear()
            if self.dialog:
                self.dialog.close()
            if self.feedback:
                self.feedback.close()
            for worker in self.loaders + self.window.inspectors:
                worker.cancel_event.set()
            self.window.information_page.stop()
            for check in self.checks:
                check.worker.cancel_event.set()
                check.close()
            for dialog in self.return_dialogs:
                dialog.close()
            if self.task_center:
                self.task_center.close()
            if self.check_dialog:
                self.check_dialog.reject()
            if self.settings_dialog:
                self.settings_dialog.close()
            if self.window.detector:
                self.window.detector.cancel_event.set()
            for timer in self.pet.findChildren(QTimer):timer.stop()
            self.pet.hide()
            self.tray.hide()
        self.window.information_page.stop()
        threads = [*self.window.close_preview(),self.active_worker,self.window.detector,*self.loaders,*self.window.inspectors,*self.window.information_page.loaders,*(check.worker for check in self.checks)]
        if self.check_dialog:
            threads.append(self.check_dialog.worker)
        if any(w and w.isRunning() for w in threads):
            QTimer.singleShot(100,self.request_exit)
            return
        self.window.close()
        self.pet.close()
        if self.quit_application:
            self.app.quit()


class SingleInstance(QObject):
    activated = Signal()
    files_requested = Signal(object)
    REQUEST_LIMIT = 256 * 1024

    def __init__(self,root,parent=None,paths=()):
        super().__init__(parent)
        from PySide6.QtNetwork import QLocalServer, QLocalSocket
        from PySide6.QtCore import QLockFile
        self.name = 'MediaForge_' + hashlib.sha256(str(Path(root).resolve()).lower().encode()).hexdigest()[:24]
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.allow_forwarding = True
        lock_folder = runtime_home(root) / 'data'
        lock_folder.mkdir(parents=True, exist_ok=True)
        self.lock = QLockFile(str(lock_folder / 'instance.lock'))
        self.primary = self.lock.tryLock(0)
        socket = QLocalSocket(self)
        if not self.primary:
            socket.connectToServer(self.name)
            if not socket.waitForConnected(3000):
                raise RuntimeError('软件正在启动或退出，请稍后再次打开')
            import json
            payload = json.dumps([str(path) for path in paths],ensure_ascii=False).encode('utf-8') + b'\n'
            if len(payload) > self.REQUEST_LIMIT:
                raise ValueError('选中路径过多，请打开软件后直接添加整个文件夹。')
            if socket.write(payload) < 0:
                raise RuntimeError('发送素材失败，请在已打开的窗口拖入素材。')
            # Windows named-pipe notifications are delivered by the Qt event loop.
            # A false return from waitForBytesWritten alone does not mean a failed write.
            from PySide6.QtCore import QCoreApplication, QEventLoop, QElapsedTimer
            elapsed = QElapsedTimer()
            elapsed.start()
            while socket.bytesToWrite() and elapsed.elapsed() < 2000:
                socket.waitForBytesWritten(40)
                QCoreApplication.processEvents(QEventLoop.ExcludeUserInputEvents, 30)
            socket.disconnectFromServer()
        else:
            QLocalServer.removeServer(self.name)
            if not self.server.listen(self.name):
                # Some restricted desktops cannot set a custom pipe ACL. Only allow
                # foreground activation there, never importing paths from other users.
                self.allow_forwarding = False
                self.server.close()
                self.server = QLocalServer(self)
                if not self.server.listen(self.name):
                    import logging
                    logging.warning('本机不能使用窗口间消息，仅通过目录锁保持单实例')
                    return
            self.server.newConnection.connect(self.connection)

    def close(self):
        self.server.close()
        if self.primary:
            self.lock.unlock()

    def connection(self):
        import json
        socket = self.server.nextPendingConnection()
        socket.setReadBufferSize(self.REQUEST_LIMIT + 1)
        expiry = QTimer(socket, singleShot=True, interval=4000)
        received = False

        def receive():
            nonlocal received
            if received:
                return
            if socket.bytesAvailable() > self.REQUEST_LIMIT:
                socket.abort()
                return
            if not socket.canReadLine():
                return
            received = True
            expiry.stop()
            paths = []
            try:
                values = json.loads(bytes(socket.readLine()).decode('utf-8'))
                if isinstance(values, list):
                    for raw in values:
                        if (isinstance(raw, str) and raw and not raw.startswith(('\\\\', '//'))
                                and '\x00' not in raw and Path(raw).is_absolute()):
                            paths.append(Path(raw))
            except (ValueError, UnicodeError, RecursionError):
                pass
            if paths and self.allow_forwarding:
                self.files_requested.emit(paths)
            else:
                self.activated.emit()
            socket.disconnectFromServer()

        socket.disconnected.connect(socket.deleteLater)
        socket.readyRead.connect(receive)
        expiry.timeout.connect(socket.abort)
        expiry.start()
        receive()
