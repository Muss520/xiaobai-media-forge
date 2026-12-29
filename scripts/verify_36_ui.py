"""Native layout, three Live format entrances and source-preserving 3.6 checks."""
import sys,json,tempfile,time
from pathlib import Path
from project_layout import DEV,PROJECT,RUN,DOCS,VERSION
PREFIX=VERSION.rsplit('.',1)[0]
sys.path.insert(0,str(DEV/'src'))
from PySide6.QtWidgets import QApplication,QScrollArea,QLabel,QPushButton
from PySide6.QtTest import QTest
from PySide6.QtCore import QPoint
from mediaforge.controller import AppController
from mediaforge.options import select
from mediaforge.simple import QuickDialog
app=QApplication([]);errors=[]
def exception(typ,error,trace):errors.append(str(error));sys.__excepthook__(typ,error,trace)
sys.excepthook=exception
with tempfile.TemporaryDirectory(dir=RUN/'temp',prefix='native36-') as folder:
    c=AppController(app,Path(folder)/'settings.json',quit_application=False);w=c.window;w.hardware_enabled=False;c.preferences['sounds']=False
    try:
        w.show();w.set_ui_mode('advanced',False);w.reduce_motion.setChecked(True)
        available=w.screen().availableGeometry();w.resize(min(1100,available.width()-30),min(820,available.height()-40))
        from zipfile import ZipFile
        reference=DEV/'tests'/'artifacts'/'live-reference'
        source=Path(folder)/'示例 实况照片.livp'
        with ZipFile(source, 'w') as pack:
            pack.write(reference/'keyPhoto.heic','photo.heic')
            pack.write(reference/'pairedVideo.mov','photo.mov')
        w.add_files([source]);deadline=time.monotonic()+60
        while w.inspectors and time.monotonic()<deadline:app.processEvents();time.sleep(.02)
        assert w.jobs['live'][0].info and not w.jobs['live'][0].error
        w.tabs.setCurrentIndex(2);w.tables['live'].selectRow(0);QTest.qWait(80)
        panel=w.panels['live'];scroll=panel.parentWidget().parentWidget();assert isinstance(scroll,QScrollArea)
        dpi=round(w.devicePixelRatioF()*100)
        for font in (12,16,20):
            w.ui_preferences['font_points']=font;w.apply_appearance();QTest.qWait(100)
            for control in (panel.format,panel.video_output):
                pos=control.mapTo(scroll.viewport(),QPoint(0,0))
                assert pos.x()>=0 and pos.x()+control.width()<=scroll.viewport().width(),(font,pos.x(),control.width(),scroll.viewport().width())
            card=w.details['live']
            if card.isVisible():
                w.task_scrollers['live'].ensureWidgetVisible(card)
            QTest.qWait(30)
            for label in (card.title,card.original,card.output):
                assert label.height()>=label.fontMetrics().height(),(font,label.text(),label.height())
                assert label.mapTo(card,QPoint(0,label.height())).y()<=card.height(),(font,label.text(),'outside card')
            for button in card.findChildren(QPushButton)+[w.findChild(QPushButton,'add_live')]:
                assert button.height()>=button.fontMetrics().height()+6,(font,button.text(),'height')
                assert button.width()>=button.fontMetrics().horizontalAdvance(button.text())+16,(font,button.text(),'width')
            brand=w.findChild(QLabel,'brand')
            assert brand.height()>=brand.fontMetrics().height() and brand.width()>=brand.fontMetrics().horizontalAdvance(brand.text()),(font,'brand clipped')
            if card.isVisible():
                card_bottom=card.mapTo(w.task_scrollers['live'].viewport(),QPoint(0,card.height())).y()
                assert card_bottom<=w.task_scrollers['live'].viewport().height(),(font,'card clipped by parent',card_bottom)
                assert not w.compact_details.isVisible()
            else:
                # Short screens substitute fixed actions for the two-line card.
                for button in (w.compact_preview,w.compact_details):
                    assert button.isVisible() and button.isEnabled()
                    assert button.width()>=button.fontMetrics().horizontalAdvance(button.text())+10
                    assert button.mapTo(w,QPoint(0,button.height())).y()<=w.height()
                w.compact_details.click()
                assert card.dialog and card.dialog.isVisible() and card.browser.toPlainText()==card.full_text
                card.dialog.close()
                QTest.qWait(30)
            w.grab().save(str(DOCS/f'{PREFIX}_专业布局_DPI{dpi}_{font}pt.png'))
        w.ui_preferences['font_points']=12;w.apply_appearance();select(panel.video_output,'mkv');assert panel.snapshot().video.format=='mkv' and not panel.snapshot().video_copy
        card.open_details();QTest.qWait(40);card.dialog.grab().save(str(DOCS/f'{PREFIX}_任务完整详情_DPI{dpi}.png'));card.dialog.close()
        w.set_ui_mode('simple',False);form=w.simple_page.form if hasattr(w.simple_page,'form') else None
        assert form is not None
        w.simple_page.set_step(1);QTest.qWait(30);assert form.live_video_output.isVisible()
        dialog=QuickDialog(w.jobs['live'],{});dialog.setStyleSheet(w.styleSheet());dialog.show();QTest.qWait(40)
        assert dialog.form.live_video_output.isVisible() and not dialog.form.more.isChecked()
        select(dialog.form.live_video_output,'mp4');assert not dialog.form.store.snapshot('live').video_copy
        dialog.grab().save(str(DOCS/f'{PREFIX}_投喂格式_DPI{dpi}.png'));dialog.close()
        w.close();assert not w.isVisible() and not c.exiting;c.show_window()
        assert not errors,errors
        report={'passed':True,'dpi':w.devicePixelRatioF(),'fonts':[12,16,20],'primary_format_bounds':True,'detail_text_bounds':True,'pet_video_format':True,'close_restore':True,'errors':errors}
        (DOCS/f'{PREFIX}_原生界面验收_DPI{dpi}.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report))
    finally:c.request_exit();app.processEvents()
