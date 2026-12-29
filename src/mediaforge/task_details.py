"""Compact task summary with a single reusable full-detail window."""
from PySide6.QtCore import Qt,QEvent
from PySide6.QtWidgets import QFrame,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QDialog,QTextBrowser,QSizePolicy,QLayout

def parameter_details(value, title='输出参数'):
    """Describe only controls that participate in the selected export."""
    from .models import VideoOptions, ImageOptions, LiveOptions, human_size
    if not isinstance(value, (VideoOptions, ImageOptions, LiveOptions)):
        return []
    items = ['', title]
    add = lambda label, text: items.append(f'{label}    {text}')
    if isinstance(value, LiveOptions):
        mode = value.mode
        add('导出方式', {'both':'普通照片和视频','video':'仅视频','image':'仅照片',
                         'animation':'动图','preserve':'保留 Live'}.get(mode, mode))
        if mode == 'preserve':
            add('封装', value.format.upper())
        if value.target_bytes:
            add('整组体积上限' if mode in ('preserve','both') else '体积上限', human_size(value.target_bytes))
        if mode != 'video':
            items.extend(parameter_details(value.image, '动图设置' if mode=='animation' else '照片设置'))
        if mode == 'animation':
            add('动图帧率', f'{value.animation_fps:g} fps' if value.animation_fps else '跟随原片，最高 30 fps')
        elif mode == 'preserve' or (mode == 'both' and value.video_copy):
            items.extend(['', '视频设置', '原始 MOV 逐字节复制。保留画面、音轨及视频内的信息。'])
        elif mode in ('video','both'):
            if mode == 'both' and value.target_bytes:
                from dataclasses import replace
                items.extend(parameter_details(replace(value.video, mode='size', target_bytes=0), '视频设置'))
                items.append('视频使用整组上限扣除照片后的剩余空间。')
            else:
                items.extend(parameter_details(value.video, '视频设置'))
        return items
    add('格式', 'JPEG' if value.format=='jpg' else value.format.upper())
    if value.target_bytes:
        add('体积上限', human_size(value.target_bytes))
    if isinstance(value, VideoOptions) and value.remux:
        add('封装方式', '直接封装，保持原视频和音频码流')
        add('原始元数据', '保留' if value.metadata else '不复制')
        return items
    bounds = f'{value.width or "自动"} × {value.height or "自动"}'
    size = {'original':'保持原尺寸', 'custom':bounds, '2160p':'4K'}.get(value.resolution_preset,value.resolution_preset)
    add('分辨率', size)
    if value.resolution_preset != 'original':
        add('宽高比', '保持' if value.aspect else '按指定尺寸')
        add('允许放大', '是' if value.upscale else '否')
    if isinstance(value,VideoOptions):
        add('视频编码', value.codec.upper()+'  ·  '+value.encoder.upper())
        add('像素格式', value.pixel_format)
        add('编码规格', '自动' if value.profile=='auto' else value.profile)
        if value.keyframe_interval:
            add('关键帧间隔', f'{value.keyframe_interval} 帧')
        add('编码速度', value.speed)
        add('帧率', f'{value.fps:g} fps' if value.fps else '跟随原片')
        if value.mode=='bitrate':
            add('平均码率', f'{value.bitrate} kbps')
        elif value.mode=='quality':
            add('质量值', value.quality)
        else:
            add('控制方式', '按目标体积调整视频码率')
        if value.audio_codec in ('none','copy'):
            add('音频设置', '移除音频' if value.audio_codec=='none' else '保留原音轨')
        else:
            add('音频设置', f'{value.audio_codec.upper()}  ·  {value.audio_bitrate} kbps')
            add('采样率', f'{value.sample_rate} Hz' if value.sample_rate else '跟随原片')
            add('声道', {0:'跟随原片',1:'单声道',2:'立体声'}.get(value.channels,value.channels))
    else:
        if value.format in ('png','apng'):
            add('PNG 压缩级别', value.png_level)
        elif value.format=='webp' and value.lossless:
            add('图片编码', '无损')
        elif value.format in ('jpg','avif','webp','heic'):
            add('质量上限' if value.target_bytes else '质量', value.quality)
        if value.format=='jpg':
            add('透明背景色', value.background)
        if value.target_bytes:
            add('允许自动缩小', '是' if value.auto_resize else '否')
        if value.animation!='preserve':
            add('动图选帧', '首帧' if value.animation=='first' else f'第 {value.frame_index+1} 帧')
    add('原始元数据', '保留' if value.metadata else '不复制')
    return items


class ElidedLabel(QLabel):
    def __init__(self):
        super().__init__();self.setTextFormat(Qt.PlainText);self.full_text='';self.setMinimumWidth(0);self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
    def setText(self,text):
        self.full_text=text;self.setToolTip(text);self.update_elision()
    def update_elision(self):super().setText(self.fontMetrics().elidedText(self.full_text,Qt.ElideMiddle,max(20,self.contentsRect().width())))
    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange,QEvent.StyleChange):self.setMinimumHeight(self.fontMetrics().height()+2);self.update_elision()
    def resizeEvent(self,event):super().resizeEvent(event);self.update_elision()

class TaskDetails(QFrame):
    def __init__(self):
        super().__init__();self.setObjectName('taskSummaryCard');self.dialog=None;self.full_text=''
        self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Minimum)
        layout=QVBoxLayout(self);layout.setContentsMargins(12,8,12,8);layout.setSpacing(5)
        layout.setSizeConstraint(QLayout.SetMinimumSize)
        top=QHBoxLayout();self.title=ElidedLabel();top.addWidget(self.title,1)
        self.preview=QPushButton('预览')
        self.preview.setObjectName('compactAction')
        self.preview.setToolTip('快速预览，完成后可对照结果（空格）')
        top.addWidget(self.preview)
        self.more=more=QPushButton('详情')
        more.setObjectName('compactAction')
        more.setToolTip('查看完整详情')
        more.setAccessibleName('查看完整详情')
        more.clicked.connect(self.open_details)
        top.addWidget(more)
        layout.addLayout(top)
        self.original=ElidedLabel();self.output=ElidedLabel();layout.addWidget(self.original);layout.addWidget(self.output)
    def setText(self,text):
        self.full_text=text;lines=text.splitlines();self.title.setText(lines[0] if lines else '')
        self.original.setText('原始素材  ·  '+(lines[1] if len(lines)>1 else '未知'))
        summary = lines[:lines.index('')] if '' in lines else lines
        outputs=[line for line in summary[2:] if line.startswith(('输出：','视频：','已导出：','整组体积上限 ','体积上限 ','预计体积约 '))]
        outputs=[line.removeprefix('输出：') for line in outputs]
        if outputs and outputs[-1].startswith('已导出：'):
            outputs = outputs[-1:] + outputs[:-1]
        self.output.setText('本次输出  ·  '+('  /  '.join(outputs) if outputs else '未读取' if len(lines)>1 else '读取中'))
        if self.dialog:self.browser.setPlainText(text)
        self.updateGeometry()
    def text(self):return self.full_text
    def open_details(self):
        if self.dialog:self.dialog.showNormal() if self.dialog.isMinimized() else self.dialog.show();self.dialog.raise_();self.dialog.activateWindow();return
        dialog=QDialog(self.window(),Qt.Window|Qt.WindowMaximizeButtonHint|Qt.WindowCloseButtonHint);self.dialog=dialog
        dialog.setWindowTitle('任务完整详情');dialog.setAttribute(Qt.WA_DeleteOnClose)
        layout=QVBoxLayout(dialog)
        self.browser=QTextBrowser()
        self.browser.setPlainText(self.full_text)
        layout.addWidget(self.browser)
        bar=QHBoxLayout()
        copy=QPushButton('复制详情')
        copy.setToolTip('复制完整内容，包含文件路径')
        def copy_details():
            from PySide6.QtWidgets import QApplication
            from PySide6.QtCore import QTimer
            QApplication.clipboard().setText(self.browser.toPlainText())
            copy.setText('已复制')
            QTimer.singleShot(1300, copy, lambda:copy.setText('复制详情'))
        copy.clicked.connect(copy_details)
        bar.addWidget(copy)
        bar.addStretch()
        close=QPushButton('完成')
        close.clicked.connect(dialog.close)
        bar.addWidget(close)
        layout.addLayout(bar)
        dialog.finished.connect(lambda:self.release_dialog())
        available=self.screen().availableGeometry();dialog.resize(min(840,available.width()-40),min(650,available.height()-60));dialog.show()
    def release_dialog(self):self.dialog=None
