"""Local toy drawing and hit tests share one coordinate system, including at high DPI."""
import math
from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPainterPath
from PySide6.QtWidgets import QWidget

from .icons import draw_glyph


def square(point, size):
    return QRectF(point.x()-size/2,point.y()-size/2,size,size)


class PlayCanvas(QWidget):
    clicked=Signal()
    moved=Signal()

    def __init__(self,dialog):
        super().__init__(dialog)
        self.dialog=dialog
        self.pointer=QPointF(70,50)
        self.hover=-1
        self.keyboard=False
        self.setMinimumSize(240,170)
        self.setMouseTracking(True)
        self.setObjectName('playCanvas')
        self.setAccessibleName('玩具互动区')
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)

    @property
    def session(self):
        return self.dialog.session

    @property
    def still(self):
        return self.dialog.controller.pet.reduced or not self.session.active or self.session.paused

    def target_point(self):
        if self.session.mode=='wand':
            # New positions are opt-in game actions, never desktop movement.
            spots=((.63,.54),(.33,.38),(.73,.34),(.44,.65),(.26,.44),(.66,.61),(.49,.36))
            x,y=spots[self.session.score%len(spots)]
            return QPointF(self.width()*x,self.height()*y)
        return QPointF(self.width()*.70,self.height()*.48)

    def card_rect(self,i):
        gap=7
        size=min((self.width()-22-3*gap)/4,(self.height()-20-gap)/2)
        left=(self.width()-(size*4+gap*3))/2
        top=(self.height()-(size*2+gap))/2
        return QRectF(left+i%4*(size+gap),top+i//4*(size+gap),size,size)

    def card_at(self,point):
        return next((i for i in range(8) if self.card_rect(i).contains(point)),-1)

    def update_target(self,point):
        self.pointer=QPointF(max(10,min(self.width()-10,point.x())),max(10,min(self.height()-10,point.y())))
        target=self.target_point()
        self.session.target=math.hypot(self.pointer.x()-target.x(),self.pointer.y()-target.y())<=38
        if self.session.mode=='pairs':
            self.hover=self.card_at(point)
        self.update()

    def mouseMoveEvent(self,event):
        if self.session.paused:
            return
        self.keyboard=False
        self.update_target(event.position())
        if self.session.mode=='wand':
            self.moved.emit()

    def mousePressEvent(self,event):
        if event.button()!=Qt.LeftButton:
            return super().mousePressEvent(event)
        self.setFocus(Qt.MouseFocusReason)
        self.keyboard=False
        if self.session.paused or not self.session.active:
            return
        self.update_target(event.position())
        if self.session.mode=='pairs':
            if self.hover<0:
                return
            self.session.cursor=self.hover
        self.clicked.emit()

    def leaveEvent(self,event):
        self.hover=-1
        self.update()
        super().leaveEvent(event)

    def keyPressEvent(self,event):
        steps={Qt.Key_Left:(-1,0),Qt.Key_Right:(1,0),Qt.Key_Up:(0,-1),Qt.Key_Down:(0,1)}
        if event.key() in steps and not self.session.paused:
            self.keyboard=True
            dx,dy=steps[event.key()]
            if self.session.mode=='pairs':
                old=self.session.cursor
                self.session.cursor=((old//4+dy)%2)*4+(old%4+dx)%4
                self.update()
            elif self.session.mode=='wand':
                self.update_target(self.pointer+QPointF(18*dx,18*dy))
                self.moved.emit()
            event.accept()
        elif event.key() in (Qt.Key_Space,Qt.Key_Return,Qt.Key_Enter):
            if not event.isAutoRepeat():
                self.keyboard=True
                self.clicked.emit()
            event.accept()
        else:
            super().keyPressEvent(event)

    def draw_pairs(self,p):
        s=self.session
        for i,face in enumerate(s.cards):
            rect=self.card_rect(i)
            matched=i in s.matched
            open_card=matched or i in s.revealed and not s.paused
            focused=(i==s.cursor if self.keyboard else i==self.hover) and s.active and not s.paused
            p.setPen(QPen(QColor('#242424' if focused or open_card else '#dadada'),2 if focused else 1))
            p.setBrush(QColor('#242424' if matched else '#ffffff' if open_card else '#e4e4e4' if focused else '#f3f3f3'))
            p.drawRoundedRect(rect,9,9)
            if open_card:
                draw_glyph(p,face,square(rect.center(),rect.width()*.48),'#ffffff' if matched else '#242424')
            else:
                draw_glyph(p,'pairs',square(rect.center(),rect.width()*.31),'#878787')
                p.setPen(QColor('#626262'))
                font=p.font()
                font.setPixelSize(max(10,round(rect.width()*.16)))
                p.setFont(font)
                p.drawText(rect.adjusted(6,3,0,0),Qt.AlignTop|Qt.AlignLeft,str(i+1))

    def draw_cat(self,p,foot):
        pet=self.dialog.controller.pet
        frame=pet.frame_index if self.session.active and not self.session.paused else 0
        if self.session.finished:
            frame=pet.actions['joy'][1]
        sprite=pet.base_frames[frame]
        anchor=pet.frame_anchors[frame]
        scale=3 if self.height()>=232 and self.width()>=360 else 2
        x=round(foot.x())
        y=round(foot.y())
        p.setBrush(QColor('#e4e4e4'))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(x,y+1),12*scale,2.2*scale)
        p.setRenderHint(QPainter.SmoothPixmapTransform,False)
        p.drawPixmap(x-anchor[0]*scale,y-anchor[1]*scale,sprite.width()*scale,sprite.height()*scale,sprite)

    def ball_position(self,target):
        # The bounce and the visible contact window use the same times as the judge.
        elapsed=self.session.ball_elapsed
        start=QPointF(34,self.height()-28)
        bounce=QPointF(self.width()*.48,self.height()-28)
        if elapsed is None:
            return start
        if self.still:
            return target if self.session.catchable else bounce
        if elapsed<.45:
            t=elapsed/.45
            return start+(bounce-start)*t-QPointF(0,math.sin(t*math.pi)*(self.height()-64))
        if elapsed<.6:
            t=(elapsed-.45)/.15
            return bounce+(target-bounce)*t
        if elapsed<=1.15:
            t=(elapsed-.6)/.55
            return target+QPointF(16*t-8,-math.sin(t*math.pi)*8)
        t=(elapsed-1.15)/.25
        return target+QPointF(8+t*max(20,self.width()*.23-8),t*t*(self.height()-26-target.y()))

    def draw_toy(self,p):
        s=self.session
        target=self.target_point()
        ready=s.active and not s.paused and (s.target if s.mode=='wand' else s.catchable)
        cat_x=self.width()*.17 if s.mode=='wand' and target.x()>self.width()/2 else self.width()*.83
        if s.mode=='ball':
            cat_x=min(self.width()-39,self.width()*.88)
        p.setPen(QPen(QColor('#ececec'),1))
        p.drawLine(QPointF(18,self.height()-18),QPointF(self.width()-18,self.height()-18))
        self.draw_cat(p,QPointF(cat_x,self.height()-18))
        p.setPen(QPen(QColor('#242424' if ready else '#b0b0b0'),2,Qt.SolidLine if ready else Qt.DashLine))
        p.setBrush(QColor('#e9e9e9' if ready else '#f9f9f9'))
        p.drawEllipse(target,38,38)
        if s.mode=='wand':
            draw_glyph(p,'paw',square(target,30),'#c4c4c4')
            point=self.pointer
            path=QPainterPath(QPointF(18,14))
            path.quadTo(QPointF(point.x()*.55,min(point.y()+12,70)),point)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor('#686868'),1.4))
            p.drawPath(path)
            p.setPen(QPen(QColor('#292929'),5,Qt.SolidLine,Qt.RoundCap))
            p.drawLine(QPointF(18,14),path.pointAtPercent(.23))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor('#242424'))
            p.drawEllipse(point,15,15)
            draw_glyph(p,'fish',square(point,22),'#ffffff')
        else:
            point=self.ball_position(target)
            p.setBrush(QColor('#222222'))
            p.setPen(Qt.NoPen)
            p.drawEllipse(point,14,14)
            draw_glyph(p,'ball',square(point,27),'#ffffff')
            p.setBrush(QColor('#eeeeee'))
            p.drawRoundedRect(QRectF(10,9,self.width()-20,4),2,2)
            p.setBrush(QColor('#393939'))
            p.drawRoundedRect(QRectF(10,9,(self.width()-20)*s.remaining/30,4),2,2)
        if ready:
            draw_glyph(p,'heart',square(target+QPointF(34,-30),17),'#242424')

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        border='#7b7b7b' if self.hasFocus() and self.keyboard else '#dedede'
        p.setPen(QPen(QColor(border),1))
        p.setBrush(QColor('#ffffff'))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1,1,-1,-1),12,12)
        p.setClipRect(self.rect().adjusted(3,3,-3,-3))
        if self.session.mode=='pairs':
            self.draw_pairs(p)
        else:
            self.draw_toy(p)
        if self.session.paused:
            p.fillRect(self.rect().adjusted(4,4,-4,-4),QColor(255,255,255,221))
            draw_glyph(p,'pause',square(QPointF(self.rect().center()),40))
        p.end()
