"""Explicit, per-source copy plans for batch privacy cleanup and metadata edits."""
from dataclasses import replace
import json
import re

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import (QDialog, QComboBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout, QMessageBox, QLineEdit, QWidget, QGridLayout, QScrollArea)
from .models import Job
from .metadata import MetadataOptions, validate_edit, can_edit
from .metadata_fields import resolve_field
from .workflow import job_kind, make_request


def options_for(page, job):
    return MetadataOptions(
        page.clear_states.get(job.id,False),
        tuple((i,key,value) for (i,key),value in page.edits.get(job.id,{}).items()),
        tuple((i,key,value,strategy) for (i,key,strategy),value in page.supplements.get(job.id,{}).items()))


def changed(options):
    return bool(options.clear or options.edits or options.supplements)


SHARED_FIELDS = {'author':'作者', 'copyright':'版权', 'description':'说明', 'keywords':'关键词'}


def shared_options(page, job, fields):
    """Choose a destination for each field and component, before confirmation."""
    values = {k: v.strip() for k,v in fields.items() if k in SHARED_FIELDS and v.strip()}
    if not values:
        raise ValueError('请至少填写一个字段。留空的字段保持原值。')
    records = page.records.get(job.id, [])
    paired = job.inputs or job.path.suffix.lower() == '.livp'
    if len(records) != (2 if paired else 1):
        raise ValueError(f'{job.path.name} 的组件未读全，请重新添加。')
    edits, extras = [], []
    for index,record in enumerate(records):
        if job.inputs:
            extension = job.inputs[index].suffix
        elif paired:
            extension = '.' + (str(record.get('File:FileTypeExtension','')) or ('mov' if index else 'jpg'))
        else:
            extension = job.path.suffix
        for field,value in values.items():
            target = resolve_field(field, record, extension)
            if target.strategy=='native' and not can_edit(target.tag,page.catalog):
                target = resolve_field(field, record, extension, True)
            if not can_edit(target.tag,page.catalog):
                raise ValueError(f'{job.path.name} 无法安全写入{target.label}。请取消勾选此文件或清空这个字段。')
            if field=='keywords':
                words=list(dict.fromkeys(part.strip() for part in re.split('[，,、;；]',value) if part.strip()))
                if not words:
                    raise ValueError('请输入关键词，可用逗号分隔。')
                value=json.dumps(words,ensure_ascii=False)
            elif target.kind=='list':
                value=json.dumps([value],ensure_ascii=False)
            normalized=validate_edit(target.tag,value)
            if target.strategy=='native':
                edits.append((index,target.tag,normalized))
            else:
                extras.append((index,target.tag,normalized,target.strategy))
    return MetadataOptions(False,tuple(edits),tuple(extras))


def describe_writes(request):
    counts = {'原生字段':0, '内嵌 XMP':0, '独立 XMP 附件':0}
    for item in request.items:
        options=item.parameters
        if options.edits:
            counts['原生字段']+=1
        for strategy,caption in (('xmp','内嵌 XMP'),('sidecar','独立 XMP 附件')):
            if any(s==strategy for _,_,_,s in options.supplements):
                counts[caption]+=1
    return '    '.join(f'{key} {n} 份' for key,n in counts.items() if n)


def copies_request(page, originals, clear_only=False, *, fields=None):
    if not originals:
        raise ValueError('请先选择要处理的素材。')
    drafts = {key[0] for key in page.drafts}
    copies, values = [], {}
    for job in originals:
        if not clear_only and job.id in drafts:
            raise ValueError(f'{job.path.name} 还有未应用的草稿，请先处理。')
        if not page.records.get(job.id):
            raise ValueError(f'{job.path.name} 未能读取完整信息，请检查原文件。')
        if fields is not None:
            if clear_only or changed(options_for(page,job)):
                raise ValueError(f'{job.path.name} 已有修改，统一填写不会覆盖，请先单独处理。')
            value = shared_options(page, job, fields)
        else:
            value = MetadataOptions(clear=True) if clear_only else options_for(page,job)
        if len(originals)>1 and not changed(value):
            raise ValueError(f'{job.path.name} 未设置任何修改。')
        copy = Job(job.path, info=job.info, inputs=job.inputs)
        copies.append(copy)
        values[copy.id] = value
    prefix = getattr(getattr(page.window,'controller',None),'preferences',{}).get('folder_prefix','转换结果')
    base = make_request(copies, {job_kind(j): MetadataOptions() for j in copies},
                        origin='information', prefix=prefix)
    return replace(base, items=tuple(replace(item, parameters=values[item.job.id],
                                            requested_parameters=values[item.job.id]) for item in base.items))


class MetadataBatchDialog(QDialog):
    def __init__(self, page):
        super().__init__(page.surface)
        self.page = page
        self.setWindowTitle('信息模式 · 批量导出')
        self.setWindowModality(Qt.WindowModal)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.jobs = list(page.jobs)
        layout = QVBoxLayout(self)
        self.operation = QComboBox()
        self.operation.addItem('导出各自的修改版', False)
        self.operation.addItem('批量清除可移除信息', True)
        self.operation.addItem('统一填写作者与说明', 'shared')
        layout.addWidget(self.operation)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setObjectName('muted')
        layout.addWidget(self.message)
        self.field_box=QScrollArea()
        self.field_box.setWidgetResizable(True)
        self.field_box.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body=QWidget()
        grid=QGridLayout(body)
        grid.setContentsMargins(1,0,8,0)
        self.inputs={}
        for i,(key,name) in enumerate(SHARED_FIELDS.items()):
            edit=QLineEdit()
            edit.setAccessibleName(name)
            tip='可用中文或英文逗号分隔多个关键词' if key=='keywords' else '留空则保留原值'
            edit.setPlaceholderText('逗号分隔' if key=='keywords' else '可留空')
            edit.setToolTip(name+' · '+tip)
            edit.setMinimumWidth(48)
            edit.setMaxLength(2048)
            edit.setClearButtonEnabled(True)
            self.inputs[key]=edit
            label=QLabel(name)
            label.setBuddy(edit)
            col=2*(i%2)
            grid.addWidget(label,i//2,col)
            grid.addWidget(edit,i//2,col+1)
            grid.setColumnStretch(col+1,1)
        self.field_box.setWidget(body)
        self.field_box.setMinimumHeight(78)
        self.field_box.setMaximumHeight(138)
        layout.addWidget(self.field_box)
        self.files = QListWidget()
        self.files.setMinimumHeight(78)
        self.files.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.files.setTextElideMode(Qt.ElideMiddle)
        self.files.setUniformItemSizes(True)
        self.files.setAlternatingRowColors(True)
        self.files.itemChanged.connect(self.update_count)
        layout.addWidget(self.files,1)
        actions = QHBoxLayout()
        for text, check in [('全选',True),('全不选',False)]:
            button = QPushButton(text)
            button.clicked.connect(lambda _, value=check:self.select_all(value))
            actions.addWidget(button)
        actions.addStretch()
        self.export = QPushButton()
        self.export.setObjectName('primary')
        self.export.clicked.connect(self.submit)
        actions.addWidget(self.export)
        layout.addLayout(actions)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.refresh()
        screen = self.screen().availableGeometry()
        self.resize(min(660,screen.width()-60),min(510,screen.height()-60))

    def refresh(self):
        operation = self.operation.currentData()
        shared = operation == 'shared'
        clear = operation is True
        self.field_box.setVisible(shared)
        if shared:
            self.message.setText('只改副本，空白保留原值。有草稿或修改的素材跳过。Live 同时处理照片和视频。')
        elif clear:
            self.message.setText('仅清除可移除信息，保留方向和色彩。Live 导出普通照片与视频。按原目录保存副本。')
        else:
            self.message.setText('按原目录导出每份素材的修改版。跳过未修改、有草稿或无法读取的素材。')
        drafts = {key[0] for key in self.page.drafts}
        with QSignalBlocker(self.files):
            self.files.clear()
            for job in self.jobs:
                label = ''
                if not self.page.records.get(job.id):
                    label = '无法读取'
                elif not clear and job.id in drafts:
                    label = '有草稿'
                elif shared and changed(options_for(self.page,job)):
                    label = '有待修改项'
                elif operation is False and not changed(options_for(self.page, job)):
                    label = '无修改'
                action = '统一填写' if shared else '清除信息' if clear else '导出修改'
                row = QListWidgetItem(f'{label or action}   ·   {job.path.name}   /   {job.path.parent.name}')
                row.setToolTip(str(job.path))
                row.setData(Qt.AccessibleTextRole, (label or action)+' '+job.path.name)
                row.setFlags(Qt.NoItemFlags if label else Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                row.setCheckState(Qt.Unchecked if label else Qt.Checked)
                self.files.addItem(row)
        self.update_count()

    def select_all(self, check):
        with QSignalBlocker(self.files):
            for i in range(self.files.count()):
                row = self.files.item(i)
                if row.flags() & Qt.ItemIsEnabled:
                    row.setCheckState(Qt.Checked if check else Qt.Unchecked)
        self.update_count()

    def chosen(self):
        return [job for i, job in enumerate(self.jobs) if self.files.item(i).checkState()==Qt.Checked]

    def update_count(self):
        count = len(self.chosen())
        self.export.setText(f'导出 {count} 份副本')
        self.export.setEnabled(count>0)

    def submit(self):
        if not self.page.window.can_import():
            self.message.setText('当前还有任务在处理，请稍后再试。')
            return
        try:
            jobs = self.chosen()
            operation = self.operation.currentData()
            fields = None
            if operation=='shared':
                fields = {k:e.text().strip() for k,e in self.inputs.items() if e.text().strip()}
            request = copies_request(self.page, jobs, operation is True, fields=fields)
            if fields:
                confirm = QMessageBox(self)
                confirm.setTextFormat(Qt.PlainText)
                confirm.setWindowTitle('确认统一填写')
                confirm.setText(f'对 {len(jobs)} 份副本填写相同内容？')
                lines = [name+'   '+fields[key] for key,name in SHARED_FIELDS.items() if key in fields]
                confirm.setInformativeText(describe_writes(request) +
                    '\n优先写入原生字段。XMP 为补充信息，可能与原生值并存。会替换目标字段已有的值，原件保留。')
                confirm.setDetailedText('\n'.join(lines)+'\n\n'+'\n'.join(
                    item.job.path.name+'    '+', '.join([k for _,k,_ in item.parameters.edits]+
                    [k+('（附件）' if s=='sidecar' else '') for _,k,_,s in item.parameters.supplements])
                    for item in request.items))
                accept = confirm.addButton('确认导出',QMessageBox.AcceptRole)
                confirm.addButton('返回修改',QMessageBox.RejectRole)
                confirm.exec()
                if confirm.clickedButton() is not accept:
                    return
        except ValueError as error:
            self.message.setText(str(error))
            return
        self.page.run_copies(jobs, request)
        self.accept()
