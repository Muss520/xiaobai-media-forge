"""Painted mode selectors avoid opacity effects and preserve native keyboard controls."""
from PySide6.QtCore import Qt, QSize, QRectF, Property
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QPushButton, QSizePolicy
from .icons import draw_glyph


class ModeButton(QPushButton):
    def __init__(self,text,symbol,motion):
        super().__init__(text)
        self.motion=motion
        self.symbol=symbol
        self._lift=0.
        self._selection=0.
        self.compact=False
        self.show_symbol=True
        self.setSizePolicy(QSizePolicy.Fixed,QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setProperty('selfPainted',True)
        self.toggled.connect(self.move_indicator)

    def set_appearance(self,compact,show_symbol):
        if (self.compact,self.show_symbol)!=(compact,show_symbol):
            self.compact,self.show_symbol=compact,show_symbol
            self.updateGeometry()
            self.update()

    def sizeHint(self):
        metrics=self.fontMetrics()
        padding=16 if self.compact else 28
        extra=(22 if self.compact else 26) if self.show_symbol else 0
        return QSize(metrics.horizontalAdvance(self.text())+padding+extra,
                     max(34,metrics.height()+(9 if self.compact else 15)))

    minimumSizeHint=sizeHint

    def set_lift(self,value):
        self._lift=value
        self.update()

    def set_selection(self,value):
        self._selection=value
        self.update()

    lift=Property(float,lambda self:self._lift,set_lift)
    selection=Property(float,lambda self:self._selection,set_selection)

    def move_indicator(self,selected):
        if not self.isVisible():
            self.set_selection(float(selected))
        else:
            self.motion.animate(self,b'selection',float(selected))

    def enterEvent(self,event):
        super().enterEvent(event)
        self.motion.animate(self,b'lift',1.)

    def leaveEvent(self,event):
        super().leaveEvent(event)
        self.motion.animate(self,b'lift',0.)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        selected=self.isChecked()
        background=QColor('#222222') if selected else QColor(247,247,247)
        if selected:
            background=background.lighter(int(100+38*self._lift))
        elif self._lift or self._selection:
            level=round(247-16*max(self._lift,self._selection))
            background=QColor(level,level,level)
        if self.isDown():
            background=background.darker(112)
        rect=QRectF(self.rect()).adjusted(1,1,-1,-1)
        if selected:
            gap=2*(1-self._selection)
            rect.adjust(gap,gap,gap*-1,gap*-1)
        p.setPen(Qt.NoPen)
        p.setBrush(background)
        p.drawRoundedRect(rect,7,7)
        if self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor('#aaaaaa' if selected else '#666666'),1,Qt.DashLine))
            p.drawRoundedRect(rect.adjusted(2,2,-2,-2),5,5)
        color='#ffffff' if selected else '#383838'
        offset=(1 if self.isDown() else 0)
        start=8 if self.compact else 14
        if self.show_symbol:
            d=16 if self.compact else 19
            draw_glyph(p,self.symbol,QRectF(start,(self.height()-d)/2+offset,d,d),color)
            start+=22 if self.compact else 26
        p.setPen(QColor(color))
        p.drawText(QRectF(start,offset,self.width()-start,self.height()),Qt.AlignLeft|Qt.AlignVCenter,self.text())
        p.end()
