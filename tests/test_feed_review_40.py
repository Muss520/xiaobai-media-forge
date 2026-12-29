from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QTest

from mediaforge.batch_widgets import StepLine
from mediaforge.models import MediaInfo, Job, VideoOptions, ImageOptions, LiveOptions
from mediaforge.motion import Motion
from mediaforge.output_summary import expected_bytes, source_lines, output_lines
from mediaforge.simple import QuickDialog


def test_filter_confirm_and_cancel_drop(qt_app, tmp_path):
    paths = [tmp_path / f'第 {i} 张.png' for i in range(6)]
    jobs = [Job(p,info=MediaInfo(p,'image',100,20,20)) for p in paths]
    d = QuickDialog(jobs, {})
    d.set_prefix('成品')
    d.show()
    emitted = []
    d.confirmed.connect(emitted.append)
    d.form.store.edit('image','format','webp')
    d.name.setText('测试')
    d.review.click()
    s = d.selection
    s.none.click()
    assert not s.apply.isEnabled()
    s.search.setText('第 3')
    assert s.filtered.rowCount() == 1
    s.all.click()
    s.search.clear()
    s.view.setCurrentIndex(s.filtered.index(4,0))
    s.view.setFocus()
    QTest.keyClick(s.view, Qt.Key_Space)
    assert s.model.checked == {3,4}
    d.submit()
    assert not emitted
    s.apply.click()
    assert d.jobs == jobs[3:5] and len(jobs)==6
    assert '成品' in d.hint.text() and d.name.text() == '测试'
    d.review.click()
    s.none.click()
    QTest.keyClick(d, Qt.Key_Escape)
    assert d.isVisible() and d.jobs == jobs[3:5] and d.pages.currentIndex() == 0
    d.review.click()
    assert s.model.checked == {3,4}
    s.back.click()
    d.confirm.click()
    assert len(emitted)==1 and [i.job for i in emitted[0].items] == jobs[3:5]
    assert emitted[0].items[0].parameters.format=='webp'


def test_mixed_review_restores_settings_and_does_not_intercept_quit(qt_app, tmp_path):
    p = tmp_path / '图片.png'
    v = tmp_path / '视频.mov'
    jobs = [Job(p,info=MediaInfo(p,'image',70,200,90)), Job(v,info=MediaInfo(v,'video',40,30,40))]
    d = QuickDialog(jobs,{})
    d.show()
    d.form.store.edit('video','format','mkv')
    d.open_selection()
    s = d.selection
    s.search.setText('mov')
    s.none.click()
    s.apply.click()
    assert d.form.kinds=={'image'}
    d.open_selection()
    s.all.click()
    s.apply.click()
    assert d.form.kinds == {'image','video'}
    assert d.form.options()['video'].format == 'mkv'
    d.name.setText('NUL')
    d.submit()
    assert d.error.isVisible() and d.confirm.isEnabled()
    d.open_selection()
    assert d.close() and not d.isVisible()


def test_single_and_group_projections_are_honest():
    info = MediaInfo(Path('no-audio.mp4'),'video',2048576,1920,1080,10,fps=30,video_codec='hevc')
    setting = VideoOptions(mode='bitrate',bitrate=1000)
    assert expected_bytes(info,setting) == 1300000
    assert '无音轨' in ''.join(output_lines(info,setting))
    info = replace(info,audio_codec='aac',audio_bitrate=64000)
    assert expected_bytes(info,replace(setting,audio_codec='copy')) == 1383200
    assert expected_bytes(info,replace(setting,audio_codec='none')) == 1300000
    assert expected_bytes(info,setting) == 1466400
    assert expected_bytes(info,replace(setting,mode='quality')) is None
    assert expected_bytes(replace(info,audio_bitrate=0),replace(setting,audio_codec='copy')) is None
    assert 'AAC 64 kbps' in ''.join(source_lines(info))
    live = replace(info,kind='live',metadata={'video_width':480,'video_height':640})
    options = LiveOptions(mode='both',format='png',video=setting,target_bytes=500000)
    result = '\n'.join(output_lines(live,options))
    assert 'PNG' in result and '原始 MOV' in result and '整组体积上限' in result
    result = '\n'.join(output_lines(live,replace(options,video_copy=False)))
    assert '480 × 640' in result and '按体积控制' in result
    result = '\n'.join(output_lines(live,replace(options,mode='animation',image=ImageOptions(format='gif'),animation_fps=12)))
    assert 'GIF' in result and '12 fps' in result and 'MP4' not in result and 'kbps' not in result


def test_motion_reverses_and_only_allows_back_navigation(qt_app):
    motion = Motion(qt_app)
    step = StepLine(motion)
    step.resize(590,40)
    step.show()
    QTest.qWait(20)
    called = []
    step.previous.connect(lambda: called.append(True))
    step.set_step(1,True)
    QTest.qWait(40)
    assert 0 <= step.phase <= 1
    QTest.mouseClick(step,Qt.LeftButton,pos=QPoint(13,16))
    assert len(called) == 1
    step.set_step(0)
    step.set_step(2)
    motion.set_reduced(True)
    assert step.phase == 2 and not motion.animations
    QTest.mouseClick(step,Qt.LeftButton,pos=QPoint(13,16))
    assert len(called)==1
    step.close()
