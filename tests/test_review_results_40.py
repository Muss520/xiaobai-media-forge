"""Read-only batch records must remain independent of current selections."""
from pathlib import Path
import time

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from mediaforge.controller import AppController
from mediaforge.models import Job, MediaInfo
from mediaforge.task_center import remember_result
from mediaforge.workflow import make_request
from mediaforge.models import ImageOptions


def test_record_failure_filter_and_preview(qt_app,tmp_path,monkeypatch):
    c=AppController(qt_app,tmp_path/'prefs.json',quit_application=False,safe_mode=True)
    try:
        sample=tmp_path/'样张.png'
        final=tmp_path/'输出.png'
        Image.new('RGB',(32,18),'gray').save(sample)
        final.write_bytes(sample.read_bytes())
        info=MediaInfo(sample,'image',sample.stat().st_size,32,18)
        good=Job(sample,info=info,status='完成',output=final,output_size=final.stat().st_size)
        bad=Job(tmp_path/'相似样张.png',status='失败',error='文件不可读取')
        skipped=Job(tmp_path/'未选择.png',status='已取消')
        plan=make_request([good,bad,skipped],{'image':ImageOptions()})
        c.history.append(remember_result(plan))
        c.history.append(remember_result(make_request([good],{'image':ImageOptions()})))
        c.show_tasks()
        center=c.task_center
        center.tabs.setCurrentIndex(1)
        center.history.setCurrentRow(0)
        center.review.click()
        card=center.review_dialog
        assert card and len(card.visible_jobs)==3 and not center.pause.isVisible()
        center.review.click()
        assert center.review_dialog is card
        card.filter.setCurrentIndex(card.filter.findData('失败'))
        assert card.selected().id==bad.id and bad.error in card.info.toPlainText()
        writes=[]
        monkeypatch.setattr('mediaforge.batch_review.choose_report',lambda p,jobs:writes.extend(jobs))
        card.report.click()
        assert [j.id for j in writes]==[bad.id]
        card.search.setText('不存在')
        assert not card.visible_jobs and not card.preview_btn.isEnabled()
        card.filter.setCurrentIndex(0)
        card.search.setText('不可读取')
        assert card.visible_jobs[0].id==bad.id
        center.history.setCurrentRow(1)
        center.review.click()
        assert len(card.visible_jobs)==1 and card.selected().id==good.id and not card.search.text()
        assert str(final) in card.info.toPlainText()
        card.preview_btn.click()
        view=c.window.viewer
        end=time.monotonic()+8
        while time.monotonic()<end and not (view.a and view.b):
            QTest.qWait(15)
            time.sleep(.002)
        assert view.a and view.b
        view.close()
        while view.readers and time.monotonic()<end:
            QTest.qWait(20)
        center.clear.click()
        assert not c.history and not center.review_dialog and not center.review.isEnabled()
        assert final.exists() and sample.read_bytes()==final.read_bytes()
    finally:
        c.request_exit()
        QTest.qWait(125)


def test_short_details_keep_visible_actions(qt_app,tmp_path):
    c=AppController(qt_app,tmp_path/'prefs.json',quit_application=False,safe_mode=True)
    w=c.window
    try:
        w.ui_preferences['font_points']=20
        c.apply_appearance()
        w.show()
        w.set_ui_mode('advanced',False)
        w.tabs.setCurrentIndex(1)
        w.resize(820,425)
        p=Path('样张.jpg')
        job=Job(p,info=MediaInfo(p,'image',4567,128,96),status='待处理')
        w.jobs['image'].append(job)
        w.render_job('image',job)
        w.tables['image'].selectRow(0)
        QTest.qWait(80)
        assert w.compact_details.isVisible() and w.compact_preview.isVisible()
        assert w.details['image'].isHidden()
        w.compact_details.click()
        assert w.details['image'].dialog.isVisible()
        w.details['image'].dialog.close()
        w.tables['image'].clearSelection()
        assert not w.compact_details.isVisible()
        w.resize(1200,900)
        w.tables['image'].selectRow(0)
        QTest.qWait(70)
        assert w.details['image'].isVisible() and not w.compact_preview.isVisible()
    finally:
        c.request_exit()
        QTest.qWait(120)
