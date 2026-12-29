"""4.0 product checks for batch control, metadata copies and cross-PC recovery."""
import hashlib
import json
from pathlib import Path
import threading
import time
from types import SimpleNamespace

import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from mediaforge.controller import AppController
from mediaforge.models import Job, ImageOptions
from mediaforge.workflow import make_request


def wait_for(predicate, timeout=15):
    deadline = time.monotonic()+timeout
    while not predicate() and time.monotonic() < deadline:
        QTest.qWait(8)
        time.sleep(.002)
    assert predicate()


def image(path):
    original = Image.new('RGB', (42,30), 'navy')
    tags = Image.Exif()
    tags[315] = 'Original'
    original.save(path, exif=tags)
    return Job(path)


@pytest.fixture
def controller(qt_app, tmp_path):
    c = AppController(qt_app, settings_path=tmp_path/'prefs.json',quit_application=False,safe_mode=True)
    c.window.show()
    yield c
    c.request_exit()
    wait_for(lambda: not c.active_worker and not c.checks and not c.window.inspectors)
    QTest.qWait(120)


def test_safe_mode_does_not_change_preferences_and_qt_uses_own_plugins(controller, tmp_path):
    from mediaforge.compatibility import prepare_qt
    c = controller
    assert not c.window.hardware_enabled and not c.pet.isVisible() and not c.sounds.effects
    c.window.settings_path.write_bytes(b'{"damaged":')
    c.window.save_settings()
    assert c.window.settings_path.read_bytes() == b'{"damaged":'
    env = dict(QT_STYLE_OVERRIDE='foreign', QT_QPA_PLATFORM='foreign', QT_SCALE_FACTOR='3')
    with pytest.raises(RuntimeError, match='qwindows'):
        prepare_qt(True,bundle=tmp_path,environment=env)
    plugin = tmp_path / 'PySide6/plugins/platforms/qwindows.dll'
    plugin.parent.mkdir(parents=True)
    plugin.touch()
    prepare_qt(True,bundle=tmp_path,environment=env)
    assert env['QT_QPA_PLATFORM']=='windows' and env['QT_OPENGL']=='software'
    assert Path(env['QT_QPA_PLATFORM_PLUGIN_PATH'])==plugin.parent
    assert 'QT_SCALE_FACTOR' not in env and 'QT_STYLE_OVERRIDE' not in env


def test_broken_one_setting_and_moved_default_do_not_break_other_settings(tmp_path,qt_app):
    from mediaforge.window import MainWindow
    from mediaforge.paths import output_home
    cfg = tmp_path / 'settings.json'
    cfg.write_text(json.dumps(dict(output='Z:/old/output',output_is_default=True,video=[1],
                 desktop={'quick':{'live':{'video_format':[]}},'position':[0,2**90]},
                 image=dict(format='png',quality=71))))
    w = MainWindow(cfg)
    w.hardware_enabled = False
    try:
        assert w.panels['image'].snapshot().format=='png'
        assert Path(w.output.text())==output_home()
        assert 'position' not in w.desktop_preferences
        assert w.desktop_preferences['quick']['live']['video_format']=='original_mov'
        explicit = str(tmp_path/'指定路径')
        w.output.setText(explicit)
        assert w.save_settings()
        assert not json.loads(cfg.read_text(encoding='utf-8'))['output_is_default']
        w.output.clear()
        w.load_settings()
        assert w.output.text()==explicit
    finally:
        w.close()


def test_self_check_report_has_no_user_paths_and_stays_local(tmp_path):
    from mediaforge.system_check import check_system
    from mediaforge.paths import prepare_runtime
    prepare_runtime(tmp_path,tmp_path/'out')
    invalid = tmp_path / '用户私有目录'
    invalid.write_bytes(b'keep')
    reports = []
    check_system(invalid,threading.Event(),reports.append,root=tmp_path)
    assert len(reports)==7
    assert [result.name for result in reports if not result.ok]==['专业模式指定目录'],reports
    assert not any(str(tmp_path) in r.line() or invalid.name in r.line() for r in reports)
    assert not list((tmp_path/'temp').iterdir()) and invalid.read_bytes()==b'keep'


def test_long_names_collisions_and_64_bit_size(tmp_path,qt_app):
    from mediaforge.paths import bounded_stem,reserve_named
    from mediaforge.queue import BatchWorker
    base = '样本📷'*90
    assert bounded_stem(base)!=bounded_stem(base+'x')
    assert len(bounded_stem(base).encode('utf-16-le'))<=350
    one = reserve_named(tmp_path,base,'.jpg')
    one.write_bytes(b'keep')
    two = reserve_named(tmp_path,base,'.jpg')
    assert one!=two and one.read_bytes()==b'keep'
    job=Job(one,output_size=6*1024**3)
    worker = BatchWorker([job],ImageOptions(),tmp_path)
    results=[]
    worker.updated.connect(lambda *args:results.append(args[-1]))
    worker.notify(job)
    assert results==[job.output_size]


def test_escape_during_preflight_and_bulk_warnings(controller,tmp_path,monkeypatch):
    from mediaforge import preflight
    def slow(request,cancel,inspect_media=True):
        time.sleep(.12)
        return []
    monkeypatch.setattr(preflight,'inspect_request',slow)
    files = [image(tmp_path/'一.png'),image(tmp_path/'二.png')]
    req = make_request(files, {'image':ImageOptions()},'批次')
    controller.window.simple_page.set_step(2)
    controller.submit_request(req)
    card = controller.checks[0]
    card.show()
    QTest.keyClick(card,Qt.Key_Escape)
    wait_for(lambda: not controller.checks)
    assert not controller.active_worker and not (tmp_path/'批次').exists()
    assert controller.window.simple_page.step==1
    monkeypatch.setattr(preflight,'inspect_request',lambda request,cancel:
        [preflight.Finding(j.id,'相同的失败原因','input',blocking=True) for j in files])
    controller.submit_request(req)
    wait_for(lambda:controller.checks and controller.checks[0].details_ready)
    text=controller.checks[0].body.toPlainText()
    assert text.count('相同的失败原因')==1 and all(j.path.name in text for j in files)
    controller.cancel_all()
    wait_for(lambda:not controller.checks)


def test_queue_order_one_cancel_no_duplicate_and_history(controller,tmp_path,monkeypatch):
    from mediaforge import queue
    from mediaforge.images import check_cancel
    real = queue.process_image
    gate = threading.Event()
    started = threading.Event()
    order = []
    def hold(info, options, dest, cancel, progress):
        order.append(info.path.name)
        started.set()
        while not gate.wait(.01):
            check_cancel(cancel)
        return real(info, options, dest, cancel, progress)
    monkeypatch.setattr(queue, 'process_image', hold)
    batches = [make_request([image(tmp_path/f'{i}.png')],{'image':ImageOptions()},f'组{i}') for i in range(4)]
    for plan in batches:
        controller.enqueue(plan)
    controller.enqueue(batches[0])
    wait_for(started.is_set)
    controller.show_tasks()
    dialog = controller.task_center
    controller.show_tasks()
    assert controller.task_center is dialog and dialog.listing.count()==3
    dialog.listing.setCurrentRow(2)
    dialog.earlier.click()
    assert list(controller.pending)==[batches[1],batches[3],batches[2]]
    dialog.listing.setCurrentRow(2)
    dialog.remove.click()
    assert batches[2].items[0].job.status=='已取消'
    dialog.listing.setCurrentRow(1)
    dialog.earlier.click()
    gate.set()
    wait_for(lambda: not controller.active_worker and not controller.pending)
    assert order==['0.png','3.png','1.png']
    dialog.refresh()
    assert dialog.history.count()==3 and not (tmp_path/'组2').exists()
    output=controller.history[-1][1][0].output
    batches[0].items[0].job.output=None
    assert controller.history[-1][1][0].output==output
    dialog.clear_history()
    assert not controller.history and output.exists()
    dialog.close()
    assert controller.task_center is None


def test_two_metadata_edits_clear_originals_and_drafts(tmp_path,qt_app):
    from mediaforge.info_batch import copies_request
    from mediaforge.metadata import media_fingerprint,read_metadata
    from mediaforge.queue import BatchWorker
    originals=[image(tmp_path/f'照片 {i}.jpg') for i in range(2)]
    hashes=[hashlib.sha256(j.path.read_bytes()).hexdigest() for j in originals]
    page=SimpleNamespace(clear_states={},supplements={},drafts={},window=None,
        edits={j.id:{(0,'IFD0:Artist'):f'New{i}'} for i,j in enumerate(originals)},
        records={j.id:[{'IFD0:Artist':'Original'}] for j in originals})
    page.drafts[(originals[0].id,0,'IFD0:Artist')]='draft'
    with pytest.raises(ValueError,match='草稿'):
        copies_request(page,originals)
    cancel=threading.Event()
    for clearing in [True,False]:
        if not clearing:
            page.drafts.clear()
        request=copies_request(page,originals,clear_only=clearing)
        worker=BatchWorker.from_request(request)
        worker.run()
        assert all(job.status=='完成' for job in worker.jobs), [j.error for j in worker.jobs]
        assert len({job.output.parent for job in worker.jobs})==1
        for i,copy in enumerate(worker.jobs):
            assert read_metadata(copy.output,cancel).get('IFD0:Artist')==(None if clearing else f'New{i}')
            assert media_fingerprint(copy.output,cancel)==media_fingerprint(originals[i].path,cancel)
    assert hashes==[hashlib.sha256(j.path.read_bytes()).hexdigest() for j in originals]


def test_close_immediately_during_check_stops_background_work(controller,monkeypatch):
    from mediaforge import system_check
    monkeypatch.setattr(system_check,'check_system',lambda folder, cancel, emit: cancel.wait(2))
    controller.open_checkup()
    dialog=controller.check_dialog
    controller.open_checkup()
    assert controller.check_dialog is dialog
    dialog.close()
    wait_for(lambda:not dialog.worker.isRunning())
    assert dialog.worker.cancel_event.is_set()


def test_explorer_drop_to_already_open_instance(tmp_path,qt_app):
    from mediaforge.controller import SingleInstance
    example = tmp_path / '中文 组' / '大图.png'
    example.parent.mkdir()
    image(example)
    main = SingleInstance(tmp_path)
    forwarded, activated = [], []
    main.files_requested.connect(forwarded.append)
    main.activated.connect(lambda:activated.append(True))
    try:
        other = SingleInstance(tmp_path, paths=[example])
        assert main.primary and not other.primary
        wait_for(lambda: forwarded or activated,timeout=3)
        assert forwarded == [[example]] if main.allow_forwarding else activated
        other.close()
    finally:
        main.close()


def test_info_mode_manage_remove_and_empty_landing(controller,tmp_path):
    window = controller.window
    window.set_ui_mode('information',False)
    page = window.information_page
    assert page.drop.isVisible() and page.surface.isHidden()
    jobs=[image(tmp_path/f'元数据{i}.jpg') for i in range(3)]
    page.jobs = jobs[:]
    for j in jobs:
        page.records[j.id] = [{'IFD0:Artist':'Original'}]
        page.files.addItem(j.path.name)
    page.files.setCurrentIndex(1)
    page.remove_current()
    assert page.jobs == [jobs[0],jobs[2]]
    assert page.files.count()==2 and page.job is jobs[2]
    page.remove_current(True)
    assert not page.jobs and page.drop.isVisible() and not page.records
    assert all(j.path.exists() for j in jobs)


def test_scrolling_over_parameter_controls_preserves_values(qt_app):
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QComboBox, QSpinBox, QSlider
    from mediaforge.motion import ScrollGuard
    guard = ScrollGuard(qt_app)
    qt_app.installEventFilter(guard)
    try:
        for control in (QComboBox(), QSpinBox(), QSlider()):
            if isinstance(control,QComboBox):
                control.addItems(['first','second','third'])
                control.setCurrentIndex(1)
                value = control.currentIndex
            else:
                control.setValue(1)
                value = control.value
            control.show()
            control.setFocus()
            qt_app.processEvents()
            event=QWheelEvent(QPointF(10,10),QPointF(10,10),QPoint(),QPoint(0,120),
                              Qt.NoButton,Qt.NoModifier,Qt.NoScrollPhase,False)
            qt_app.sendEvent(control,event)
            assert value()==1 and not event.isAccepted()
            control.close()
    finally:
        qt_app.removeEventFilter(guard)


def test_only_retry_matching_failure_and_isolate_original_request(controller,tmp_path,monkeypatch):
    from PySide6.QtWidgets import QPushButton
    items = [image(tmp_path/f'limit{i}.jpg') for i in range(3)]
    request=make_request(items,{'image':ImageOptions(target_bytes=300)})
    for j,reason in zip(items,['target_size','permission','input_or_parameters']):
        j.status='失败'
        j.error_category=reason
    requests=[]
    monkeypatch.setattr(controller,'submit_request',requests.append)
    controller.show_result(request,0,3,0)
    button=next(b for b in controller.feedback.findChildren(QPushButton) if '取消体积上限' in b.text())
    button.click()
    (retry,)=requests
    assert [item.job.id for item in retry.items]==[items[0].id]
    assert retry.items[0].parameters.target_bytes==retry.items[0].requested_parameters.target_bytes==0
    assert all(item.parameters.target_bytes==300 for item in request.items)


def test_parameter_unit_is_inside_control_after_resizing(controller,qt_app):
    from mediaforge.options import UnitValue
    from PySide6.QtCore import QPoint
    w = controller.window
    w.set_ui_mode('advanced',False)
    w.resize(980,640)
    for pt in (12,20,16):
        w.ui_preferences.update(font_points=pt)
        w.apply_appearance()
        QTest.qWait(30)
        controls=[v for v in w.panels['video'].findChildren(UnitValue) if v.isVisible()]
        assert controls
        for control in controls:
            unit=control.unit
            assert unit.x()>control.number.geometry().right()
            assert unit.mapTo(control,QPoint(0,0)).x()+unit.width()<=control.width()
            from PySide6.QtWidgets import QStyleOptionComboBox, QStyle
            option=QStyleOptionComboBox()
            unit.initStyleOption(option)
            space=unit.style().subControlRect(QStyle.CC_ComboBox,option,QStyle.SC_ComboBoxEditField,unit)
            assert unit.fontMetrics().horizontalAdvance(unit.currentText())+26<=unit.width()
            assert all(unit.fontMetrics().horizontalAdvance(unit.itemText(i))+2<=space.width()
                       for i in range(unit.count()))


def test_relabel_queue_button_keeps_keyboard_access(controller):
    w=controller.window
    w.resize(680,500)
    assert w.tasks_button.text()=='队列'
    assert w.queue_shortcut.key().toString()=='Ctrl+J'
    w.queue_shortcut.activated.emit()
    assert controller.task_center.isVisible()
    center=controller.task_center
    w.resize(1200,700)
    w.queue_shortcut.activated.emit()
    assert controller.task_center is center
    center.close()


def test_uniform_author_and_copyright_mixed_copies_keep_originals(qt_app,tmp_path):
    from mediaforge.info_batch import copies_request, describe_writes
    from mediaforge.metadata import media_fingerprint, read_metadata, writable_catalog
    from mediaforge.queue import BatchWorker
    files=[image(tmp_path/'夏日.jpg'),image(tmp_path/'夏日.png'),image(tmp_path/'海边.bmp')]
    cancel=threading.Event()
    before=[hashlib.sha256(j.path.read_bytes()).hexdigest() for j in files]
    page=SimpleNamespace(drafts={},edits={},supplements={},clear_states={},window=None,
        catalog=writable_catalog(cancel), records={j.id:[read_metadata(j.path,cancel)] for j in files})
    values={'author':'夏小白','copyright':'2026 小白','keywords':'风景，上海, 风景','description':'  '}
    with pytest.raises(ValueError,match='请至少'):
        copies_request(page,files,fields={})
    with pytest.raises(ValueError,match='关键词'):
        copies_request(page,files,fields={'keywords':'，、'})
    page.edits[files[0].id]={(0,'IFD0:Artist'):'My draft'}
    with pytest.raises(ValueError,match='已有修改'):
        copies_request(page,files,fields=values)
    page.edits.clear()
    request=copies_request(page,files,fields=values)
    assert '原生字段 2' in describe_writes(request) and '附件 1' in describe_writes(request)
    worker=BatchWorker.from_request(request)
    worker.run()
    assert all(j.status=='完成' for j in worker.jobs),[j.error for j in worker.jobs]
    for index,job in enumerate(worker.jobs):
        assert media_fingerprint(files[index].path,cancel)==media_fingerprint(job.output,cancel)
        tags=read_metadata(job.outputs[-1],cancel)
        assert tags.get('XMP-dc:Subject')==['风景','上海']
        if index<2:
            assert tags['IFD0:Artist']=='夏小白' and tags['IFD0:Copyright']=='2026 小白'
        else:
            assert tags['XMP-dc:Creator']=='夏小白' and tags['XMP-dc:Rights']=='2026 小白'
    assert [hashlib.sha256(j.path.read_bytes()).hexdigest() for j in files]==before
