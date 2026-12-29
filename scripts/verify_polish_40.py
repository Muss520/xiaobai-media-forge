"""Small-screen Windows acceptance with actual paired assets and a real exported result."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from hashlib import sha256
import json, sys, time, zipfile
from project_layout import DEV, DOCS, RUN, VERSION
from PySide6.QtCore import Qt, QPoint
from PySide6.QtWidgets import QApplication, QPushButton, QStyleOptionComboBox, QStyle
from mediaforge.options import UnitValue
from PySide6.QtTest import QTest
from mediaforge.controller import AppController
from mediaforge.models import Job, LiveOptions, ImageOptions, MediaInfo
from mediaforge.profiles import ProfileDialog
from mediaforge.simple import QuickDialog
from mediaforge.live import inspect_live, process_live

app = QApplication([])
errors = []
evidence = []
def failure(kind, error, tb):
    errors.append(str(error))
    sys.__excepthook__(kind,error,tb)
sys.excepthook=failure


def wait(check):
    end=time.monotonic()+35
    while time.monotonic()<end and not check():
        QTest.qWait(15)
        time.sleep(.001)
    assert check(), ('timeout', errors)


def check(root, name, widgets=()):
    QTest.qWait(95)
    size=root.size()
    label=f'{dpi}-{pt}-{name}'
    root.grab().save(str(shots/(label+'.png')))
    for item in widgets:
        xy=item.mapTo(root,QPoint(0,0))
        if not item.isVisible() or min(xy.x(),xy.y())<0 or xy.x()+item.width()>size.width()+1 or xy.y()+item.height()>size.height()+1:
            errors.append((label,'outside',item.objectName() or type(item).__name__,str(xy),str(item.size())))
        if isinstance(item,QPushButton) and item.text():
            width=item.fontMetrics().horizontalAdvance(item.text().replace('&',''))+6
            if not item.icon().isNull():
                width+=item.iconSize().width()
            if item.width()<width or item.height()<item.fontMetrics().height():
                errors.append((label,'clipped',item.text(),item.width(),width))
    evidence.append((name,pt,size.width(),size.height()))


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


shots=RUN/'temp'/'qa-40-polish'
shots.mkdir(exist_ok=True,parents=True)
fixture=DEV/'tests/artifacts/live-reference'
photo,video=fixture/'keyPhoto.heic', fixture/'pairedVideo.mov'
with TemporaryDirectory(dir=RUN/'temp',prefix='polish-') as root:
    tmp=Path(root)
    src=tmp/'旅行 · 湖畔 01.livp'
    with zipfile.ZipFile(src,'w') as archive:
        archive.write(photo,'样片.heic')
        archive.write(video,'样片.mov')
    before=[digest(p) for p in (photo, video, src)]
    job=Job(src,info=inspect_live(src))
    out=tmp/'输出'
    out.mkdir()
    options=LiveOptions(mode='both',format='png',image=ImageOptions(format='png'),video_copy=True)
    job.outputs=process_live(job,options,out,Event(),lambda value:None)
    assert digest(job.outputs[1])==digest(video)
    job.output=out
    job.parameters=options
    job.output_size=sum(f.stat().st_size for f in job.outputs)
    job.status='完成'
    job.progress=100
    prefs=tmp/'settings.json'
    c=AppController(app,prefs,quit_application=False,safe_mode=True)
    w=c.window
    w.hardware_enabled=False
    c.preferences['sounds']=False
    c.set_motion(True)
    w.show()
    dpi=round(100*w.devicePixelRatioF())
    header=(w.simple_button,w.advanced_button,w.information_button,w.tasks_button,w.help_button,w.settings_button)
    try:
        for pt in (12,16,20):
            w.ui_preferences.update(font_points=pt,navigation_width=220 if pt==20 else 150)
            c.apply_appearance()
            w.set_ui_mode('simple',False)
            w.resize(680,426)
            drop=w.simple_page.drop
            check(w,'首页',header+(drop.files,drop.folder))
        w.jobs['live'].append(job)
        w.render_job('live',job)
        other=tmp/'旅行 · 湖畔 02.livp'
        other.write_bytes(src.read_bytes())
        second=Job(other,info=job.info,status='待处理')
        w.jobs['live'].append(second)
        w.render_job('live',second)
        w.refresh_controls()
        info=w.information_page
        w.set_ui_mode('information',False)
        info.add_paths([src])
        wait(lambda:info.jobs and info.job and info.record and not info.loaders)
        w.tables['live'].selectRow(0)
        for pt in (12,16,20):
            w.ui_preferences.update(font_points=pt,navigation_width=220 if pt==20 else 150)
            c.apply_appearance()
            w.set_ui_mode('information',False)
            w.resize(812,444)
            info.tabs.setCurrentIndex(0)
            check(w,'信息小窗',header+(info.add_button,info.batch,info.export,info.result,info.files))
            if info.common_scroll.viewport().height() < 2*info.fontMetrics().height():
                errors.append((pt,'metadata viewport',info.common_scroll.viewport().height()))
            info.tabs.setCurrentIndex(1)
            check(w,'信息修改',header+(info.batch,info.export,info.reset))
            w.set_ui_mode('advanced',False)
            w.tabs.setCurrentIndex(2)
            w.resize(920,460)
            table=w.tables['live']
            table.selectRow(1)
            QTest.qWait(50)
            info_buttons = ((w.compact_preview,w.compact_details) if w.details['live'].isHidden()
                            else (w.details['live'].preview,))
            check(w,'专业小窗',header+(w.start,w.browse,w.open_folder,w.scope_actions['live'])+info_buttons)
            for row in w.panels['live'].findChildren(UnitValue):
                unit = row.unit
                if not unit.isVisible():
                    continue
                style = QStyleOptionComboBox()
                unit.initStyleOption(style)
                space = unit.style().subControlRect(QStyle.CC_ComboBox,style,QStyle.SC_ComboBoxEditField,unit)
                longest = max(unit.fontMetrics().horizontalAdvance(unit.itemText(i)) for i in range(unit.count()))
                if longest+2>space.width(): errors.append((pt,'unit text',longest,space.width()))
            table.selectRow(0)
            assert w.scope_actions['live'].isHidden()
            if w.task_scrollers['live'].verticalScrollBar().isVisible():
                errors.append((pt,'double scroll',w.task_scrollers['live'].verticalScrollBar().maximum()))
            if table.horizontalScrollBar().isVisible() or table.viewport().height()<table.rowHeight(0):
                errors.append((pt,'live table',table.viewport().height(),table.rowHeight(0),table.horizontalScrollBar().isVisible()))
            w.resize(820,425)
            check(w,'专业低高度',header+(w.start,w.browse,w.open_folder,w.compact_details,w.compact_preview))
            bar = w.tabs.tabBar()
            split = w.splitters['live']
            left, right = split.widget(0), split.widget(1)
            if (bar.width() != bar.preferred_width or left.geometry().right() > right.x() + 1
                    or right.geometry().right() >= split.width() + 1
                    or right.horizontalScrollBar().maximum()):
                errors.append((pt,'overlapping panes after resize',bar.width(),bar.preferred_width,
                               str(left.geometry()),str(right.geometry())))
            if w.task_scrollers['live'].verticalScrollBar().isVisible():
                errors.append((pt,'pro short',w.task_scrollers['live'].verticalScrollBar().maximum()))
            card=ProfileDialog(w,['live'])
            card.show()
            card.resize(512,410)
            card.name.setText('旅拍 · 保留原视频')
            check(card,'常用方案',(card.listing,card.save_button,card.remove_button,card.use,card.name))
            card.close()
            files=[job]+[Job(tmp/f'海边 · 影像 {i:02d}.jpg',info=MediaInfo(photo,'image',123456,400,350)) for i in range(8)]
            feed=QuickDialog(files,{})
            feed.setStyleSheet(w.styleSheet())
            feed.show()
            feed.resize(392,442)
            check(feed,'投喂',(feed.review,feed.confirm,feed.summary))
            if feed.scroll.widget().width() > feed.scroll.viewport().width()+1:
                errors.append((pt,'feed overflow',feed.scroll.widget().width(),feed.scroll.viewport().width()))
            feed.review.click()
            picker=feed.selection
            picker.search.setText('海边')
            picker.none.click()
            check(feed,'勾选',(picker.view,picker.all,picker.none,picker.apply,picker.back,picker.search))
            assert picker.model.checked=={0}
            picker.apply.click()
            assert feed.jobs==[job] and feed.form.kinds=={'live'}
            feed.close()
            w.preview_current(job)
            view=w.viewer
            view.resize(520,350)
            wait(lambda:view.a and view.b)
            assert view.a.pixels==view.b.pixels
            check(view,'照片对照',(view.part,view.prev,view.next,view.layout_mode,view.fit,view.plus,view.minus))
            view.part.setCurrentIndex(1)
            wait(lambda:view.a and view.b and view.video and view.a.length>0)
            for i in (50,640,900,660):
                view.seek.setValue(i)
            wait(lambda:view.a and view.b and view.a.position.startswith('1.98'))
            check(view,'视频取帧',(view.seek,view.part,view.time,view.layout_mode,view.fit,view.plus,view.minus))
            if view.canvas.height()<96 or view.seek.width()<75:
                errors.append((pt,'canvas',view.canvas.height(),view.seek.width()))
            view.close()
            wait(lambda:not view.readers)
            bad=Job(tmp/'路径不存在.jpg',status='失败',error='测试失败项')
            c.history.clear()
            c.history.append(('16:40    小白模式    完成 1    失败 1',(job,bad)))
            c.show_tasks()
            center=c.task_center
            center.tabs.setCurrentIndex(1)
            center.resize(552,440)
            check(center,'历史',(center.review,center.history,center.report,center.open,center.clear))
            center.review.click()
            detail=center.review_dialog
            detail.resize(485,420)
            detail.filter.setCurrentIndex(detail.filter.findData('失败'))
            assert detail.selected() is bad
            check(detail,'明细',(detail.copy_btn,detail.open_btn,detail.preview_btn,detail.report,detail.done_btn))
            detail.close()
            center.close()
            c.history.clear()
        assert [digest(p) for p in (photo, video, src)]==before
    finally:
        c.request_exit()
        QTest.qWait(130)
    report=dict(dpi=dpi,version=VERSION,checks=evidence,errors=errors,passed=not errors,
                real_live_compare=True,movie_bytes_equal=True,originals_preserved=True)
    (DOCS/f'4.0_小窗与预览_DPI{dpi}.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    print('Native checks',dpi,len(evidence),'errors',errors)
    assert not errors,errors
