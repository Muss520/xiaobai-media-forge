"""Small monochrome glyphs drawn in logical coordinates. No icon font or network."""
from functools import lru_cache
from math import cos, sin, pi

from PySide6.QtCore import Qt, QPointF, QRectF, QSize
from PySide6.QtGui import QPainter, QPainterPath, QIcon, QPixmap, QPen, QColor, QPolygonF


def draw_glyph(painter, name, rect, ink='#282828', weight=1.75):
    """Fit a 24-unit line drawing in rect, respecting the painter's display scale."""
    p = painter
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(rect.x(),rect.y())
    p.scale(rect.width()/24.,rect.height()/24.)
    p.setBrush(Qt.NoBrush)
    color = QColor(ink)
    p.setPen(QPen(color,weight,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))

    def line(*coords):
        p.drawPolyline(QPolygonF([QPointF(x,y) for x,y in zip(coords[::2],coords[1::2])]))

    def ring(x,y,r):
        p.drawEllipse(QPointF(x,y),r,r)

    def solid(x,y,r):
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        ring(x,y,r)
        p.restore()

    def box(x,y,w,h,r=2):
        p.drawRoundedRect(QRectF(x,y,w,h),r,r)

    if name == 'photo':
        box(2.5,3.5,19,17,3)
        ring(8,9,1.7)
        line(3,17,8,13,11,15,16.5,9.5,21.5,15)
    elif name == 'film':
        box(2,4,20,16,3)
        line(10,9,15,12,10,15,10,9)
    elif name == 'live':
        ring(12,12,6.2)
        solid(12,12,2.8)
        p.drawArc(QRectF(2,2,20,20),25*16,215*16)
        for a in (260,282,304,326,348):
            solid(12+10*cos(a*pi/180),12-10*sin(a*pi/180),1.1)
    elif name == 'wand':
        line(3,18,14,7,17,10,6,21,3,18)
        line(11,10,14,13)
        for x,y,r in [(6,6,2.6),(19,4,1.8),(18,17,3)]:
            line(x-r,y,x+r,y)
            line(x,y-r,x,y+r)
    elif name == 'tune':
        for y,x in ((5,8),(12,16),(19,10)):
            line(3,y,x-2.2,y)
            ring(x,y,2.2)
            line(x+2.2,y,21,y)
    elif name == 'info':
        ring(12,12,9.4)
        solid(12,7.8,1.25)
        line(11,11,12,11,12,16)
        line(10.7,16,13.3,16)
    elif name == 'queue':
        for y in (5,12,19):
            line(10,y,21,y)
            solid(4,y,1.55)
    elif name == 'book':
        line(12,6,9,4,2,4,2,18,9,18,12,20,15,18,22,18,22,4,15,4,12,6,12,20)
    elif name == 'gear':
        ring(12,12,3.4)
        points=[]
        for i in range(8):
            for phase,radius in ((-.5,8),(-.23,8),(-.16,10.1),(.16,10.1),(.23,8)):
                angle=(i+phase)*pi/4
                points.append(QPointF(12+cos(angle)*radius,12+sin(angle)*radius))
        p.drawPolygon(QPolygonF(points))
    elif name == 'checkup':
        line(12,2,21,6,21,12,18,18,12,22,6,18,3,12,3,6,12,2)
        line(8,12,11,15,16,9)
    elif name == 'folder':
        line(2,9,2,6,4,4,9,4,12,7,20,7,22,9,22,18,20,20,4,20,2,18,2,9,22,9)
    elif name == 'files':
        box(3,2,14,17)
        line(20,7,20,20,18,22,7,22)
        line(6.5,10,13.5,10)
        line(10,6.5,10,13.5)
    elif name == 'search':
        ring(10,10,7)
        line(15,15,21,21)
    elif name == 'play':
        line(6,3.5,20,12,6,20.5,6,3.5)
    elif name == 'pause':
        box(6,4,3,16,1)
        box(15,4,3,16,1)
    elif name == 'stop':
        box(4,4,16,16,3)
    elif name == 'refresh':
        p.drawArc(QRectF(3.5,3.5,17,17),40*16,287*16)
        line(20,3,20,9,14,9)
    elif name == 'exit':
        line(12,3,12,11)
        p.drawArc(QRectF(3.3,3.5,17.4,17.4),126*16,288*16)
    elif name == 'eye':
        path=QPainterPath(QPointF(2,12))
        path.cubicTo(6,3,18,3,22,12)
        path.cubicTo(18,21,6,21,2,12)
        p.drawPath(path)
        ring(12,12,3.1)
    elif name == 'expand':
        line(4,10,4,4,10,4)
        line(14,4,20,4,20,10)
        line(4,14,4,20,10,20)
        line(14,20,20,20,20,14)
    elif name == 'ball':
        ring(12,12,9.6)
        p.drawArc(QRectF(-6,1,17,17),305*16,90*16)
        p.drawArc(QRectF(13,6,17,17),125*16,90*16)
        line(6,19.5,18,4.5)
    elif name == 'pairs':
        box(2.5,5,8,14)
        box(13.5,5,8,14)
        solid(6.5,12,1.6)
        solid(17.5,12,1.6)
    elif name == 'paw':
        for x,y in ((4,10),(9,5.6),(15,5.6),(20,10)):
            p.drawEllipse(QPointF(x,y),1.55,2.4)
        path=QPainterPath(QPointF(12,10))
        path.cubicTo(8,10,2,20,7,20)
        path.cubicTo(11,20,11,18,15,19.5)
        path.cubicTo(24,23,16,10,12,10)
        p.drawPath(path)
    elif name == 'fish':
        path=QPainterPath(QPointF(2,12))
        path.cubicTo(5,6,10,4,16,10)
        path.lineTo(22,6)
        path.lineTo(22,18)
        path.lineTo(16,14)
        path.cubicTo(10,20,5,18,2,12)
        p.drawPath(path)
        solid(7,11,1)
    elif name == 'heart':
        path=QPainterPath(QPointF(12,20))
        path.cubicTo(-7,8,6,-1,12,7)
        path.cubicTo(18,-1,31,8,12,20)
        p.drawPath(path)
    elif name == 'games':
        path=QPainterPath(QPointF(7,5))
        path.cubicTo(0,5,0,23,5,19)
        path.lineTo(9,15)
        path.lineTo(15,15)
        path.lineTo(19,19)
        path.cubicTo(24,23,24,5,17,5)
        path.closeSubpath()
        p.drawPath(path)
        line(5.5,10.3,10,10.3)
        line(7.75,8.1,7.75,12.5)
        solid(15,11.5,1.2)
        solid(18,9,1.2)
    elif name == 'audio':
        line(3,9,7,9,12,5,12,19,7,15,3,15,3,9)
        for radius in (6.3,10):
            p.drawArc(QRectF(11-radius,12-radius,2*radius,2*radius),-40*16,80*16)
    elif name == 'save':
        line(12,3,12,16)
        line(7,11,12,16,17,11)
        line(3,15,3,20,21,20,21,15)
    elif name == 'keyboard':
        box(2,5,20,14)
        for y in (9,12):
            for x in (6,10,14,18):
                solid(x,y,1)
        line(8,15.5,16,15.5)
    elif name == 'screen':
        box(2,3,20,14)
        line(12,17,12,21)
        line(8,21,16,21)
    else:
        p.restore()
        raise ValueError(name)
    p.restore()


@lru_cache(maxsize=96)
def icon(name, light=False):
    result = QIcon()
    for size in (16,18,20,24,27,30,32,36,40,48,60,72):
        surface=QPixmap(size,size)
        surface.fill(Qt.transparent)
        painter=QPainter(surface)
        try:
            draw_glyph(painter,name,surface.rect(),'#ffffff' if light else '#303030')
        finally:
            painter.end()
        result.addPixmap(surface)
    return result


def apply_icon(widget, name, *, light=False, size=18):
    widget.setIcon(icon(name,light))
    if hasattr(widget, 'setIconSize'):
        widget.setIconSize(QSize(size,size))
    return widget
