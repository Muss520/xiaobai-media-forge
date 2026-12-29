"""One space-bar viewer per window, with synchronized zoom and read-only comparisons."""
from PySide6.QtCore import Qt,QPointF,QSize,QRectF,QTimer,Signal,QSignalBlocker
from PySide6.QtGui import QColor,QPainter,QPen,QKeySequence,QShortcut,QImage
from PySide6.QtWidgets import (QDialog,QHBoxLayout,QVBoxLayout,QPushButton,QWidget,
                                QLabel,QComboBox,QSlider,QSizePolicy)

from .formats import VIDEO_EXTENSIONS
from .preview_reader import PreviewReader, PreviewSource
from .task_details import ElidedLabel


class CompareCanvas(QWidget):
    scale_changed=Signal(float)

    def __init__(self):
        super().__init__()
        self.frames=[]
        self.zoom=1.
        self.pan=QPointF()
        self.drag=None
        self.message='读取预览…'
        self.setMinimumSize(170,90)
        self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName('原片与成品预览，滚轮缩放，拖动查看细节，双击还原')
        self.setToolTip('滚轮缩放，拖动查看细节，双击切换适应大小和两倍放大')
        self.new_pattern()

    def new_pattern(self):
        self.pattern=QImage(20,20,QImage.Format_RGB32)
        self.pattern.fill(QColor('#f2f2f2'))
        p=QPainter(self.pattern)
        for d in (0,10):
            p.fillRect(d,d,10,10,QColor('#dedede'))
        p.end()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.drag=None
        self.pan=self.clamp(self.pan)

    def clamp(self,point):
        bound=(self.zoom-1)/2
        return QPointF(max(-bound,min(bound,point.x())),max(-bound,min(bound,point.y())))

    def scale_to(self,zoom,point=None):
        old=self.zoom
        self.zoom=max(1.,min(8.,zoom))
        if point is not None:
            pane=min(len(self.frames)-1,int(point.x()*len(self.frames)/max(1,self.width())))
            if pane>=0:
                area=self.area(pane)
                rel=QPointF((point.x()-area.center().x())/max(1,area.width()),
                            (point.y()-area.center().y())/max(1,area.height()))
                self.pan=rel-(rel-self.pan)*(self.zoom/old)
        self.pan=self.clamp(self.pan)
        self.scale_changed.emit(self.zoom)
        self.setCursor(Qt.OpenHandCursor if self.zoom>1 else Qt.ArrowCursor)
        self.update()

    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton and self.zoom>1:
            self.drag=event.position(),self.pan
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self,event):
        if self.drag and event.buttons()&Qt.LeftButton:
            delta=event.position()-self.drag[0]
            area=self.area(0)
            self.pan=self.clamp(self.drag[1]+QPointF(delta.x()/max(1,area.width()),
                                                     delta.y()/max(1,area.height())))
            self.update()

    def mouseReleaseEvent(self,event):
        self.drag=None
        self.setCursor(Qt.OpenHandCursor if self.zoom>1 else Qt.ArrowCursor)

    def mouseDoubleClickEvent(self,event):
        if event.button()==Qt.LeftButton:
            self.drag=None
            self.scale_to(1. if self.zoom>1 else 2.,event.position())

    def wheelEvent(self,event):
        if event.angleDelta().y():
            self.scale_to(self.zoom*(1.25 if event.angleDelta().y()>0 else .8),event.position())
            event.accept()

    def area(self,index):
        width=self.width()/max(1,len(self.frames))
        return QRectF(index*width+3,2,max(1,width-6),max(1,self.height()-self.fontMetrics().height()-13))

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform, self.zoom<2)
        if not self.frames:
            p.setPen(QColor('#484848'))
            p.drawText(self.rect().adjusted(14,8,-14,-8),Qt.AlignCenter|Qt.TextWordWrap,self.message)
        for i,(title,frame) in enumerate(self.frames):
            area=self.area(i)
            img=frame.pixels
            factor=self.zoom*min(area.width()/img.width(),area.height()/img.height())
            dest=QRectF(0,0,img.width()*factor,img.height()*factor)
            dest.moveCenter(area.center()+QPointF(self.pan.x()*area.width(),self.pan.y()*area.height()))
            if dest.width()<area.width():
                dest.moveLeft(area.center().x()-dest.width()/2)
            else:
                dest.moveLeft(max(area.right()-dest.width(),min(area.left(),dest.left())))
            if dest.height()<area.height():
                dest.moveTop(area.center().y()-dest.height()/2)
            else:
                dest.moveTop(max(area.bottom()-dest.height(),min(area.top(),dest.top())))
            p.save()
            p.setPen(QPen(QColor('#e1e1e1'),1))
            p.setBrush(QColor('#eeeeee'))
            p.drawRoundedRect(area,7,7)
            p.setClipRect(area.adjusted(1,1,-1,-1))
            if img.hasAlphaChannel():
                from PySide6.QtGui import QBrush
                p.fillRect(dest,QBrush(self.pattern))
            p.drawImage(dest,img)
            p.restore()
            label=title+'  ·  '+frame.description
            p.setPen(QColor('#353535'))
            p.drawText(QRectF(area.left(),area.bottom()+6,area.width(),self.fontMetrics().height()+2),
                       Qt.AlignCenter,self.fontMetrics().elidedText(label,Qt.ElideRight,int(area.width())))
        p.end()


class PreviewDialog(QDialog):
    def __init__(self,host):
        super().__init__(host,Qt.Window|Qt.WindowMaximizeButtonHint|Qt.WindowCloseButtonHint)
        self.host=host
        self.setWindowTitle('快速预览 · 小白媒体工坊')
        self.setMinimumSize(520,340)
        self.readers=set()
        self.reader=None
        self.serial=0
        self.sources=[]
        self.current=-1
        self.video=False
        self.a=self.b=None
        root=QVBoxLayout(self)
        root.setContentsMargins(12,10,12,10)
        root.setSpacing(7)
        nav=QHBoxLayout()
        self.prev=QPushButton('上一项')
        self.next=QPushButton('下一项')
        self.prev.setAccessibleName('上一项')
        self.next.setAccessibleName('下一项')
        self.prev.setToolTip('上一项（PgUp）')
        self.next.setToolTip('下一项（PgDown）')
        self.prev.clicked.connect(lambda:self.browse(-1))
        self.next.clicked.connect(lambda:self.browse(1))
        self.title=ElidedLabel()
        self.title.setTextFormat(Qt.PlainText)
        self.part=QComboBox()
        self.part.addItems(['照片','视频'])
        self.part.currentIndexChanged.connect(self.component)
        self.layout_mode=QComboBox()
        self.layout_mode.addItems(['左右对照','仅原片','仅结果'])
        self.layout_mode.currentIndexChanged.connect(self.render)
        for widget in (self.prev,self.next,self.title,self.part,self.layout_mode):
            nav.addWidget(widget,1 if widget is self.title else 0)
        root.addLayout(nav)
        self.canvas=CompareCanvas()
        self.canvas.scale_changed.connect(self.scaled)
        root.addWidget(self.canvas,1)
        self.transport=QWidget()
        bar=QHBoxLayout(self.transport)
        bar.setContentsMargins(0,0,0,0)
        self.seek=QSlider(Qt.Horizontal)
        self.seek.setRange(0,1000)
        self.seek.setAccessibleName('预览位置')
        self.seek.valueChanged.connect(self.seek_changed)
        self.time=QLabel()
        bar.addWidget(self.seek,1)
        bar.addWidget(self.time)
        root.addWidget(self.transport)
        bottom=QHBoxLayout()
        self.note=ElidedLabel()
        self.note.setObjectName('muted')
        self.note.setTextFormat(Qt.PlainText)
        bottom.addWidget(self.note,1)
        self.minus=QPushButton('−')
        self.minus.clicked.connect(lambda:self.canvas.scale_to(self.canvas.zoom/1.5))
        self.minus.setAccessibleName('缩小')
        self.fit=QPushButton('适应')
        self.fit.clicked.connect(lambda:self.canvas.scale_to(1.))
        self.plus=QPushButton('＋')
        self.plus.clicked.connect(lambda:self.canvas.scale_to(self.canvas.zoom*1.5))
        self.plus.setAccessibleName('放大')
        close=QPushButton('关闭')
        close.clicked.connect(self.reject)
        for button in (self.minus,self.fit,self.plus,close):
            bottom.addWidget(button)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        root.addLayout(bottom)
        self.delayed=QTimer(self,singleShot=True,interval=145)
        self.delayed.timeout.connect(self.request)
        for key,callback in (('Space',self.reject),('PgUp',lambda:self.browse(-1)),
                             ('PgDown',lambda:self.browse(1)),('Ctrl+0',lambda:self.canvas.scale_to(1.))):
            key=QShortcut(QKeySequence(key),self)
            key.activated.connect(callback)
        self.finished.connect(self.retire)
        self.host.motion.watch_buttons(self)
        area=host.screen().availableGeometry()
        self.resize(min(1060,area.width()-48),min(720,area.height()-58))

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if not hasattr(self,'layout_mode'):
            return
        tight=self.width()<max(655, self.fontMetrics().horizontalAdvance('宽')*23+215)
        self.prev.setText('‹' if tight else '上一项')
        self.next.setText('›' if tight else '下一项')
        for i,word in enumerate(('对照','原片','结果') if tight else ('左右对照','仅原片','仅结果')):
            self.layout_mode.setItemText(i,word)
        self.layout_mode.setMinimumWidth(self.fontMetrics().horizontalAdvance('对照' if tight else '左右对照')+40)
        self.part.setMinimumWidth(self.fontMetrics().horizontalAdvance('照片')+40)

    def keyPressEvent(self,event):
        if event.key() in (Qt.Key_Left,Qt.Key_Right):
            self.browse(-1 if event.key()==Qt.Key_Left else 1)
        else:
            super().keyPressEvent(event)

    def launch(self,jobs,job,part=0):
        self.sources=[PreviewSource.snapshot(item) for item in jobs]
        if not self.sources:
            return
        self.current=next((i for i,s in enumerate(self.sources) if s.key==job.id),0)
        if not self.reader:
            self.reader=worker=PreviewReader(self)
            worker.ready.connect(self.loaded)
            worker.finished.connect(self.reader_done)
            self.readers.add(worker)
            worker.start()
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.activateWindow()
        self.raise_()
        self.show_current(part)

    def reader_done(self):
        worker=self.sender()
        if not worker:
            return
        self.readers.discard(worker)
        if self.reader is worker:
            self.reader=None
        worker.deleteLater()

    def retire(self,*_):
        self.serial+=1
        self.delayed.stop()
        if self.reader:
            self.reader.stop()
            self.reader=None
        self.a=self.b=None
        self.sources=[]
        self.canvas.frames=[]

    def browse(self,delta):
        if 0<=self.current+delta<len(self.sources):
            self.current+=delta
            self.show_current()

    def show_current(self,part=0):
        source=self.sources[self.current]
        self.prev.setVisible(len(self.sources)>1)
        self.next.setVisible(len(self.sources)>1)
        self.prev.setEnabled(self.current>0)
        self.next.setEnabled(self.current+1<len(self.sources))
        self.title.setText(f'{self.current+1} / {len(self.sources)}    '+source.path.name)
        self.title.setToolTip(str(source.path))
        self.part.setVisible(source.live)
        video_only=source.output and not any(p.suffix.lower() not in VIDEO_EXTENSIONS for p in source.output)
        with QSignalBlocker(self.part):
            self.part.setCurrentIndex(int(bool(source.live and (part or source.motion or video_only))))
        self.component()
        self.canvas.setFocus()

    def component(self,*_):
        if not self.sources:
            return
        source=self.sources[self.current]
        self.video=(self.part.currentIndex()==1 if source.live else source.path.suffix.lower() in VIDEO_EXTENSIONS)
        self.delayed.stop()
        with QSignalBlocker(self.seek):
            self.seek.setValue(0)
        self.canvas.scale_to(1.)
        self.canvas.frames=[]
        self.canvas.message='正在读取预览…'
        self.canvas.update()
        self.layout_mode.hide()
        self.transport.hide()
        self.a=self.b=None
        self.request()

    def seek_changed(self,*_):
        self.time.setText(f'{self.seek.value()/10:g} %')
        self.serial+=1
        self.delayed.start()

    def request(self):
        if self.reader is not None and self.sources:
            self.serial+=1
            self.note.setText('取帧中…' if self.video else '读取中…')
            self.reader.submit(self.serial,self.sources[self.current],self.video,self.seek.value()/1000.)

    def loaded(self,serial,original,result,error):
        if serial!=self.serial or not self.isVisible():
            return
        self.a,self.b=original,result
        self.layout_mode.setVisible(bool(original and result))
        self.canvas.message=error
        if original:
            seekable=original.length>0 or original.frames>1
            self.transport.setVisible(seekable)
            self.time.setText(original.position)
            self.time.setToolTip('选择取帧位置，预览图按显示尺寸缩放')
        else:
            self.transport.setVisible(bool(self.seek.value()))
        self.render()
        self.note.setText(error or '滚轮缩放 · 拖动平移 · 方向键翻页 · 空格关闭')
        self.note.setToolTip(error or '只读缩放预览。视频按时间取帧，动图按帧序定位。PgUp / PgDown 可随时翻页。')

    def scaled(self,z):
        self.fit.setText('适应' if z==1 else f'{z:.1f}×')
        self.fit.setToolTip('恢复适应窗口（Ctrl+0）')
        self.minus.setEnabled(z>1.)
        self.plus.setEnabled(z<8.)

    def render(self,*_):
        mode=self.layout_mode.currentIndex() if self.b else 1
        frames=[]
        if self.a and mode!=2:
            frames.append(('原片',self.a))
        if self.b and mode!=1:
            frames.append(('结果',self.b))
        self.canvas.frames=frames
        self.canvas.setToolTip('\n'.join(title+'  ·  '+frame.description for title,frame in frames)+
                               '\n滚轮缩放，拖动查看细节，双击还原')
        self.canvas.update()
