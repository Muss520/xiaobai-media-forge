"""A small request form and a genuinely separate simple workspace."""
from PySide6.QtCore import Qt, Signal, QSignalBlocker, QPoint, QTimer, QEvent
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QGridLayout, QCheckBox, QLineEdit, QScrollArea, QDialog, QToolButton, QSizePolicy, QStackedWidget)
from .options import combo, byte_value, select, spin, OptionalNumber, UnitValue, VideoPanel, ImagePanel, LivePanel
from .workflow import ParameterStore, job_kind
from .models import human_size
from .formats import ANIMATED_FORMATS
from .resolution import RESOLUTIONS
from .output_summary import source_lines, output_lines


class QuickFields(QGridLayout):
    """Keep the same controls, focus and data as the available width changes."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setContentsMargins(0, 0, 0, 0)
        self.setHorizontalSpacing(10)
        self.setVerticalSpacing(9)
        self.labels = {}
        self.plan = None
        self.setColumnStretch(1, 1)

    def addRow(self, name, field=None):
        row = len(self.labels)
        if field is None:
            self.labels[name] = None
            self.addWidget(name, row, 0, 1, 2)
            return
        label = QLabel(name)
        label.setBuddy(field)
        label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.labels[field] = label
        self.addWidget(label, row, 0)
        self.addWidget(field, row, 1)

    def labelForField(self, field):
        return self.labels[field]

    def setRowVisible(self, field, visible):
        label = self.labels[field]
        changed = field.isHidden() == visible
        if label is not None:
            label.setVisible(visible)
        field.setVisible(visible)
        if changed:
            self.arrange()

    def arrange(self):
        parent = self.parentWidget()
        if not parent or not self.labels:
            return
        fields = [(label, field) for field, label in self.labels.items()
                  if not field.isHidden() and label is not None]
        captions = [field for field, label in self.labels.items() if label is None]
        fm = parent.fontMetrics()
        label_width = max((fm.horizontalAdvance(label.text()) for label, _ in fields), default=0)
        value_width = max(194, fm.horizontalAdvance('保持原尺寸 / 自动') + 53)
        span = label_width + value_width + 12
        width = parent.contentsRect().width()
        columns = 2 if width >= max(644, 2 * span + 38) and len(fields) > 1 else 1
        stack = width < span
        plan = columns, stack, tuple(field for _, field in fields)
        if self.plan == plan:
            return
        self.plan = plan
        # Keep widgets parented throughout reflow. A hidden Live field must
        # never reserve a blank row or change keyboard focus on another field.
        while self.count():
            self.takeAt(0)
        self.setColumnMinimumWidth(2, 8 if columns == 2 else 0)
        self.setColumnStretch(1, int(not stack))
        self.setColumnStretch(4, int(columns == 2))
        self.setColumnStretch(0, int(stack))
        for i, (label, field) in enumerate(fields):
            row, column = divmod(i, columns)
            if stack:
                self.addWidget(label, row * 2, 0)
                self.addWidget(field, row * 2 + 1, 0)
            else:
                self.addWidget(label, row, column * 3)
                self.addWidget(field, row, column * 3 + 1)
        last = (len(fields) + columns - 1) // columns * (2 if stack else 1)
        for i, caption in enumerate(captions):
            self.addWidget(caption, last + i, 0, 1, 1 if stack else 2 if columns == 1 else 5)
        parent.updateGeometry()


class QuickSection(QWidget):
    def __init__(self):
        super().__init__()
        self.fields = QuickFields(self)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fields.arrange()

    def showEvent(self, event):
        super().showEvent(event)
        self.fields.arrange()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.FontChange and hasattr(self, 'fields'):
            self.fields.arrange()


class QuickForm(QWidget):
    def __init__(self, store=None, parent=None):
        super().__init__(parent)
        self.owned_panels = None
        if store is None:
            self.owned_panels = {'video': VideoPanel(), 'image': ImagePanel(), 'live': LivePanel()}
            for panel in self.owned_panels.values():
                panel.setParent(self)
                panel.hide()
            store = ParameterStore(self.owned_panels, self)
        self.store = store
        self.media_jobs = []
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(10)
        self.layout.setAlignment(Qt.AlignTop)
        self.rows = {}
        self.kinds = set()
        self.advanced_controls={}
        self.advanced_bodies={}
        self.resolution_controls={}
        self.section_heads = {}
        for kind, label in [('video','视频'),('image','图片'),('live','Live Photo')]:
            section = QuickSection()
            form = section.fields
            mode = combo([('照片＋视频','both'),('保留 Live','preserve'),('静态照片','image'),('普通视频','video'),('动图','animation')]) if kind == 'live' else None
            fmt = combo([])
            preset = combo([('均衡 · 推荐','balanced'),('高清','high'),('体积优先','small')])
            target = byte_value()
            target.hide()
            if mode:
                form.addRow('导出方式', mode)
                mode.currentIndexChanged.connect(lambda index, k=kind, w=mode: self.store.edit(k, 'mode', w.currentData()) if w.currentData() is not None else None)
                from .formats import VIDEO_FORMATS
                self.live_video_output=combo([('原始 MOV · 不转码','original_mov')]+[(f.upper()+(' · 转码' if f=='mov' else ''),f) for f in VIDEO_FORMATS])
                form.addRow('压缩预设', preset)
                form.addRow('照片格式', fmt)
                form.addRow('视频格式', self.live_video_output)
                self.live_video_output.currentIndexChanged.connect(lambda:self.store.edit('live','video_output',self.live_video_output.currentData()))
            else:
                form.addRow(label + '格式', fmt)
                form.addRow('压缩预设', preset)

            custom = QLabel()
            custom.setWordWrap(True)
            custom.setObjectName('muted')
            reset = QPushButton('恢复预设')
            reset.clicked.connect(lambda checked=False, k=kind: self.store.edit(k,'presets',self.store.panels[k].presets.currentData()))
            summary_box=QWidget()
            summary_layout=QHBoxLayout(summary_box); summary_layout.setContentsMargins(0,6,0,6)
            summary_layout.addWidget(custom,1); summary_layout.addWidget(reset,0,Qt.AlignTop)
            reset.setObjectName('compactAction')
            form.addRow(summary_box)
            self.rows[kind] = (section, form, fmt, preset, target, mode, custom, reset)
            fmt.currentIndexChanged.connect(lambda index, k=kind, w=fmt: self.store.edit(k,'format',w.currentData()) if w.currentData() is not None else None)
            preset.currentIndexChanged.connect(lambda index, k=kind, w=preset: self.store.edit(k,'presets',w.currentData()))
            target.number.valueChanged.connect(lambda value, k=kind, w=target: self.store.edit(k,'target_bytes',w.value()))
            target.unit.currentIndexChanged.connect(lambda index, k=kind, w=target: self.store.edit(k,'target_bytes',w.value()))
            heading, detail_heading = QLabel(), QLabel()
            for title in (heading, detail_heading):
                title.setObjectName('mediaGroupTitle')
                title.hide()
            self.section_heads[kind] = heading, detail_heading, label
            self.layout.addWidget(heading)
            self.layout.addWidget(section)
            section.hide()
            advanced = QuickSection()
            advanced_form = advanced.fields
            advanced_form.setContentsMargins(0,6,0,6)
            advanced_form.addRow('体积上限',target)
            advanced_form.labelForField(target).hide()
            fields=[('width','最大宽度',spin(0,16384,0)),('height','最大高度',spin(0,16384,0)),('quality','质量',spin(0,100 if kind!='video' else 63,85 if kind!='video' else 23))]
            if kind=='live':
                fields=[('image.'+name,label,widget) for name,label,widget in fields]
                animation_rate=OptionalNumber()
                animation_rate.setRange(0,30)
                animation_rate.setDecimals(2)
                animation_rate.setSpecialValueText('跟随原片，最高 30 fps')
                fields.append(('animation_fps','动图帧率',animation_rate))
                fields += [('video.width','视频最大宽度',spin(0,16384,0)),('video.height','视频最大高度',spin(0,16384,0))]
            if kind in {'video','live'}:
                prefix='video.' if kind=='live' else ''
                fps=OptionalNumber(); fps.setRange(0,240); fps.setDecimals(3); fps.setSpecialValueText('保持原帧率')
                fields += [(prefix+'mode','视频控制',combo([('质量优先','quality'),('平均码率','bitrate'),('目标体积','size')])),
                           (prefix+'bitrate','视频码率',UnitValue([('kbps',1),('Mbps',1000)],2500)),(prefix+'fps','视频帧率',fps)]
                if kind=='live':fields.append(('video.quality','视频质量',spin(0,63,23)))
            resolution_fields=[('image.resolution','照片分辨率'),('video.resolution','视频分辨率')] if kind=='live' else [('resolution','分辨率')]
            for name,label in reversed(resolution_fields):
                control=combo(RESOLUTIONS); fields.insert(0,(name,label,control))
                self.resolution_controls[kind,name]=control
            for name,label,widget in fields:
                if name.endswith(('width','height')):widget.setSpecialValueText('保持原尺寸 / 自动')
                self.advanced_controls[kind,name]=widget
                advanced_form.addRow(label,widget)
                if isinstance(widget,UnitValue):
                    widget.number.valueChanged.connect(lambda v,k=kind,n=name,w=widget:self.store.edit(k,n,w.value()))
                    widget.unit.currentIndexChanged.connect(lambda v,k=kind,n=name,w=widget:self.store.edit(k,n,w.value()))
                elif hasattr(widget,'currentData'):
                    widget.currentIndexChanged.connect(lambda v,k=kind,n=name,w=widget:self.store.edit(k,n,w.currentData()) if w.currentData() is not None else None)
                elif isinstance(widget,QCheckBox):
                    widget.toggled.connect(lambda v,k=kind,n=name:self.store.edit(k,n,v))
                else:
                    widget.valueChanged.connect(lambda v,k=kind,n=name:self.store.edit(k,n,v))
            self.advanced_bodies[kind]=advanced
            advanced.hide()
        self.more = QToolButton()
        self.more.setText('＋ 高级选项')
        self.more.setCheckable(True)
        self.more.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.more.setObjectName('advancedToggle')
        self.more.toggled.connect(self.show_targets)
        self.layout.addWidget(self.more)
        for kind, body in self.advanced_bodies.items():
            self.layout.addWidget(self.section_heads[kind][1])
            self.layout.addWidget(body)
        from PySide6.QtWidgets import QComboBox
        self.preview_pick = QComboBox()
        self.preview_pick.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.preview_pick.setMinimumContentsLength(12)
        self.preview_pick.setAccessibleName('查看单个文件的原始信息和输出设置')
        self.preview_pick.currentIndexChanged.connect(self.refresh_source_info)
        self.preview_pick.hide()
        self.layout.addWidget(self.preview_pick)
        self.source_info=QLabel()
        self.source_info.setTextFormat(Qt.PlainText)
        self.source_info.setWordWrap(True)
        self.source_info.setObjectName('taskDetails')
        self.source_info.hide()
        self.layout.addWidget(self.source_info)
        self.first_frame = QCheckBox('动图转静态图片：只保留首帧')
        self.first_frame.toggled.connect(lambda checked: self.store.edit('image','animation','first' if checked else 'preserve'))
        self.first_frame.hide()
        self.layout.addWidget(self.first_frame)
        self.store.changed.connect(self.sync)
        self.sync()

    def follow_expansion(self, scroll, motion):
        """Reveal a useful amount of the expanded form, keeping the toggle visible."""
        bar = scroll.verticalScrollBar()
        timer = QTimer(self, singleShot=True, interval=0)

        def cancel(*_):
            timer.stop()
            motion.cancel_target(bar)

        def reveal():
            if not self.isVisible() or not self.more.isChecked():
                return
            viewport = scroll.viewport()
            top = self.more.mapTo(viewport, QPoint()).y()
            # Leave the current position alone when several rows are already visible.
            space = min(viewport.height() - self.more.height() - 4,
                        3 * (self.fontMetrics().height() + 24) + 32)
            delta = min(top - 4, top + self.more.height() + space - viewport.height())
            goal = min(bar.maximum(), bar.value() + delta)
            if goal > bar.value():
                motion.animate(bar, b'value', goal)

        def toggle(shown):
            cancel()
            if shown:
                timer.start()

        timer.timeout.connect(reveal)
        self.more.clicked.connect(toggle)
        bar.sliderPressed.connect(cancel)
        bar.actionTriggered.connect(cancel)
        bar.destroyed.connect(lambda *_: motion.cancel_target(bar))

    def sync(self, *args):
        for kind, row in self.rows.items():
            section, form, fmt, preset, target, mode, custom, reset = row
            panel = self.store.panels[kind]
            guards = [QSignalBlocker(w) for w in (fmt,preset,target.number,target.unit) + ((mode,) if mode else ())]
            fmt.clear()
            for index in range(panel.format.count()):
                fmt.addItem(panel.format.itemText(index), panel.format.itemData(index))
            select(fmt, panel.format.currentData())
            select(preset, panel.presets.currentData())
            target.setValue(panel.target_bytes.value())
            if mode:
                select(mode, panel.mode.currentData())
                form.labelForField(fmt).setText('Live 封装' if panel.mode.currentData()=='preserve' else '视频格式' if panel.mode.currentData()=='video' else '动图格式' if panel.mode.currentData()=='animation' else '照片格式')
                video_guard=QSignalBlocker(self.live_video_output)
                select(self.live_video_output,panel.video_output.currentData())
                form.setRowVisible(self.live_video_output,panel.mode.currentData()=='both')
                del video_guard
            panel.refresh_summary()
            summary = panel.custom_summary.text().partition('\n')[2].replace('\n', ' · ')
            limit=panel.target_bytes.value()
            parts = []
            if panel.is_custom:
                parts.append('自定义已生效 · ' + summary[:100] + ('…' if len(summary)>100 else ''))
            if limit:
                group = mode and panel.mode.currentData() in {'both','preserve'}
                parts.append(('整组体积上限 ' if group else '体积上限 ') + human_size(limit))
            custom.setText('    /    '.join(parts))
            custom.setToolTip(summary)
            custom.setVisible(panel.is_custom or bool(limit))
            reset.setVisible(panel.is_custom)
            form.setRowVisible(custom.parentWidget(),panel.is_custom or bool(limit))
            del guards
        for (kind,name),widget in self.advanced_controls.items():
            panel=self.store.panels[kind]
            parts=name.split('.')
            owner=getattr(panel,parts[0]+'_panel') if len(parts)>1 else panel
            source=getattr(owner,parts[-1])
            guards=[QSignalBlocker(widget)]
            if isinstance(widget,UnitValue):
                guards += [QSignalBlocker(widget.number),QSignalBlocker(widget.unit)]
                widget.setValue(source.value())
            elif hasattr(widget,'currentData'):select(widget,source.currentData())
            elif isinstance(widget,QCheckBox):widget.setChecked(source.isChecked())
            else:widget.setValue(source.value())
            widget.setEnabled(source.isEnabled())
            if kind=='live':
                live_mode=panel.mode.currentData()
                visible=(name=='animation_fps' and live_mode=='animation') or (name.startswith('video.') and live_mode in {'video','both'}) or (name.startswith('image.') and live_mode!='video')
                self.advanced_bodies[kind].layout().setRowVisible(widget,visible)
                if name.startswith('video.'):widget.setEnabled(source.isEnabled() and (live_mode!='both' or not panel.video_copy.isChecked()))
                if name.startswith('video.'):
                    widget.setToolTip('请先将视频格式从原始 MOV 改为转码格式。' if live_mode=='both' and panel.video_copy.isChecked() else source.toolTip())
                if name=='image.resolution':
                    self.advanced_bodies[kind].layout().labelForField(widget).setText('动图分辨率' if live_mode=='animation' else '照片分辨率')
            del guards
        self.refresh_source_info()
        value = self.store.values['image']
        needs_frame = any(job_kind(j)=='image' and j.info and j.info.frames>1 for j in self.media_jobs) and value.format not in ANIMATED_FORMATS
        self.first_frame.setVisible(needs_frame)
        guard = QSignalBlocker(self.first_frame)
        self.first_frame.setChecked(value.animation == 'first')
        del guard

    def set_jobs(self, jobs):
        self.media_jobs = jobs
        with QSignalBlocker(self.preview_pick):
            key = self.preview_pick.currentData()
            self.preview_pick.clear()
            for index, job in enumerate(jobs,1):
                self.preview_pick.addItem(f'{index} / {len(jobs)}    {job.path.name}',job.id)
            if jobs:
                self.preview_pick.setCurrentIndex(max(0, self.preview_pick.findData(key)))
        self.preview_pick.setVisible(self.more.isChecked() and len(jobs)>1)
        self.source_info.setVisible(self.more.isChecked() and bool(jobs))
        from collections import Counter
        counts = Counter(job_kind(job) for job in jobs)
        for kind, (title, detail, label) in self.section_heads.items():
            title.setText(f'{label}    /    {counts[kind]} 项')
            detail.setText(f'{label}    /    高级选项')
        self.set_kinds(set(counts))
        self.sync()

    def set_kinds(self, kinds):
        self.kinds = set(kinds)
        for kind, row in self.rows.items():
            visible = kind in self.kinds and len(self.kinds) > 1
            self.section_heads[kind][0].setVisible(visible)
            self.section_heads[kind][1].setVisible(visible and self.more.isChecked())
            row[0].setVisible(kind in self.kinds)
            self.advanced_bodies[kind].setVisible(kind in self.kinds and self.more.isChecked())
        self.setVisible(bool(self.kinds))

    def show_targets(self, shown):
        self.more.setText('－ 收起高级选项' if shown else '＋ 高级选项')
        for kind, row in self.rows.items():
            self.advanced_bodies[kind].fields.setRowVisible(row[4], shown)
        for kind,body in self.advanced_bodies.items():
            body.setVisible(shown and kind in self.kinds)
            self.section_heads[kind][1].setVisible(shown and kind in self.kinds and len(self.kinds)>1)
        self.preview_pick.setVisible(shown and len(self.media_jobs)>1)
        self.source_info.setVisible(shown and bool(self.media_jobs))
        if shown:
            self.refresh_source_info()

    def refresh_source_info(self):
        index = self.preview_pick.currentIndex()
        if index < 0 or index >= len(self.media_jobs):
            self.source_info.clear()
            return
        job = self.media_jobs[index]
        self.preview_pick.setToolTip(str(job.path))
        if job.info is None:
            self.source_info.setText(job.error or '正在读取素材信息…')
            return
        lines = source_lines(job.info)
        lines[0] = '原始：' + lines[0]
        lines.extend(output_lines(job.info, self.store.values[job_kind(job)]))
        self.source_info.setText('\n'.join(lines))

    def options(self):
        values = {kind: self.store.snapshot(kind) for kind in self.kinds}
        image = values.get('image')
        if image and image.format not in ANIMATED_FORMATS and image.animation == 'preserve' and any(job_kind(j)=='image' and j.info and j.info.frames>1 for j in self.media_jobs):
            self.first_frame.setFocus()
            raise ValueError('动图转静态图片需要确认只保留首帧，或选择 GIF / WebP / APNG。')
        return values


class QuickDialog(QDialog):
    confirmed = Signal(object)

    def __init__(self, jobs, preferences, parent=None):
        super().__init__(parent, Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setWindowTitle('小白收到文件啦')
        self.setAttribute(Qt.WA_DeleteOnClose)
        from .feed_selection import FeedSelection
        from .task_details import ElidedLabel
        self.received = tuple(jobs)
        self.jobs = list(jobs)
        shell = QVBoxLayout(self)
        self.pages = QStackedWidget()
        shell.addWidget(self.pages)
        card = QWidget()
        self.pages.addWidget(card)
        self.selection = FeedSelection(self.received)
        self.pages.addWidget(self.selection)
        self.selection.accepted.connect(self.apply_selection)
        self.selection.cancelled.connect(self.cancel_selection)
        outer = QVBoxLayout(card)
        outer.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.title = QLabel()
        self.title.setObjectName('sectionTitle')
        self.title.setWordWrap(True)
        row.addWidget(self.title, 1)
        self.review = QPushButton('核对文件')
        self.review.setAutoDefault(False)
        self.review.setToolTip('查看清单，勾选需要转换的文件')
        self.review.clicked.connect(self.open_selection)
        row.addWidget(self.review)
        outer.addLayout(row)
        self.summary = ElidedLabel()
        self.summary.setTextFormat(Qt.PlainText)
        self.summary.setObjectName('muted')
        outer.addWidget(self.summary)
        body = QWidget()
        layout = QVBoxLayout(body)
        self.form = QuickForm()
        for kind, panel in self.form.store.panels.items():
            values = preferences.get(kind,{})
            if kind == 'live':
                self.form.store.edit(kind,'mode',values.get('mode','both'))
                self.form.store.edit(kind,'video_output',values.get('video_format','original_mov'))
            self.form.store.edit(kind,'format',values.get('format',{'video':'mp4','image':'jpg','live':'png'}[kind]))
            self.form.store.edit(kind,'presets',values.get('preset','balanced'))
        layout.setContentsMargins(2, 4, 12, 6)
        self.form.set_jobs(self.jobs)
        layout.addWidget(self.form)
        self.hint = QLabel()
        self.hint.setTextFormat(Qt.PlainText)
        self.hint.setWordWrap(True)
        self.hint.setObjectName('muted')
        layout.addWidget(self.hint)
        self.set_prefix('转换结果')
        self.name = QLineEdit()
        self.name.setPlaceholderText('自定义结果文件夹名称（可留空）')
        layout.addWidget(self.name)
        self.error = QLabel()
        self.error.setObjectName('inlineError')
        self.error.setWordWrap(True)
        self.error.setTextFormat(Qt.PlainText)
        self.error.hide()
        self.scroll = scroll = QScrollArea()
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        outer.addWidget(scroll,1)
        outer.addWidget(self.error)
        self.confirm = QPushButton('开始转换')
        self.confirm.setAutoDefault(False)
        self.confirm.setObjectName('primary')
        self.confirm.clicked.connect(self.submit)
        outer.addWidget(self.confirm)
        self.refresh_header()
        self.setMinimumWidth(350)
        self.resize(min(460,self.screen().availableGeometry().width()-24), min(500+128*(len(self.form.kinds)-1),self.screen().availableGeometry().height()-60))

    def set_prefix(self, prefix):
        self.folder_prefix = prefix
        self.hint.setText(f'按原目录分别保存到「{prefix}_日期时间」，保留原件。')

    def refresh_header(self):
        count = len(self.jobs)
        size = sum(j.info.size for j in self.jobs if j.info)
        total = len(self.received)
        self.title.setText('小白收到了' if total == 1 else f'已选 {count} / {total} 项')
        self.review.setVisible(total > 1)
        if count:
            name = self.jobs[0].path.name
            self.summary.setText((human_size(size) + '    ·    ' if size else '') + name + (' 等' if count > 1 else ''))
            self.summary.setToolTip(str(self.jobs[0].path))
        else:
            self.summary.setText('未找到可处理的文件')
        self.confirm.setText(f'开始转换  ·  {count} 项')
        self.confirm.setEnabled(count > 0)

    def open_selection(self):
        self.pages.setCurrentWidget(self.selection)
        self.selection.prepare(self.jobs)

    def apply_selection(self, jobs):
        self.jobs = jobs
        self.form.set_jobs(self.jobs)
        self.refresh_header()
        self.error.hide()
        self.cancel_selection()
        self.scroll.verticalScrollBar().setValue(0)

    def cancel_selection(self):
        self.pages.setCurrentIndex(0)
        self.review.setFocus()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self.pages.currentIndex() == 1:
            self.cancel_selection()
            event.accept()
        else:
            super().keyPressEvent(event)

    def submit(self):
        from .workflow import make_request
        if not self.jobs or not self.confirm.isEnabled() or self.pages.currentIndex() != 0:
            return
        try:
            request = make_request(self.jobs,self.form.options(),self.name.text().strip(),origin='pet',prefix=getattr(self,'folder_prefix','转换结果'))
            self.confirm.setEnabled(False)
            self.confirmed.emit(request)
            self.close()
        except Exception as error:
            self.error.setText(str(error))
            self.error.show()
            if self.name.text().strip():
                self.scroll.ensureWidgetVisible(self.name)
                self.name.setFocus()
