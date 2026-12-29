"""Named output settings: never store files, destinations or mutable task state."""
from dataclasses import asdict
from math import isfinite

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog,QLabel,QLineEdit,QPushButton,QVBoxLayout,QHBoxLayout,
                               QComboBox,QPlainTextEdit,QMessageBox)
from .models import VideoOptions, ImageOptions, LiveOptions,human_size
from .options import select

TYPES={'video':VideoOptions,'image':ImageOptions,'live':LiveOptions}
LABELS={'video':'视频','image':'图片','live':'Live Photo'}
NAMES={'high':'高清','balanced':'均衡','small':'体积优先'}
LIVE={'both':'照片＋视频','video':'仅视频','image':'仅照片','animation':'动图','preserve':'保留 Live'}


def well_formed(obj,template):
    if isinstance(template,dict):
        return (isinstance(obj,dict) and set(obj)==set(template)
                and all(well_formed(obj[k],v) for k,v in template.items()))
    if type(template) in (int,float):
        return type(obj) in (int,float) and abs(obj)<2**53 and isfinite(obj)
    return type(obj) is type(template) and (not isinstance(obj,str) or len(obj)<=80)


def clean_profiles(data):
    if not isinstance(data,dict):
        return {}
    result={}
    for name,settings in data.items():
        if not (isinstance(name,str) and name.strip() and name.isprintable() and len(name)<=40
                and isinstance(settings,dict) and settings):
            continue
        if all(kind in TYPES and isinstance(saved,dict) and set(saved)=={'preset','params'}
               and saved.get('preset') in tuple(NAMES) and well_formed(saved.get('params'),asdict(TYPES[kind]()))
               for kind,saved in settings.items()):
            result[name]=settings
    return result


def capture(window,kinds):
    return {kind:{'preset':panel.presets.currentData(),'params':asdict(panel.snapshot())}
            for kind,panel in window.panels.items() if kind in kinds}


def describe(settings):
    result=[]
    for kind,item in settings.items():
        value=item['params']
        details=[LABELS[kind],NAMES[item['preset']]]
        if kind=='live':
            mode=value['mode']
            details.append(LIVE.get(mode,mode))
        details.append(value['format'].upper())
        if kind=='live' and value['mode']=='both':
            details.append('原始 MOV' if value['video_copy'] else value['video']['format'].upper()+' 转码')
        if kind=='video':
            if value['remux']:
                details.append('直接封装')
            else:
                details.append(value['codec'].upper())
                if value['mode']=='bitrate':
                    details.append(str(value['bitrate'])+' kbps')
                if value['mode']=='quality':
                    details.append('质量 '+str(value['quality']))
        if kind=='image' and value['format'] in ('jpg','webp','heic','avif'):
            details.append('质量 '+str(value['quality']))
        if value['target_bytes']:
            details.append('上限 '+human_size(value['target_bytes']))
        if kind!='live':
            res=value['resolution_preset']
            if res=='custom':
                res=f"{value['width'] or '自动'} × {value['height'] or '自动'}"
            if res!='original':
                details.append(res)
        result.append('  ·  '.join(details))
    return '\n'.join(result)


def restore(window,settings):
    if not window.can_import() or window.inspectors:
        raise ValueError('请等待当前任务结束，再使用方案。')
    before=capture(window,settings)
    prior_memory=dict(window.panels['live'].format_memory)
    def load(items):
        for k,s in items.items():
            panel=window.panels[k]
            select(panel.presets,s['preset'])
            panel.restore(s['params'])
            panel.refresh_summary()
    window._loading_profile=True
    try:
        load(settings)
        actual=capture(window,settings)
        for kind,saved in settings.items():
            if actual[kind]!=saved:
                raise ValueError('本机无法完整应用该方案。请检查可用编码器、格式及参数范围，原设置已恢复。')
    except Exception:
        load(before)
        window.panels['live'].format_memory=prior_memory
        raise
    finally:
        window._loading_profile=False
        window.parameter_store.capture()
        window.simple_page.form.sync()
        for kind in settings:
            window.update_formats(kind)


class ProfileDialog(QDialog):
    def __init__(self,host,kinds):
        super().__init__(host,Qt.Dialog|Qt.WindowCloseButtonHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.host=host
        self.kinds=tuple(k for k in TYPES if k in kinds)
        self.setWindowTitle('常用方案 · 小白媒体工坊')
        root=QVBoxLayout(self)
        root.setSpacing(9)
        root.setContentsMargins(16,14,16,14)
        title=QLabel('常用方案   /   '+'、'.join(LABELS[k] for k in self.kinds))
        title.setObjectName('sectionTitle')
        title.setWordWrap(True)
        root.addWidget(title)
        self.listing=QComboBox()
        self.listing.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.listing.setAccessibleName('选择本次使用的方案')
        self.listing.currentIndexChanged.connect(self.changed)
        root.addWidget(self.listing)
        self.detail=QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setAccessibleName('方案中的参数')
        self.detail.setMinimumHeight(54)
        self.detail.setTabChangesFocus(True)
        root.addWidget(self.detail,1)
        entry=QHBoxLayout()
        self.name=QLineEdit()
        self.name.setMaxLength(40)
        self.name.setPlaceholderText('为当前设置命名')
        self.name.returnPressed.connect(self.save_current)
        self.save_button=QPushButton('保存当前')
        self.save_button.clicked.connect(self.save_current)
        entry.addWidget(self.name,1)
        entry.addWidget(self.save_button)
        root.addLayout(entry)
        self.message=QLabel()
        self.message.setTextFormat(Qt.PlainText)
        self.message.setWordWrap(True)
        self.message.setObjectName('muted')
        root.addWidget(self.message)
        buttons=QHBoxLayout()
        self.remove_button=QPushButton('删除方案')
        self.remove_button.clicked.connect(self.delete_current)
        self.use=QPushButton('应用方案')
        self.use.setObjectName('primary')
        self.use.clicked.connect(self.apply_current)
        close=QPushButton('关闭')
        close.clicked.connect(self.reject)
        buttons.addWidget(self.remove_button)
        buttons.addStretch()
        buttons.addWidget(close)
        buttons.addWidget(self.use)
        root.addLayout(buttons)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        self.populate()
        host.motion.watch_buttons(self)
        area=host.screen().availableGeometry()
        self.resize(min(610,area.width()-40),min(455,area.height()-50))

    def populate(self,preferred=''):
        self.listing.blockSignals(True)
        self.listing.clear()
        self.listing.addItem('当前参数','')
        for name,s in self.host.profiles.items():
            if any(k in self.kinds for k in s):
                self.listing.addItem(name,name)
        self.listing.setCurrentIndex(max(0,self.listing.findData(preferred)))
        self.listing.blockSignals(False)
        self.changed()

    def chosen(self):
        saved=self.host.profiles.get(self.listing.currentData(),{})
        return {k:v for k,v in saved.items() if k in self.kinds}

    def changed(self,*_):
        selected=self.chosen()
        self.detail.setPlainText(describe(selected or capture(self.host,self.kinds)))
        self.remove_button.setEnabled(bool(selected))
        self.use.setEnabled(bool(selected))
        self.listing.setToolTip(self.listing.currentText())
        self.message.setText('兼容启动时，方案仅在本次运行中有效。' if self.host.safe_mode else
                             '只影响本页对应的素材类型，保存位置和其他参数不变。')

    def persist(self,values):
        old=self.host.profiles
        self.host.profiles=values
        if self.host.save_settings():
            return True
        self.host.profiles=old
        self.message.setText('方案保存失败，请检查配置目录的写入权限。')
        return False

    def save_current(self):
        if not self.host.can_import() or self.host.inspectors:
            self.message.setText('任务正在进行，请稍后保存。')
            return
        name=self.name.text().strip()
        if not name or not name.isprintable() or name=='当前参数':
            self.message.setText('请给方案起个简短、容易辨认的名字。')
            self.name.setFocus()
            return
        current=self.host.profiles
        key=next((k for k in current if k.casefold()==name.casefold()),name)
        if key in current and QMessageBox.question(self,'更新方案','用当前参数更新同名方案中对应的素材类型？',
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return
        fresh={**current.get(key,{}),**capture(self.host,self.kinds)}
        if self.persist({**current,key:fresh}):
            self.name.clear()
            self.populate(key)
            self.message.setText('已临时保存，退出后不保留。' if self.host.safe_mode else '已保存。下次可直接选用这套参数。')

    def delete_current(self):
        name=self.listing.currentData()
        if not name or QMessageBox.question(self,'删除方案','删除这套方案中的全部素材类型？已导出的文件会保留。',
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return
        if self.persist({k:v for k,v in self.host.profiles.items() if k!=name}):
            self.populate()

    def apply_current(self):
        settings=self.chosen()
        if not settings:
            return
        try:
            restore(self.host,settings)
        except (TypeError,ValueError,AttributeError,OverflowError,KeyError) as exc:
            self.message.setText(str(exc))
            return
        name=self.listing.currentData()
        self.host.import_status('已应用方案 · '+name)
        self.accept()
