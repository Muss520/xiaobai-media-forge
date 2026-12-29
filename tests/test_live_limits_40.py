"""Group size limits must work with a transcoded movie as well as MOV copy."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import threading

from PIL import Image
import pytest

from mediaforge.images import ImageBudgetError
from mediaforge.live import process_live, photo_allowances
from mediaforge.models import ImageOptions, VideoOptions, LiveOptions, Job
from mediaforge.probe import probe
from mediaforge.video import target_bitrate, minimum_video_bytes

REF = Path(__file__).parent/'artifacts/live-reference'


def test_dual_video_budget_upper_bound_and_failure_cleanup(tmp_path):
    picture, video = REF/'keyPhoto.heic', REF/'pairedVideo.mov'
    before = [sha256(p.read_bytes()).digest() for p in (picture,video)]
    opts = LiveOptions(mode='both',format='png',video_copy=False,target_bytes=440000,
        image=ImageOptions(format='png',auto_resize=True),
        video=VideoOptions(format='mp4',mode='size',target_bytes=440000,
                           resolution_preset='custom',width=300,height=300,fps=15))
    movie = probe(video)
    minimum = minimum_video_bytes(movie, opts.video)
    assert target_bitrate(movie,replace(opts.video,target_bytes=minimum))>=8
    a,b = photo_allowances(opts, movie)
    assert 0 < a <= b == opts.target_bytes-minimum
    with pytest.raises(ValueError,match='整组体积'):
        photo_allowances(replace(opts,target_bytes=minimum),movie)
    job=Job(picture,inputs=(picture,video))
    dest=tmp_path/'旅拍与影像'
    dest.mkdir()
    with pytest.raises(ImageBudgetError):
        process_live(job,replace(opts,image=replace(opts.image,auto_resize=False)),dest,threading.Event(),lambda value:None)
    assert not list(dest.iterdir()) and not list(tmp_path.glob('*.partial'))
    result=process_live(job,opts,dest,threading.Event(),lambda value:None)
    assert len(result)==2 and sum(p.stat().st_size for p in result)<=opts.target_bytes
    with Image.open(result[0]) as saved:
        saved.load()
        assert saved.format=='PNG' and saved.width<probe(picture).width
    clip=probe(result[1])
    assert clip.video_codec=='h264' and clip.audio_codec=='aac' and max(clip.width,clip.height)<=300
    assert abs(clip.fps-15)<.2 and abs(clip.duration-movie.duration)<.25
    assert [sha256(p.read_bytes()).digest() for p in (picture,video)] == before


def test_transcode_only_changes_are_shown_and_sync(qt_app):
    from mediaforge.simple import QuickForm
    f=QuickForm()
    panel=f.store.panels['live']
    f.set_kinds({'live'})
    def edit(key, value):
        f.store.edit('live',key,value)
        return panel.snapshot()
    edit('mode','both')
    edit('video_output','mp4')
    edit('video.quality',17)
    assert panel.is_custom and '质量 17' in f.rows['live'][6].text()
    limit = edit('target_bytes',1200000)
    assert limit.video.mode=='size' and '整组体积上限' in f.rows['live'][6].text()
    assert not panel.video_panel.bitrate.isEnabled()
    manual = edit('video.mode','bitrate')
    assert manual.target_bytes == manual.video.target_bytes == 0
    assert '整组体积上限' not in f.rows['live'][6].text()
    edit('mode','animation')
    f.more.setChecked(True)
    assert not f.advanced_controls['live','animation_fps'].isHidden()
    edit('animation_fps',12)
    assert '12 fps' in panel.custom_summary.text()
    edit('mode','both')
    edit('video_output','original_mov')
    assert 'MOV 原样保留' in panel.custom_summary.text()
    assert not f.advanced_controls['live','video.fps'].isEnabled()
    assert f.advanced_controls['live','animation_fps'].isHidden()
    edit('video_output','mkv')
    assert f.advanced_controls['live','video.fps'].isEnabled()
    assert '原始 MOV' not in f.advanced_controls['live','video.fps'].toolTip()
    f.close()


def test_task_summary_uses_only_actual_settings(qt_app):
    from mediaforge.task_details import TaskDetails, parameter_details
    from mediaforge.output_summary import output_lines
    from mediaforge.models import MediaInfo
    opts=LiveOptions(mode='both',format='png',image=ImageOptions(format='png'))
    info=MediaInfo(Path('a.livp'),'live',1020304,800,600)
    d=TaskDetails()
    d.setText('\n'.join(['a.livp','800 × 600',*output_lines(info,opts),*parameter_details(opts)]))
    assert 'bytes' not in d.output.full_text and '原始 MOV' in d.output.full_text
    assert '平均码率' not in d.text() and '质量' not in d.text()
    assert 'PNG 压缩级别' in d.text()
    d.close()
