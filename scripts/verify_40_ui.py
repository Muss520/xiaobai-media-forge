"""Exercise the batch workbench at Windows scale and user font settings."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from project_layout import DOCS, RUN, VERSION
from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication, QPushButton, QComboBox, QLineEdit, QAbstractSpinBox
from PySide6.QtTest import QTest
from mediaforge.controller import AppController
from mediaforge.motion import ScrollGuard
from mediaforge.models import Job, MediaInfo
from mediaforge.info_batch import MetadataBatchDialog

app = QApplication([])
app.guard = ScrollGuard(app)
app.installEventFilter(app.guard)
errors = []
def unhandled(cls, error, tb):
    errors.append(str(error))
    sys.__excepthook__(cls, error, tb)
sys.excepthook = unhandled
results = []
folder = RUN/'temp'/'qa-40-ui'
folder.mkdir(parents=True,exist_ok=True)

def settle():
    app.processEvents()
    QTest.qWait(65)


def wait_for(check):
    until=time.monotonic()+45
    while not check() and time.monotonic() < until:
        QTest.qWait(15)
        time.sleep(.002)
    assert check(), '等待窗口任务超时'


def audit(root, name, controls, minimum=0):
    settle()
    shot = f'{scale}-{point}-{name}'
    root.grab().save(str(folder / (shot+'.png')))
    seen = []
    for widget in controls:
        if not widget.isVisible():
            errors.append([shot, widget.objectName() or str(widget),'hidden'])
            continue
        label = widget.text() if isinstance(widget,QPushButton) else widget.objectName()
        pos = widget.mapTo(root,QPoint())
        if (pos.x() < 0 or pos.y() < 0 or pos.x()+widget.width()>root.width() or
                pos.y()+widget.height()>root.height()):
            errors.append([shot,label,'outside',pos.x(),pos.y(),widget.width(),widget.height(),root.width(),root.height()])
        if widget.height() < widget.fontMetrics().height() + minimum:
            errors.append([shot,label,'height',widget.height(),widget.fontMetrics().height()])
        if isinstance(widget,QPushButton) and widget.fontMetrics().horizontalAdvance(label)+8>widget.width():
            errors.append([shot,label,'width',widget.width(),widget.fontMetrics().horizontalAdvance(label)])
        seen.append(label)
    results.append({'view':name,'font':point,'width':root.width(),'height':root.height(),'controls':len(seen)})


def scroll_controls(root, scroll):
    settle()
    for w in [w for cls in (QComboBox,QAbstractSpinBox,QLineEdit) for w in root.findChildren(cls)]:
        if not w.isVisible() or w.parentWidget().__class__.__name__.endswith('SpinBox'):
            continue
        x=w.mapTo(scroll.viewport(),QPoint()).x()
        if x<0 or x+w.width()>scroll.viewport().width():
            errors.append(['options',scale,point,w.metaObject().className(),x,w.width(),scroll.viewport().width()])


with TemporaryDirectory(dir=RUN/'temp',prefix='ui40-') as temp:
    tmp = Path(temp)
    c = AppController(app,tmp/'settings.json',quit_application=False)
    c.preferences['sounds'] = False
    c.pet.hide()
    w = c.window
    w.hardware_enabled = False
    w.reduce_motion.setChecked(True)
    w.show()
    settle()
    scale = round(100*w.devicePixelRatioF())
    try:
        page = w.simple_page
        source = tmp/'图册'
        source.mkdir()
        for i in range(16):
            Image.new('RGB',(135,90),(95+i*8,95+i*8,95+i*8)).save(source/f'很长的中文文件名 · 城市光影 {i:02d}.png')
        w.add_files([source])
        wait_for(lambda:not w.inspectors)
        assert page.list.count()==16
        for kind,ext in (('video','mov'),('live','livp')):
            p = tmp/('示例.'+ext)
            sample = Job(p,info=MediaInfo(p,kind,123012,1900,1400,duration=2.2,fps=30),status='待处理')
            w.jobs[kind].append(sample)
            w.render_job(kind,sample)
        info = w.information_page
        info.jobs = [Job(j.path,info=j.info) for j in w.jobs['image'][:3]]
        for job in info.jobs:
            info.records[job.id] = [{'IFD0:Make':'Camera','IFD0:Model':'Model','IFD0:Artist':'Example'}]
            info.files.addItem(job.path.name)
            info.edits[job.id] = {(0,'IFD0:Artist'):'摄影师'}
        for point in (12,16,20):
            w.ui_preferences.update(font_points=point,navigation_width=220 if point==20 else 150)
            c.apply_appearance()
            w.set_ui_mode('simple',False)
            w.resize(680,500)
            page.set_step(0)
            settle()
            page.list.clearSelection()
            page.list.item(0).setSelected(True)
            page.list.item(3).setSelected(True)
            header = [w.tasks_button,w.help_button,w.settings_button,w.simple_button,w.advanced_button,w.information_button]
            audit(w,'选择',header+[page.begin,page.only_selected,page.remove,page.add,page.folder,page.search,page.more],4)
            page.list.selectAll()
            page.select_scope()
            w.resize(1150, 748)
            settle()
            photo = page.form.rows['live'][2]
            movie = page.form.live_video_output
            if photo.y() != movie.y() or photo.geometry().right() >= movie.x():
                errors.append(['mixed grid',scale,point,photo.y(),movie.y()])
            audit(w,'混合设置',header+[page.back,page.begin,page.location,page.folder_name],4)
            scroll_controls(page.form,page.form_scroll)
            w.resize(680, 500)
            settle()
            if photo.geometry().bottom() >= movie.y():
                errors.append(['narrow grid',scale,point,photo.y(),movie.y()])
            page.form.more.setChecked(True)
            audit(w,'高级选项',header+[page.back,page.begin,page.location,page.folder_name],4)
            scroll_controls(page.form,page.form_scroll)
            page.form.more.setChecked(False)
            page.set_step(0)
            w.set_ui_mode('advanced',False)
            w.resize(980,640)
            w.tabs.setCurrentIndex(1)
            w.tables['image'].selectRow(0)
            audit(w,'专业',header+[w.start,w.output,w.browse,w.open_folder,w.scope_actions['image']],3)
            table = w.tables['image']
            if table.horizontalScrollBar().isVisible() or table.columnWidth(0)<115:
                errors.append(['pro',point,'name',table.columnWidth(0),'scroll',table.horizontalScrollBar().isVisible()])
            w.set_ui_mode('information',False)
            info.populate()
            audit(w,'信息',header+[info.add_button,info.folder_button,info.files,info.organize,info.batch,info.export,info.result],3)
            if info.common_scroll.viewport().height() < info.fontMetrics().height()*2:
                errors.append(['info',point,'viewport',info.common_scroll.viewport().height()])
            if table.height() < table.verticalHeader().defaultSectionSize()+table.horizontalHeader().height():
                errors.append(['pro',point,'no complete row'])
            batch = MetadataBatchDialog(info)
            batch.show()
            batch.resize(500,430)
            audit(batch,'批量导出',[batch.operation,batch.export],3)
            batch.operation.setCurrentIndex(2)
            settle()
            batch.resize(540,520)
            audit(batch,'统一填写',[batch.operation,batch.export],3)
            scroll_controls(batch.field_box.widget(),batch.field_box)
            batch.close()
            c.show_tasks()
            center = c.task_center
            center.resize(550,490)
            audit(center,'任务中心',[center.pause,center.cancel,center.skip,center.earlier,center.later,center.remove],3)
            center.close()
            settle()
        assert not errors, errors
    finally:
        c.request_exit()
        app.processEvents()
        report={'passed':not errors and len(results)==24,'version':VERSION,'dpi':scale,'matrix':results,'errors':errors}
        (DOCS / f'4.0_批量界面_DPI{scale}.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print('Layout checked',len(results),'at',scale,'issues',len(errors))
