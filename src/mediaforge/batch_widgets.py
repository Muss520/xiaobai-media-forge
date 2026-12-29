"""Lightweight painting for batch rows; one delegate per view, not one widget per file."""
from PySide6.QtCore import Qt, QRect, QRectF, QSize, QPointF, QEvent, Property, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QFont
from PySide6.QtWidgets import (QFrame, QLabel, QVBoxLayout, QHBoxLayout, QPushButton, QWidget,
                               QStyledItemDelegate, QStyle, QSizePolicy)
from .models import human_size
from .results import KIND_LABEL
from .workflow import job_kind


class StepLine(QWidget):
    previous = Signal()

    def __init__(self, motion=None):
        super().__init__()
        self.motion = motion
        self.current = 0
        self.back_enabled = False
        self._phase = 0.0
        self.first_area = QRect()
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName('转换步骤')

    def sizeHint(self):
        return QSize(340, max(32, self.fontMetrics().height() + 10))

    def set_phase(self, value):
        self._phase = value
        self.update()

    phase = Property(float, lambda self: self._phase, set_phase)

    def set_step(self, value, back_enabled=False):
        self.back_enabled = back_enabled and value == 1
        if not self.back_enabled:
            self.unsetCursor()
            self.setToolTip('')
        if self.current == value:
            return
        self.current = value
        if self.motion and self.isVisible():
            self.motion.animate(self, b'phase', float(value))
        else:
            self.phase = float(value)
        self.setAccessibleDescription(f'第 {value+1} 步，共 3 步')
        self.update()

    def mouseMoveEvent(self, event):
        if self.back_enabled and self.first_area.contains(event.position().toPoint()):
            self.setCursor(Qt.PointingHandCursor)
            self.setToolTip('返回素材列表，保留格式设置')
        else:
            self.unsetCursor()
            self.setToolTip('')

    def mouseReleaseEvent(self, event):
        if (self.back_enabled and event.button() == Qt.LeftButton
                and self.first_area.contains(event.position().toPoint())):
            self.previous.emit()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        font = self.font()
        m = self.fontMetrics()
        diameter = max(22, m.height()+2)
        labels = ('添加素材', '选择需求', '处理结果')
        text_width = max(m.horizontalAdvance(t) for t in labels)+4
        block = diameter + 9 + text_width
        available = self.width()-block
        y = self.height() // 2
        self.first_area = QRect(0, 0, block, self.height())
        for i, text in enumerate(labels):
            x = i*available//2
            if i < 2:
                p.setPen(QPen(QColor('#cecece'), 1))
                start, end = x+block+12, x+available//2-16
                if end > start:
                    p.drawLine(start, y, end, y)
                    filled = min(1., max(0., self._phase-i))
                    if filled > 0:
                        p.setPen(QPen(QColor('#404040'), 1.45, Qt.SolidLine, Qt.RoundCap))
                        p.drawLine(start, y, start + round((end-start)*filled), y)
            active = i <= self.current
            p.setBrush(QColor('#222222' if active else '#e4e4e4'))
            p.setPen(Qt.NoPen)
            circle = QRect(x, y-diameter//2, diameter, diameter)
            p.drawEllipse(circle)
            p.setPen(QColor('white' if active else '#666666'))
            if i < self.current:
                p.setPen(QPen(QColor('white'), 2, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(x+diameter//2-5, y, x+diameter//2-1, y+4)
                p.drawLine(x+diameter//2-1, y+4, x+diameter//2+5, y-4)
            else:
                p.drawText(circle, Qt.AlignCenter, str(i+1))
            font.setWeight(QFont.DemiBold if self.current == i else QFont.Normal)
            p.setFont(font)
            p.setPen(QColor('#1c1c1c' if active else '#676767'))
            p.drawText(QRect(x+diameter+9, 0, text_width, self.height()), Qt.AlignVCenter, text)
        p.end()


class MediaMark(QWidget):
    """Outlined album with photo and video marks on the empty drop target."""
    def __init__(self):
        super().__init__()
        self.setFixedSize(104, 76)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._spread = 0.

    def set_spread(self, value):
        self._spread = value
        self.update()

    spread = Property(float, lambda self: self._spread, set_spread)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor('#2b2b2b'), 2.1, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(QColor('#efefef'))
        p.translate(QPointF(60 + 5*self._spread, 32 - 1.5*self._spread))
        p.rotate(10 + 6*self._spread)
        p.drawRoundedRect(QRectF(-27, -22, 54, 44), 6, 6)
        p.drawLine(4, -11, 16, -3)
        p.drawLine(16, -3, 4, 5)
        p.drawLine(4, 5, 4, -11)
        p.resetTransform()
        p.translate(QPointF(40 - 5*self._spread, 42 - 2*self._spread))
        p.rotate(-8 - 6*self._spread)
        p.setBrush(QColor('white'))
        p.drawRoundedRect(QRectF(-28, -22, 56, 44), 6, 6)
        p.drawEllipse(QPointF(11, -9), 4, 4)
        p.drawPolyline([QPointF(-21, 12), QPointF(-8, -4), QPointF(2, 7),
                        QPointF(8, 1), QPointF(20, 12), QPointF(-21, 12)])
        p.end()


class DropPanel(QFrame):
    def __init__(self, host):
        super().__init__()
        self.setObjectName('dropPanel')
        self.setCursor(Qt.PointingHandCursor)
        self.host = host
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 12, 12, 12)
        box.setSpacing(9)
        box.addStretch()
        self.mark = MediaMark()
        box.addWidget(self.mark, 0, Qt.AlignHCenter)
        self.title = QLabel('拖入文件或整个文件夹')
        self.title.setObjectName('dropTitle')
        self.title.setAlignment(Qt.AlignCenter)
        box.addWidget(self.title)
        self.subtitle = QLabel('图片、视频和 Live Photo 可混合添加')
        self.subtitle.setObjectName('muted')
        self.subtitle.setAlignment(Qt.AlignCenter)
        box.addWidget(self.subtitle)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addStretch()
        self.files = QPushButton('添加文件')
        self.files.setObjectName('primary')
        from .icons import apply_icon
        apply_icon(self.files,'files',light=True)
        self.files.setToolTip('选择一份或多份素材（Ctrl+O）')
        self.files.clicked.connect(host.choose_files)
        self.folder = QPushButton('添加文件夹')
        apply_icon(self.folder,'folder')
        self.folder.setToolTip('包含子文件夹（Ctrl+Shift+O）')
        self.folder.clicked.connect(host.choose_folder)
        row.addWidget(self.files)
        row.addWidget(self.folder)
        row.addStretch()
        box.addLayout(row)
        self.tip = QLabel('也可以按 Ctrl + V 粘贴已复制的文件')
        self.tip.setObjectName('smallNote')
        self.tip.setAlignment(Qt.AlignCenter)
        box.addWidget(self.tip)
        box.addStretch()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        base = self.title.sizeHint().height() + self.subtitle.sizeHint().height() + self.files.sizeHint().height() + 46
        self.tip.setVisible(self.height() >= base + 9 + self.tip.sizeHint().height())
        self.mark.setVisible(self.height() >= base + 18 + self.tip.sizeHint().height() + self.mark.height())

    def animate_mark(self, receiving=False):
        motion = getattr(self.host, 'motion', None) or getattr(getattr(self.host, 'window', None), 'motion', None)
        if motion:
            target = 0. if motion.reduced else 1. if receiving else .6 if self.underMouse() else 0.
            motion.animate(self.mark, b'spread', target)

    def enterEvent(self, event):
        super().enterEvent(event)
        self.animate_mark(bool(self.property('receiving')))

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.animate_mark(bool(self.property('receiving')))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled() and self.rect().contains(event.pos()):
            self.host.choose_files()


class FileDelegate(QStyledItemDelegate):
    def __init__(self, view, lookup):
        super().__init__(view)
        self.lookup = lookup

    def sizeHint(self, option, index):
        return QSize(200, max(64, 2 * option.fontMetrics.height() + 18))

    def paint(self, p, option, index):
        job = self.lookup.get(index.data(Qt.UserRole))
        if not job:
            return
        p.save()
        p.setClipRect(option.rect)
        p.setRenderHint(QPainter.Antialiasing)
        r = option.rect
        selected = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)
        p.fillRect(r, QColor('#e6e6e6' if selected else '#f6f6f6' if hover else 'white'))
        if selected:
            p.fillRect(QRect(r.left(),r.top()+6,3,r.height()-12), QColor('#212121'))
        p.setPen(QColor('#ebebeb'))
        p.drawLine(r.left()+12,r.bottom(),r.right()-12,r.bottom())
        icon = index.data(Qt.DecorationRole)
        square = QRect(r.left()+12, r.center().y()-21, 42, 42)
        if icon and not icon.isNull():
            icon.paint(p, square, Qt.AlignCenter)
        else:
            p.setBrush(QColor('#f3f3f3'))
            p.setPen(QPen(QColor('#d9d9d9'), 1))
            p.drawRoundedRect(square, 5, 5)
            p.setPen(QColor('#535353'))
            font = QFont(option.font)
            font.setPixelSize(11)
            p.setFont(font)
            p.drawText(square, Qt.AlignCenter, job.path.suffix[1:].upper()[:5])
        m = option.fontMetrics
        status = job.status if job.status != '处理中' else f'{min(job.progress,99)}%'
        tag_width = max(m.horizontalAdvance(status)+18, m.horizontalAdvance('已取消')+16)
        tag = QRect(r.right()-tag_width-12,r.center().y()-m.height()//2-3,tag_width,m.height()+6)
        p.setFont(option.font)
        p.setBrush(QColor('#292929' if job.status in {'失败','处理中'} else '#efefef'))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(tag, 5, 5)
        p.setPen(QColor('white' if job.status in {'失败','处理中'} else '#353535'))
        p.drawText(tag, Qt.AlignCenter, status)
        x = square.right()+12
        w = max(12, tag.left()-x-10)
        p.setPen(QColor('#191919'))
        p.drawText(QRect(x,r.center().y()-m.height()-1,w,m.height()+2), Qt.AlignVCenter,
                   m.elidedText(job.path.name, Qt.ElideMiddle, w))
        info = job.info
        if job.error:
            note = job.error.splitlines()[0]
        else:
            note = KIND_LABEL[job_kind(job)]
            if info:
                note += f'   ·   {info.width} × {info.height}   ·   {human_size(info.size)}'
            if job.status == '完成':
                note += ' → '+human_size(job.output_size)
            else:
                if job.path.parent.name:
                    note += '   ·   '+job.path.parent.name
        small = QFont(option.font)
        small.setPixelSize(max(12, int(m.height()*.58)))
        p.setFont(small)
        p.setPen(QColor('#606060'))
        p.drawText(QRect(x,r.center().y()+1,w,m.height()), Qt.AlignVCenter,
                   p.fontMetrics().elidedText(note, Qt.ElideRight, w))
        p.restore()


class ProgressDelegate(QStyledItemDelegate):
    """The queue is sequential. Paint only visible rows, even with thousands of files."""
    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        status, value = index.data(Qt.UserRole) or ('待读取', 0)
        value = min(100 if status == '完成' else 99, max(0, value))
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        r = option.rect.adjusted(10, 0, -10, 0)
        bar = QRectF(r.left(), r.center().y()-option.fontMetrics.height()/2-6, r.width(), 4)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor('#dcdcdc'))
        painter.drawRoundedRect(bar, 2, 2)
        bar.setWidth(r.width()*value/100)
        painter.setBrush(QColor('#454545'))
        painter.drawRoundedRect(bar, 2, 2)
        painter.setPen(QColor('#383838'))
        text = status if not value or status in {'失败','已取消'} else f'{status} · {value}%'
        if option.fontMetrics.horizontalAdvance(text) > r.width():
            if status == '完成':
                text = '100%'
            elif 0 < value < 100 and status not in {'失败','已取消'}:
                text = f'{value}%'
            else:
                text = option.fontMetrics.elidedText(text, Qt.ElideRight, r.width())
        painter.drawText(r.adjusted(0,9,0,0),Qt.AlignCenter,text)
        painter.restore()
