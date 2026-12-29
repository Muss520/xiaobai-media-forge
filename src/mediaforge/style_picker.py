"""Four independent preview buttons. Accessories are rendered, never baked into the atlas."""
from PySide6.QtCore import Qt, Signal, QSize, QRectF, QEvent
from PySide6.QtGui import QPainter,QColor,QPen
from PySide6.QtWidgets import QPushButton,QWidget,QHBoxLayout,QSizePolicy,QButtonGroup
from .cat_style import STYLES,pose


class Choice(QPushButton):
    def __init__(self,pet,key,title):
        super().__init__(title)
        self.frame=pose(pet.raw_frames[0],0,key)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(title)
        self.setProperty('selfPainted',True)
        self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        self.setAutoDefault(False)
        self.short={'classic':'原版','bow':'蝴蝶结','beret':'画家帽','sprout':'小芽'}[key]

    def sizeHint(self):
        return QSize(104,80+self.fontMetrics().height())

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        dark=self.isChecked()
        p.setPen(QPen(QColor('#242424' if dark else '#777777' if self.hasFocus() else '#dcdcdc'),2 if dark else 1))
        p.setBrush(QColor('#ededed' if self.underMouse() or dark else '#ffffff'))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1,1,-1,-1),9,9)
        if self.hasFocus():
            p.setPen(QPen(QColor('#505050'),1,Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(4,4,-4,-4),7,7)
        p.drawPixmap((self.width()-64)//2,4,64,64,self.frame)
        p.setPen(QColor('#202020' if dark else '#4f4f4f'))
        label=self.text() if p.fontMetrics().horizontalAdvance(self.text())+8<=self.width() else self.short
        p.drawText(QRectF(2,66,self.width()-4,self.height()-72),Qt.AlignCenter,label)
        p.end()


class StylePicker(QWidget):
    changed=Signal(str)

    def __init__(self,pet):
        super().__init__()
        self.group=QButtonGroup(self)
        self.buttons={}
        row=QHBoxLayout(self)
        row.setContentsMargins(0,0,0,0)
        row.setSpacing(7)
        for key,title in STYLES.items():
            button=Choice(pet,key,title)
            row.addWidget(button,1)
            self.group.addButton(button)
            self.buttons[key]=button
            button.clicked.connect(lambda checked=False,k=key:self.changed.emit(k))

    def select(self,style):
        self.buttons.get(style,self.buttons['classic']).setChecked(True)
