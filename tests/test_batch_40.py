"""Windows-style batch workflows and reproducible failure handling."""
import csv
import hashlib
import threading
import time
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QMimeData, QUrl, Qt
from PySide6.QtTest import QTest

from mediaforge.models import ImageOptions, Job
from mediaforge.workflow import make_request


def picture(path, size=(40, 30)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new('RGB', size, 'teal').save(path)
    return path


def wait_until(predicate, seconds=15):
    limit = time.monotonic() + seconds
    while not predicate() and time.monotonic() < limit:
        QTest.qWait(10)
        time.sleep(.002)
    assert predicate()


@pytest.fixture
def desk(qt_app, tmp_path):
    from mediaforge.window import MainWindow
    w = MainWindow(tmp_path/'prefs.json')
    w.hardware_enabled = False
    w.reduce_motion.setChecked(True)
    w.show()
    try:
        yield w
    finally:
        w.close()
        wait_until(lambda: not w.inspectors and not w.busy)
        w.close()


def test_discover_sorts_deduplicates_and_skips_old_results(tmp_path):
    from mediaforge.intake import discover
    first = picture(tmp_path/'日期 空格'/'相机 2.png')
    second = picture(tmp_path/'日期 空格'/'相机 10.PNG')
    old = picture(tmp_path/'转换结果_20261002_101234_1'/'上批.png')
    custom = picture(tmp_path/'作品_20261231_131415'/'上批.png')
    picture(tmp_path/'.隐藏'/'缓存.png')
    (tmp_path/'笔记.txt').write_text('note')
    found = discover([tmp_path, first, tmp_path/'日期 空格'], threading.Event(), prefix='作品')
    assert found.paths == [first, second]
    assert found.skipped and found.duplicates
    assert discover([old, custom.parent], threading.Event()).paths == [old, custom]
    cancel = threading.Event()
    cancel.set()
    from mediaforge.images import Cancelled
    with pytest.raises(Cancelled):
        discover([tmp_path], cancel)


def test_folder_drag_selection_target_and_remove_only_from_list(desk, tmp_path):
    folder = tmp_path/'批次'
    inputs = [picture(folder/'子目录'/f'图{i:02d}.png') for i in range(12)]
    originals = [hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs]
    desk.add_files([folder, inputs[0]])
    wait_until(lambda: not desk.inspectors)
    page = desk.simple_page
    assert page.list.count() == 12
    page.search.setText('图01')
    assert sum(not page.list.item(i).isHidden() for i in range(12)) == 1
    page.list.selectAll()
    page.only_selected.click()
    assert page.step == 1 and len(page.form.media_jobs) == 1
    page.start()
    wait_until(lambda: not desk.busy)
    assert len(page.batch_jobs) == 1 and page.batch_jobs[0].status == '完成'
    assert page.list.count() == 1
    assert page.batch_jobs[0].output.exists()
    page.set_step(0)
    page.search.clear()
    page.list.clearSelection()
    page.list.selectAll()
    QTest.keyClick(page.list, Qt.Key_Delete)
    assert not desk.jobs['image'] and not desk.thumbnails
    assert desk.tables['image'].rowCount() == 0
    assert originals == [hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs]


def test_paste_respects_editors_and_dedups(desk, tmp_path):
    mime = QMimeData()
    p = picture(tmp_path/'未压缩 图.png')
    mime.setUrls([QUrl.fromLocalFile(str(p)), QUrl.fromLocalFile(str(p)), QUrl('https://example.org/a.png')])
    assert desk.import_mime(mime)
    wait_until(lambda: not desk.inspectors)
    assert len(desk.jobs['image']) == 1
    mime.setText('unrelated')
    mime.removeFormat('text/uri-list')
    assert not desk.import_mime(mime)


def test_pause_between_jobs_resume_and_cancel_while_waiting(tmp_path, qt_app):
    from mediaforge.queue import BatchWorker
    for stop in (False, True):
        jobs = [Job(picture(tmp_path/f'{stop}-{i}.png')) for i in range(3)]
        worker = BatchWorker.from_request(make_request(jobs, {'image':ImageOptions()}))
        worker.set_paused(True)
        worker.start()
        try:
            wait_until(lambda: worker.waiting)
            assert not any(j.output for j in jobs)
            if stop:
                worker.cancel()
            else:
                worker.set_paused(False)
            wait_until(lambda: not worker.isRunning())
            assert all(j.status == ('已取消' if stop else '完成') for j in jobs)
            if stop:
                assert not worker.request.items[0].folder.exists()
        finally:
            worker.cancel()
            worker.wait(10000)


def test_failed_cleanup_does_not_abort_following_items(tmp_path, monkeypatch):
    from mediaforge import queue
    from mediaforge.queue import BatchWorker
    jobs = [Job(picture(tmp_path/f'{i}.png')) for i in range(2)]
    process = queue.process_image
    def failing(info, options, dest, cancel, progress):
        if info.path == jobs[0].path:
            raise ValueError("坏文件")
        return process(info, options, dest, cancel, progress)
    original = Path.unlink
    def locked(self, *args, **kwargs):
        if self.name == '0_converted.jpg':
            raise PermissionError("文件暂被占用")
        return original(self, *args, **kwargs)
    monkeypatch.setattr(queue, 'process_image', failing)
    monkeypatch.setattr(Path, 'unlink', locked)
    worker = BatchWorker(jobs, ImageOptions(), tmp_path/'out')
    worker.run()
    assert [j.status for j in jobs] == ['失败', '完成']
    assert '坏文件' in jobs[0].error and '清理' in jobs[0].error


def test_reports_scope_size_and_excel_safety(tmp_path):
    from mediaforge.results import save_report, result_folders
    out = picture(tmp_path/'结果'/'a.png')
    jobs = [Job(tmp_path/'=1+1.png', status='失败', error='@命令\n坏文件'),
            Job(tmp_path/'a.png', output=out, output_size=out.stat().st_size, status='完成')]
    path = tmp_path/'报告.csv'
    save_report(jobs, path)
    with path.open(encoding='utf-8-sig',newline='') as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows)==2
    assert rows[0]['文件名'].startswith("'=") and rows[0]['原因'].startswith("'@")
    assert rows[1]['输出路径']==str(out)
    assert result_folders(jobs)==[out.parent]
