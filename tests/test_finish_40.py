"""Regressions for mixed batches, the viewer, saved settings and the play panel."""
from pathlib import Path
import random
import time
import zipfile

from PIL import Image
import pytest
from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel,QMessageBox
from mediaforge.controller import AppController
from mediaforge.models import Job,MediaInfo
from mediaforge.options import select
from mediaforge.profiles import capture,restore,clean_profiles,ProfileDialog
from mediaforge.play_session import PlaySession


def wait(predicate,seconds=18):
    until=time.monotonic()+seconds
    while not predicate() and time.monotonic()<until:
        QTest.qWait(12)
        time.sleep(.003)
    assert predicate()


@pytest.fixture
def app(qt_app,tmp_path):
    c=AppController(qt_app,tmp_path/'isolated.json',quit_application=False,safe_mode=True)
    c.window.show()
    QTest.qWait(25)
    yield c
    c.request_exit()
    wait(lambda:not c.window.inspectors and not (c.window.viewer and c.window.viewer.readers))
    QTest.qWait(110)


def pictures(w,folder,n=4):
    for i in range(n):
        Image.new('RGBA',(115+5*i,70),(44*i,130,30,128)).save(folder/f'同名 空格 {i}.png')
    w.add_files([folder])
    wait(lambda:not w.inspectors)
    return w.jobs['image']


def test_idle_timer_resumes_when_scan_finishes_without_pet_signal(app, tmp_path):
    """Folder import can finish without changing the pet's business state."""
    app.set_motion(False)
    pet = app.pet
    pet.show()
    pet.set_state('idle')
    assert pet.can_idle() and pet.idle_waiting
    assert not pet.progress_timer.isActive()
    Image.new('RGB', (64, 48)).save(tmp_path / 'scan.png')
    app.window.add_files([tmp_path])
    assert app.window.inspectors
    pet.tick()
    assert not pet.can_idle() and pet.idle_waiting and not pet.timer.isActive()
    wait(lambda: not app.window.inspectors)
    assert pet.can_idle() and pet.timer.isActive() and not pet.progress_timer.isActive()
    pet.idle_next_action = 'wash'
    pet.tick()
    assert pet.action == 'wash' and not pet.idle_waiting
    pet.hide()
    assert not pet.timer.isActive() and not pet.progress_timer.isActive()
    assert not pet.top_timer.isActive()


def test_selected_live_row_survives_fast_container_switches(app, tmp_path):
    from mediaforge.options import AUDIO_FORMATS, VIDEO_FORMATS

    w = app.window
    w.set_ui_mode('advanced', False)
    w.tabs.setCurrentIndex(2)
    p = tmp_path / '当前选中.livp'
    job = Job(p, info=MediaInfo(p, 'live', 4200000, 1920, 1080, 2.4, 'hevc', 'aac'))
    w.jobs['live'].append(job)
    w.render_job('live', job)
    table, panel = w.tables['live'], w.panels['live']
    table.selectRow(0)
    select(panel.mode, 'both')
    select(panel.format, 'png')
    for fmt in ('webm', 'mp4', 'mov', 'original_mov', 'avi', 'mp4', 'mkv'):
        select(panel.video_output, fmt)
        opt = panel.snapshot()
        assert opt.video_copy == (fmt == 'original_mov')
        if not opt.video_copy:
            assert opt.video.format == fmt and opt.video.codec in VIDEO_FORMATS[fmt]
            assert opt.video.audio_codec in AUDIO_FORMATS[fmt]
        assert opt.format == 'png'
    wait(lambda: table.item(0, 3).text() == 'PNG + MKV', 2)
    assert table.currentRow() == 0
    assert table.item(0, 3).toolTip() == 'PNG + MKV'


def test_metadata_error_is_retryable_without_touching_other_drafts(app, tmp_path, monkeypatch):
    from mediaforge import information
    w = app.window
    w.set_ui_mode('information', False)
    page = w.information_page
    calls = []
    allow = False

    def read(path, cancel):
        calls.append(path.name)
        if not allow and path.name != '2.png':
            raise OSError('[WinError 623] ExifTool 不可用')
        return {'File:FileTypeExtension': 'png', 'IFD0:Make': 'Camera'}

    monkeypatch.setattr(information, 'read_metadata', read)
    monkeypatch.setattr(information, 'writable_catalog', lambda cancel: {})
    for i in range(3):
        Image.new('RGB', (50, 60)).save(tmp_path / f'{i}.png')
    page.add_paths([tmp_path])
    wait(lambda: not page.loaders)
    page.tabs.setCurrentIndex(1)
    assert len(page.jobs) == 3 and not page.record
    assert '读取失败' in page.hint.full_text and page.read_notice.isVisible()
    assert page.retry.isEnabled() and not page.export.isEnabled()
    assert '兼容性自检' in page.read_message.full_text
    assert page.batch.isEnabled() and calls.count('2.png') == 1
    good = page.jobs[-1]
    page.edits[good.id] = {(0, 'IFD0:Artist'): '保留'}
    allow = True
    page.retry.click()
    wait(lambda: not page.loaders)
    assert page.export.isEnabled() and not page.retry.isVisible() and page.read_notice.isHidden()
    assert page.record['IFD0:Make'] == 'Camera'
    assert page.tabs.currentIndex() == 1
    assert page.quick_form.fields and not page.job.error
    page.retry_reading(True)
    wait(lambda: not page.loaders)
    assert all(page.records.values()) and len(page.records) == 3
    assert calls.count('0.png') == 2 and calls.count('1.png') == 2 and calls.count('2.png') == 1
    assert page.edits[good.id][0, 'IFD0:Artist'] == '保留'


def test_stop_info_reader_cannot_report_success_or_lose_remaining_files(app, tmp_path, monkeypatch):
    from mediaforge import information
    w = app.window
    w.set_ui_mode('information', False)
    page = w.information_page

    def slow_read(path, cancel):
        cancel.wait(timeout=4)
        return {'IFD0:Make':'Camera'}

    monkeypatch.setattr(information, 'read_metadata', slow_read)
    monkeypatch.setattr(information, 'writable_catalog', lambda cancel: {})
    for name in ('a.png', 'b.png'):
        Image.new('RGB', (30, 32)).save(tmp_path / name)
    page.add_paths([tmp_path])
    wait(lambda: len(page.jobs) == 2)
    page.stop_reading()
    wait(lambda: not page.loaders)
    assert '已停止' in page.hint.full_text and page.read_notice.isVisible()
    assert page.retry.isEnabled() and not page.export.isEnabled()
    assert not page.batch.isEnabled() and not page.why_failed.isVisible()
    monkeypatch.setattr(information, 'read_metadata', lambda *_: {'IFD0:Make':'Camera'})
    page.retry_reading(True)
    wait(lambda: not page.loaders)
    assert all(page.records.get(job.id) for job in page.jobs)
    assert page.export.isEnabled() and not page.read_notice.isVisible()


def test_selected_thumbnail_keeps_original_colour(app):
    from PySide6.QtGui import QColor, QIcon, QImage
    pix = QImage(24, 24, QImage.Format_ARGB32)
    pix.fill(QColor(209, 104, 35))
    icon = app.window.thumbnail_icon(pix)
    for state in (QIcon.Normal, QIcon.Selected):
        assert icon.pixmap(24, 24, state).toImage().pixelColor(10, 10) == QColor(209, 104, 35)


def test_quick_layout_follows_user_expansion_and_keeps_live_values(app, tmp_path):
    w = app.window
    w.ui_preferences.update(font_points=12)
    app.apply_appearance()
    page = w.simple_page
    form = page.form
    for kind, suffix in (('image', '.png'), ('video', '.mp4'), ('live', '.livp')):
        path = tmp_path / (kind + suffix)
        job = Job(path, info=MediaInfo(path, kind, 158210, 1280, 720, 1.5))
        w.jobs[kind].append(job)
        w.render_job(kind, job)
    w.refresh_controls()
    w.resize(1150, 730)
    page.set_step(1)
    QTest.qWait(100)
    photo, export, movie = form.rows['live'][2], form.rows['live'][5], form.live_video_output
    select(photo, 'webp')
    select(movie, 'mkv')
    QTest.qWait(90)
    assert photo.y() == movie.y() and photo.geometry().right() < movie.x()
    app.window.reduce_motion.setChecked(True)
    form.more.click()
    wait(lambda: page.form_scroll.verticalScrollBar().value() > 0)
    assert form.more.mapTo(page.form_scroll.viewport(), QPoint()).y() >= 0
    x = form.advanced_controls['live', 'image.width']
    x.setValue(880)
    for width in (681, 1090, 680, 1150):
        w.resize(width, 600)
        QTest.qWait(55)
        assert (photo.y() == movie.y()) == (width > 1000)
        assert x.value() == 880 and photo.currentData() == 'webp' and movie.currentData() == 'mkv'
        assert not page.form_scroll.horizontalScrollBar().maximum()
    select(export, 'image')
    QTest.qWait(55)
    assert movie.isHidden() and not photo.isHidden()
    select(export, 'both')
    QTest.qWait(75)
    assert movie.isVisible() and movie.currentData() == 'mkv'
    assert photo.currentData() == 'webp'
    form.more.click()
    w.reduce_motion.setChecked(False)
    form.more.click()
    QTest.qWait(30)
    form.more.click()
    QTest.qWait(205)
    assert not form.more.isChecked() and not x.isVisible()
    assert (page.form_scroll.verticalScrollBar(), b'value') not in w.motion.animations


def test_workbench_reclaims_navigation_width_on_shrink(app):
    w = app.window
    w.ui_preferences.update(font_points=20, navigation_width=220)
    app.apply_appearance()
    w.set_ui_mode('advanced', False)
    for index, kind in enumerate(('video', 'image', 'live')):
        w.tabs.setCurrentIndex(index)
        for width, height in ((1200, 740), (820, 425), (920, 500), (812, 635)):
            w.resize(width, height)
            QTest.qWait(32)
            bar = w.tabs.tabBar()
            assert bar.width() == bar.preferred_width
            split = w.splitters[kind]
            left, right = split.widget(0), split.widget(1)
            assert left.geometry().right() <= right.geometry().left() + 1
            assert right.geometry().right() < split.width() + 1
            assert right.widget().geometry().width() <= right.viewport().width()
            assert not right.horizontalScrollBar().maximum()


def test_compact_surfaces_restore_layout_and_shortcuts(app):
    w=app.window
    w.ui_preferences.update(font_points=20,navigation_width=220)
    app.apply_appearance()
    w.set_ui_mode('information',False)
    w.resize(920,458)
    m=w.information_page
    j=Job(Path('sample.jpg'))
    j.info=MediaInfo(j.path,'image',300,32,48)
    m.jobs=[j]
    m.records[j.id]=[{'IFD0:Make':'Camera','IFD0:Artist':'<b>literal</b>'}]
    m.edits[j.id]={}
    m.files.addItem(j.path.name)
    m.populate()
    QTest.qWait(80)
    assert m.common_scroll.viewport().height()>=m.fontMetrics().height()*2
    assert any(x.text()=='<b>literal</b>' and x.textFormat()==Qt.PlainText for x in m.common_body.findChildren(QLabel))
    for label in m.common_body.findChildren(QLabel,'fieldName'):
        assert label.fontMetrics().horizontalAdvance(label.text())<=label.width()
    for _ in range(4):
        for width,height in ((1080,695),(920,458)):
            w.resize(width,height)
            QTest.qWait(16)
            assert w.simple_button.isVisible() and w.settings_button.isVisible()
            assert w.brand.isVisible()==(height>=640)
            for b in (w.simple_button,w.advanced_button,w.information_button):
                assert b.width()>=b.fontMetrics().horizontalAdvance(b.text())+10
    w.mode_keys[1].activated.emit()
    assert w.ui_mode=='advanced'
    w.mode_keys[0].activated.emit()
    assert w.ui_mode=='simple'
    w.settings_key.activated.emit()
    s=app.settings_dialog
    s.tabs.setCurrentIndex(s.page_index('author'))
    s.tabs.setCurrentIndex(s.page_index('usage'))
    assert '兼容启动' in s.save_status.text()


def test_cancel_import_keeps_active_and_completed(app,tmp_path):
    w=app.window
    records=[Job(tmp_path/f'{i}.png',status=status)
             for i,status in enumerate(('完成','待读取','处理中','待处理'))]
    for job in records:
        w.jobs['image'].append(job)
        w.render_job('image',job)
    w.refresh_controls()
    w.busy=True
    try:
        w.remove_ids({j.id for j in records},during_import=True)
        assert w.jobs['image']==[records[i] for i in (0,2,3)]
        assert not w.removed
    finally:
        w.busy=False


def test_undo_removal_and_filtered_inversion(app,tmp_path):
    w=app.window
    group=list(pictures(w,tmp_path))
    p=w.simple_page
    p.list.item(0).setSelected(True)
    p.invert_selection()
    assert p.selected()==group[1:]
    p.remove_selected()
    assert len(w.removed)==3
    w.undo_remove()
    assert w.jobs['image']==group
    assert [p.list.item(i).data(Qt.UserRole) for i in range(4)]==[j.id for j in group]
    assert all(w._rows[j.id]==i for i,j in enumerate(group))
    w.clear_all_jobs()
    assert p.undo.isVisible()
    w.add_files([group[1].path])
    wait(lambda:not w.inspectors)
    w.undo_remove()
    assert len(w.jobs['image'])==4
    assert {j.path for j in w.jobs['image']}=={j.path for j in group}
    assert len(set(w._rows))==4
    assert not w.removed


def test_video_live_settings_and_scheme_restart(qt_app,tmp_path):
    path=tmp_path/'profiles-test.json'
    c=AppController(qt_app,path,quit_application=False)
    w=c.window
    w.hardware_enabled=False
    try:
        c.show_settings()
        s=c.settings_dialog
        s.tabs.setCurrentIndex(s.page_index('usage'))
        fmt,preset,mode,_=s.quick['live']
        select(mode,'both')
        select(fmt,'webp')
        select(s.quick_video,'mkv')
        select(mode,'video')
        assert not s.quick_video.isVisible()
        select(fmt,'mp4')
        select(mode,'both')
        assert fmt.currentData()=='webp' and s.quick_video.currentData()=='mkv'
        s.wardrobe.buttons['bow'].click()
        s.cat_outline.setChecked(True)
        assert c.preferences['cat_style']=='bow'
        s.close()
        v,i,l=[w.panels[k] for k in ('video','image','live')]
        select(v.format,'mkv')
        select(v.mode,'bitrate')
        v.bitrate.setValue(2970)
        select(i.format,'webp')
        i.quality.setValue(77)
        select(l.format,'jpg')
        select(l.video_output,'mp4')
        prefs=capture(w,w.panels)
        dlg=ProfileDialog(w,w.panels)
        dlg.name.setText('家人分享 4K')
        dlg.save_current()
        assert w.profiles['家人分享 4K']==prefs
        dlg.close()
        select(v.format,'mp4')
        select(i.format,'jpg')
        select(l.video_output,'original_mov')
        assert w.save_settings()
    finally:
        c.request_exit()
        QTest.qWait(100)
    c=AppController(qt_app,path,quit_application=False)
    w=c.window
    w.hardware_enabled=False
    try:
        assert c.preferences['quick']['live']['video_format']=='mkv'
        assert c.preferences['cat_style']=='bow' and c.preferences['cat_outline']
        assert w.profiles['家人分享 4K']==prefs
        keep=w.output.text()
        restore(w,prefs)
        assert capture(w,w.panels)==prefs and w.output.text()==keep
        restore(w,{'image':prefs['image']})
        assert capture(w,w.panels)==prefs
        assert clean_profiles({'oops':{'video':{'preset':[]}},'wrong':42})=={}
        bad=capture(w,('video',))
        bad['video']['params']['format']='not-a-container'
        with pytest.raises(ValueError):
            restore(w,bad)
        assert capture(w,w.panels)==prefs
    finally:
        c.request_exit()
        QTest.qWait(100)


def test_named_scheme_rejects_duplicate_and_rolls_back_if_unwritable(app,monkeypatch):
    w=app.window
    w.set_ui_mode('advanced')
    w.show_profiles()
    dlg=w.findChild(ProfileDialog)
    assert dlg.isVisible()
    dlg.name.setText('daily')
    dlg.save_button.click()
    prefs=w.profiles.copy()
    monkeypatch.setattr(QMessageBox,'question',lambda *a:QMessageBox.No)
    dlg.name.setText('DAILY')
    dlg.save_button.click()
    assert w.profiles==prefs and len(w.profiles)==1
    monkeypatch.setattr(w,'save_settings',lambda:False)
    dlg.name.setText('other')
    dlg.save_button.click()
    assert w.profiles==prefs and '失败' in dlg.message.text()
    dlg.close()


def test_pairs_matching_pause_replay_and_close():
    g=PlaySession('pairs',rng=random.Random(12))
    g.start()
    assert g.click(0)=='flip' and g.click(0) is None
    other=next(i for i,f in enumerate(g.cards) if f!=g.cards[0])
    assert g.click(other)=='miss'
    g.pause()
    g.advance(4)
    assert g.revealed==[0,other] and g.click(1) is None
    g.pause()
    g.advance(1.1)
    assert not g.revealed
    for face in sorted(set(g.cards)):
        a,b=[i for i,x in enumerate(g.cards) if x==face]
        assert g.click(a)=='flip'
        g.click(b)
    assert g.finished and g.score==4 and g.best==4 and g.moves==5
    assert g.click(0) is None
    g.start()
    assert g.score==0 and not g.matched


def test_pet_menu_new_wardrobe_and_input_preemption(app):
    c=app
    pet=c.pet
    pet.show()
    c.set_motion(False)
    menu=c.tray.contextMenu()
    menu.aboutToShow.emit()
    wardrobe=next(a.menu() for a in menu.actions() if a.text()=='小白装扮')
    assert len(wardrobe.actions())==4
    wardrobe.actions()[2].trigger()
    assert c.preferences['cat_style']=='beret'
    pet.move(150,160)
    p=pet.rect().center()
    QTest.mousePress(pet,Qt.LeftButton,pos=p)
    pet.press_time-=.8
    QTest.mouseRelease(pet,Qt.LeftButton,pos=p)
    assert pet.action=='rub' and not pet.click_timer.isActive()
    pet.set_state('idle')
    c.select_game('pairs')
    game=c.play_dialog
    game.start()
    QTest.keyClick(game.canvas,Qt.Key_1)
    assert game.session.revealed==[0]
    QTest.keyClick(game.canvas,Qt.Key_P)
    assert game.session.paused and not game.timer.isActive()
    c.select_game('ball')
    game.start()
    game.play_click()
    game.session.advance(.75)
    game.play_click()
    assert game.session.score==1 and '接住了' in game.status.text()
    c.select_game('pairs')
    assert game.session.paused and game.session.revealed==[0]
    game.pause()
    assert game.timer.isActive()
    pet.set_state('receiving')
    assert not c.play_dialog and not game.timer.isActive() and not any(s.active for s in game.sessions.values())


def test_paired_asset_styles_are_attached_and_do_not_move_paws(app):
    from mediaforge.cat_style import MOUNTS,STYLES
    pet=app.pet
    pet.move(200,120)
    original=pet.foot_position()
    assert len(MOUNTS)==len(pet.raw_frames)
    for key in STYLES:
        app.preferences['cat_style']=key
        for scale in (2,3,4,5,6):
            app.preferences['cat_outline']=scale in (2,5)
            pet.set_scale(scale)
            assert pet.foot_position()==original
            for i,mask in enumerate(pet.frame_masks):
                rect=mask.boundingRect()
                assert not rect.isEmpty() and rect.left()>=0 and rect.top()>=0
                assert rect.bottom()<pet.height()-1 and rect.right()<pet.width()
                assert not mask.contains(QPoint(0,0))
            if key!='classic' and scale==3:
                for i,base in enumerate(pet.raw_frames):
                    a=base.toImage()
                    b=pet.base_frames[i].toImage()
                    assert a!=b
                    assert all(not a.pixelColor(x,y).alpha() or b.pixelColor(x,y).alpha()
                               for x in range(32) for y in range(32))
                    # The accessory cannot be a detached opaque mark.
                    fresh={(x,y) for x in range(32) for y in range(32)
                           if b.pixelColor(x,y).alpha() and not a.pixelColor(x,y).alpha()}
                    assert any(a.pixelColor(u,v).alpha() for x,y in fresh
                               for u,v in ((x-1,y),(x+1,y),(x,y-1),(x,y+1))
                               if 0<=u<32 and 0<=v<32), (key,i)


def test_preview_latest_request_animation_and_errors(app,tmp_path):
    from mediaforge.preview_reader import picture
    from threading import Event
    w=app.window
    jobs=pictures(w,tmp_path)
    page=w.simple_page
    src=jobs[0]
    target=tmp_path/'copy.png'
    Image.new('RGBA',(73,41),(1,12,50,90)).save(target)
    src.output=target
    src.outputs=(target,)
    page.list.setCurrentRow(0)
    page.list.setFocus()
    QTest.keyClick(page.list,Qt.Key_Space)
    if not w.viewer:
        page.preview.click()
    v=w.viewer
    wait(lambda:v.a and v.b)
    assert len(v.canvas.frames)==2 and v.b.pixels.pixelColor(1,1).alpha()==90
    v.canvas.scale_to(3)
    v.layout_mode.setCurrentIndex(2)
    assert len(v.canvas.frames)==1 and v.canvas.frames[0][0]=='结果'
    for i in (1,1,-1,1,1):
        v.browse(i)
    wait(lambda:v.a is not None and v.a.pixels.width()==130)
    assert not v.b and v.canvas.zoom==1
    v.close()
    w.preview_current(jobs[0])
    wait(lambda:v.a and v.b)
    v.close()
    wait(lambda:not v.readers)
    bad=Job(tmp_path/'missing.jpg')
    v.launch([bad],bad)
    wait(lambda:'预览不可用' in v.note.full_text)
    assert not v.canvas.frames
    v.close()
    gif=tmp_path/'frames.gif'
    Image.new('RGB',(24,16),'black').save(gif,save_all=True,
        append_images=[Image.new('RGB',(24,16),'white')],duration=90,loop=0)
    assert picture(gif,1.,Event()).pixels.pixelColor(0,0).name()=='#ffffff'


def test_preview_live_seek_both_components_and_dispose(app,tmp_path):
    import hashlib
    reference=Path(__file__).parent/'artifacts/live-reference'
    photo=reference/'keyPhoto.heic'
    movie=reference/'pairedVideo.mov'
    package=tmp_path/'测试 实况 01.livp'
    with zipfile.ZipFile(package,'w') as pack:
        pack.write(photo,'photo.heic')
        pack.write(movie,'photo.mov')
    original=hashlib.sha256(package.read_bytes()).digest()
    job=Job(package,status='完成',output=tmp_path,outputs=(photo,movie))
    w=app.window
    w.jobs['live'].append(job)
    w.render_job('live',job)
    w.refresh_controls()
    w.preview_current(job)
    v=w.viewer
    wait(lambda:v.a and v.b)
    assert v.a.pixels==v.b.pixels and 'HEIC' in v.a.description
    v.part.setCurrentIndex(1)
    wait(lambda:v.a and v.b and v.a.length>0)
    assert 'MOV' in v.a.description
    for pos in (240,320,940,600):
        v.seek.setValue(pos)
    wait(lambda:v.a and v.a.position.startswith('1.80'))
    assert v.a.pixels==v.b.pixels
    v.part.setCurrentIndex(0)
    v.close()
    wait(lambda:not v.readers)
    assert hashlib.sha256(package.read_bytes()).digest()==original
