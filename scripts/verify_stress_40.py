"""Repeatable Windows queue exercise using disposable local pictures only."""
import json
from pathlib import Path
import sys
import time
from tempfile import TemporaryDirectory

from project_layout import RUN, DOCS, VERSION
from PIL import Image
from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from mediaforge.controller import AppController


def run(count):
    app = QApplication([])
    result = {'version':VERSION, 'files':count, 'platform': app.platformName()}
    with TemporaryDirectory(dir=RUN/'temp',prefix='stress40-') as scratch:
        root=Path(scratch)
        source=root/'测试素材 · 城市与风景'
        source.mkdir()
        files=[]
        for i in range(count):
            folder=source/('相册 '+str(i%4))
            folder.mkdir(exist_ok=True)
            file = folder/f'中文文件名 · 风景 {i}.png'
            Image.new('RGB',(120,80),(i%255,23,61)).save(file)
            files.append(file)
        expected={p:p.read_bytes() for p in files}
        controller=AppController(app,root/'prefs.json',quit_application=False,safe_mode=True)
        w=controller.window
        w.show()
        QTest.qWait(120)
        page=w.simple_page
        pulse=[]
        timer=QTimer(interval=15)
        timer.timeout.connect(lambda:pulse.append(time.monotonic()))
        timer.start()

        def measure(name,launch,ready):
            pulse.clear()
            start=time.monotonic()
            pulse.append(start)
            launch()
            while not ready() and time.monotonic()-start<200:
                QTest.qWait(6)
                time.sleep(.001)
            pulse.append(time.monotonic())
            assert ready(),name+' timeout'
            result[name]={'seconds':round(pulse[-1]-start,3),'ticks':len(pulse)-2,
                          'longest_tick_ms':round(max(b-a for a,b in zip(pulse,pulse[1:]))*1000)}
            print(name,result[name],flush=True)

        try:
            measure('import',lambda:w.add_files([source,*files[:6]]),lambda:not w.inspectors)
            assert page.list.count()==count
            page.search.setText('风景')
            page.list.selectAll()
            page.select_scope()
            assert len(page.form.media_jobs)==count
            pause_done=False
            def ready():
                nonlocal pause_done
                worker=controller.active_worker
                if worker and not pause_done:
                    if worker.waiting:
                        pause_done=True
                        worker.set_paused(False)
                    elif not worker.paused:
                        worker.set_paused(True)
                return bool(controller.history and not worker and not controller.checks)
            measure('export',page.start,ready)
            jobs=page.batch_jobs
            assert len(jobs)==count and all(j.status=='完成' and j.progress==100 for j in jobs)
            assert pause_done
            result['pause_resume']=True
            result['duplicate_exclusion']=True
            assert len({j.output for j in jobs})==count
            assert len({j.output.parent for j in jobs})==4
            for job in jobs:
                assert job.output.parent.parent==job.path.parent
                assert job.path.read_bytes()==expected[job.path]
                with Image.open(job.output) as picture:
                    assert picture.size==(120,80) and picture.format=='JPEG'
                    picture.load()
            result['decoded']=len(jobs)
            result['four_groups']=True
            result['originals_unchanged']=True
            result['passed']=True
        finally:
            timer.stop()
            controller.request_exit()
            app.processEvents()
    DOCS.mkdir(exist_ok=True)
    (DOCS/(VERSION.rsplit('.',1)[0]+'_批量压力.json')).write_text(json.dumps(result,indent=2),encoding='utf-8')
    print('Batch test passed',count)


if __name__=='__main__':
    run(int(sys.argv[1]) if len(sys.argv)>1 else 500)
