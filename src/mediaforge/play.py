"""Single, interruptible game panel. Media work always takes priority."""
import math
import time

from PySide6.QtCore import Qt, QTimer, QSize
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QTabBar, QLayout
from .icons import icon
from .play_session import MODES, PlaySession
from .toys import PlayCanvas

TITLES={'wand':'逗猫棒','ball':'抛接小球','pairs':'记忆翻牌'}
GUIDES={'wand':'把小鱼移到圈内，点击或按空格扑抓。',
        'ball':'点击抛球，球入圈后再点一次接住。',
        'pairs':'翻开两张相同的牌，找齐四对。'}
TIPS={'wand':'方向键移动小鱼，空格或回车扑抓。按 P 暂停。',
      'ball':'按空格或回车抛接，按 P 暂停。每轮 30 秒。',
      'pairs':'方向键选牌，空格翻牌，也可按 1 到 8。按 P 暂停。'}


class PlayDialog(QDialog):
    def __init__(self,controller,mode):
        super().__init__(controller.window,Qt.Tool|Qt.WindowStaysOnTopHint|Qt.WindowCloseButtonHint)
        self.controller=controller
        self.sessions={k:PlaySession(k) for k in MODES}
        self.session=self.sessions[mode]
        self.last_tick=time.monotonic()
        self.last_look=0.
        self.feedback=''
        self.feedback_until=0.
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setStyleSheet(controller.window.styleSheet())
        self.root=QVBoxLayout(self)
        self.root.setContentsMargins(15,10,15,12)
        self.root.setSpacing(7)
        self.root.setSizeConstraint(QLayout.SetMinimumSize)
        self.modes=QTabBar()
        self.modes.setObjectName('playTabs')
        self.modes.setAccessibleName('选择游戏')
        self.modes.setExpanding(True)
        self.modes.setIconSize(QSize(17,17))
        for k in MODES:
            ix=self.modes.addTab(icon(k),TITLES[k])
            self.modes.setTabToolTip(ix,TIPS[k])
        self.modes.setCurrentIndex(MODES.index(mode))
        self.root.addWidget(self.modes)
        self.help=QLabel()
        self.help.setWordWrap(True)
        self.help.setObjectName('muted')
        self.root.addWidget(self.help)
        self.canvas=PlayCanvas(self)
        self.canvas.clicked.connect(self.play_click)
        self.canvas.moved.connect(self.look)
        self.root.addWidget(self.canvas,1)
        self.status=QLabel()
        self.status.setWordWrap(True)
        self.status.setAlignment(Qt.AlignCenter)
        self.root.addWidget(self.status)
        row=QHBoxLayout()
        self.start_button=QPushButton('开始')
        self.start_button.setObjectName('primary')
        self.start_button.clicked.connect(self.start)
        self.pause_button=QPushButton('暂停')
        self.pause_button.clicked.connect(self.pause)
        self.pause_button.setToolTip('暂停或继续本轮（P）')
        self.end_button=QPushButton('结束')
        self.end_button.setToolTip('结束全部游戏并关闭游乐场（Esc）')
        self.end_button.clicked.connect(self.close)
        for button in (self.start_button,self.pause_button,self.end_button):
            button.setAutoDefault(False)
            row.addWidget(button)
        self.root.addLayout(row)
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.modes.currentChanged.connect(self.switch)
        self.setMinimumWidth(350)
        self.configure_mode()
        self.ensurePolished()
        self.fit_screen()

    def configure_mode(self):
        mode=self.session.mode
        self.setWindowTitle('小白游乐场 · '+TITLES[mode])
        self.help.setText(GUIDES[mode])
        self.help.setToolTip(TIPS[mode])
        self.canvas.setAccessibleDescription(TIPS[mode])
        self.canvas.hover=-1
        self.feedback=''
        self.feedback_until=0.
        self.refresh()

    def switch(self,index):
        if index<0 or not self.check_available():
            return
        if self.session.active and not self.session.paused:
            self.pause()
        self.controller.sounds.stop_group('game')
        self.session=self.sessions[MODES[index]]
        self.configure_mode()
        self.canvas.setFocus(Qt.OtherFocusReason)
        self.reposition()

    def fit_text(self):
        width=max(220,self.width()-self.root.contentsMargins().left()-self.root.contentsMargins().right())
        self.help.setMinimumHeight(max(self.help.fontMetrics().height(),self.help.heightForWidth(width)))
        self.status.setMinimumHeight(max(self.status.fontMetrics().height()*2+4,self.status.heightForWidth(width)))

    def fit_screen(self):
        area=self.controller.pet.screen().availableGeometry()
        desired=max(430,self.fontMetrics().horizontalAdvance('宽')*19+44)
        self.resize(min(area.width()-32,desired),min(area.height()-55,max(418,self.fontMetrics().height()*6+295)))
        self.fit_text()
        self.reposition()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'status'):
            self.fit_text()

    def reposition(self):
        pet=self.controller.pet
        area=pet.screen().availableGeometry()
        frame=self.frameGeometry()
        x=pet.x()-frame.width()-12
        if x<area.left():
            x=pet.x()+pet.width()+12
        y=pet.y()+pet.height()-frame.height()
        self.move(max(area.left(),min(x,area.right()-frame.width()+1)),
                  max(area.top(),min(y,area.bottom()-frame.height()+1)))

    def keyPressEvent(self,event):
        if event.key()==Qt.Key_P:
            if not event.isAutoRepeat():
                self.pause()
            event.accept()
        elif self.session.mode=='pairs' and Qt.Key_1<=event.key()<=Qt.Key_8:
            if not event.isAutoRepeat() and self.session.active and not self.session.paused:
                self.session.cursor=int(event.key())-int(Qt.Key_1)
                self.canvas.keyboard=True
                self.play_click()
            event.accept()
        else:
            super().keyPressEvent(event)

    def start(self):
        if not self.check_available():
            return
        self.controller.sounds.stop_group('game')
        self.session.start()
        self.feedback=''
        self.feedback_until=0.
        self.last_tick=time.monotonic()
        self.timer.start(100 if self.controller.pet.reduced else 33)
        self.canvas.setFocus(Qt.OtherFocusReason)
        self.canvas.update_target(self.canvas.pointer)
        self.refresh()
        self.controller.pet.game_action('joy')

    def pause(self):
        if not self.check_available() or not self.session.active:
            return
        if not self.session.paused:
            self.advance_clock()
            if self.session.finished:
                self.refresh()
                return
        self.session.pause()
        if self.session.paused:
            self.timer.stop()
            self.controller.sounds.stop_group('game')
        else:
            self.last_tick=time.monotonic()
            self.timer.start(100 if self.controller.pet.reduced else 33)
            self.canvas.setFocus(Qt.OtherFocusReason)
        self.refresh()

    def look(self):
        if not self.check_available():
            return
        if self.session.active and not self.session.paused and time.monotonic()-self.last_look>.8:
            self.last_look=time.monotonic()
            self.controller.pet.game_action('look')
            self.controller.sounds.play('wand')

    def play_click(self):
        if not self.check_available():
            return
        if not self.session.active:
            self.start()
            return
        if self.session.paused:
            return
        self.advance_clock()
        if not self.session.finished:
            self.react(self.session.click())
        self.refresh()

    def check_available(self):
        if self.controller.can_play() and self.controller.pet.isVisible() and self.controller.preferences.get('games_enabled',True):
            return True
        self.controller.stop_play(self)
        return False

    def react(self,event):
        if not event:
            return
        mode=self.session.mode
        if event=='game_finish':
            self.timer.stop()
        self.controller.sounds.play('wand' if event=='flip' else event)
        self.controller.pet.game_action({'catch':'pounce' if mode=='wand' else 'catch',
            'throw':'look','miss':'shy','game_finish':'joy','bounce':'ears','flip':'look'}[event])
        self.feedback={'catch':{'wand':'抓到了','ball':'接住了','pairs':'配对成功'}[mode],
                       'throw':'等球入圈','miss':'记住这两张' if mode=='pairs' else '差一点',
                       'game_finish':'本轮结束','bounce':'注意接球','flip':'再翻一张'}[event]
        self.feedback_until=self.session.elapsed+.82

    def advance_clock(self):
        now=time.monotonic()
        delta=now-self.last_tick
        self.last_tick=now
        self.react(self.session.advance(delta))

    def tick(self):
        if self.check_available():
            self.advance_clock()
            self.refresh()

    def summary(self):
        s=self.session
        if not s.active and not s.finished:
            return {'wand':'移动鼠标或使用方向键','ball':'每轮 30 秒，支持空格抛接','pairs':'点选卡片或按数字 1 – 8'}[s.mode]+'\n点击开始，陪小白玩一会'
        if s.mode=='pairs':
            record=f'配对 {s.score} / 4   ·   尝试 {s.moves} 次'
            tip='翻开另一张' if s.revealed else '选择一张牌'
        elif s.mode=='ball':
            record=f'剩余 {math.ceil(s.remaining)} 秒   ·   接住 {s.score} 次'
            tip='点击抛球' if s.ball_elapsed is None else '等待入圈'
        else:
            record=f'抓到 {s.score} 次   ·   连续 {s.streak} 次'
            tip='点击扑抓' if s.target else '把小鱼移到圈内'
        if s.paused:
            tip='已暂停，按 P 继续'
        elif s.finished:
            tip='全部配对成功' if s.mode=='pairs' else f'本轮完成，最佳连击 {s.best} 次'
        elif s.catchable:
            tip='现在接球！'
        elif self.feedback and s.elapsed<self.feedback_until:
            tip=self.feedback+('，继续抛球' if s.mode=='ball' and s.ball_elapsed is None else '')
        return record+'\n'+tip

    def refresh(self):
        s=self.session
        self.pause_button.setEnabled(s.active)
        self.pause_button.setText('继续' if s.paused else '暂停')
        self.start_button.setText('重玩' if s.active or s.finished else '开始')
        text=self.summary()
        if text!=self.status.text():
            self.status.setText(text)
            self.fit_text()
        self.canvas.update()

    def deactivate(self):
        self.timer.stop()
        self.controller.sounds.stop_group('game')
        for s in self.sessions.values():
            s.active=False
            s.paused=False

    def closeEvent(self,event):
        self.deactivate()
        super().closeEvent(event)
