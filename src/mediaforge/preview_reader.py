"""Cancellable, read-only poster and comparison frames for a single open viewer."""
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from threading import Condition, Event

from PIL import Image, ImageOps
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from .formats import IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
from .images import check_cancel
from .live import components
from .models import human_size
from .paths import tool_path
from .probe import probe, run_tool
from .workflow import job_kind


@dataclass(frozen=True)
class PreviewSource:
    key: str
    path: Path
    pair: tuple
    output: tuple
    live: bool
    motion: bool

    @classmethod
    def snapshot(cls,job):
        files = tuple(job.outputs) or ((job.output,) if job.output else ())
        return cls(job.id,job.path,tuple(job.inputs),files,job_kind(job)=='live',
                   getattr(job.parameters,'mode','')=='animation')


@dataclass(frozen=True)
class PreviewFrame:
    pixels: QImage
    description: str
    length: float = 0
    frames: int = 1
    position: str = ''


def picture(path, fraction, cancel):
    check_cancel(cancel)
    with Image.open(path) as image:
        width,height=image.size
        offset=int(bool(image.info.get('default_image')))
        frames=max(1,getattr(image,'n_frames',1)-offset)
        if frames>1 and image.format not in ('PNG','WEBP','GIF'):
            raise ValueError('不支持多页图片预览')
        index=round(fraction*(frames-1))
        if frames==1:
            image.draft('RGB',(1800,1800))
        if index or offset:
            # Seeking from the beginning is needed for GIF frame disposal.
            for frame in range(index+offset+1):
                check_cancel(cancel)
                image.seek(frame)
        if image.getexif().get(274,1) in (5,6,7,8):
            height,width=width,height
        check_cancel(cancel)
        image.thumbnail((1800,1800),Image.Resampling.LANCZOS)
        oriented=ImageOps.exif_transpose(image).convert('RGBA')
        check_cancel(cancel)
        pixels=QImage(oriented.tobytes(),*oriented.size,QImage.Format_RGBA8888).copy()
        title=f'{path.suffix[1:].upper()}  ·  {width} × {height}  ·  {human_size(path.stat().st_size)}'
        return PreviewFrame(pixels,title,frames=frames,position=f'第 {index+1} / {frames} 帧' if frames>1 else '')


def movie(path, fraction, cancel, cache):
    if path not in cache:
        cache[path]=probe(path,cancel)
    info=cache[path]
    t=max(0.,min(fraction*info.duration,info.duration-1.1/max(1,info.fps or 24)))
    params=[tool_path('ffmpeg'),'-v','error','-nostdin','-threads','2','-filter_threads','1',
            '-ss',f'{t:.6f}','-i',str(path),'-map','0:V:0','-an','-sn','-frames:v','1',
            '-vf',"scale=w='min(1600,iw)':h='min(1600,ih)':force_original_aspect_ratio=decrease:reset_sar=1",
            '-threads','1','-c:v','png','-f','image2pipe','-']
    result=run_tool(params,timeout=25,cancel=cancel,binary=True)
    check_cancel(cancel)
    pixels=QImage.fromData(result.stdout,'PNG')
    if result.returncode or pixels.isNull():
        raise ValueError('此处无法取帧，请换一个时间点或检查素材')
    title=f'{path.suffix[1:].upper()}  ·  {info.width} × {info.height}  ·  {human_size(info.size)}'
    return PreviewFrame(pixels,title,length=info.duration,position=f'{t:.2f} / {info.duration:.2f} 秒')


def choose_part(files,video,animated=False):
    for path in files:
        suffix=path.suffix.lower()
        if suffix in VIDEO_EXTENSIONS and video:
            return path
        if (suffix in IMAGE_EXTENSIONS or suffix=='.ico') and (animated or not video):
            return path
    return None


class PreviewReader(QThread):
    # Only the most recent seek/selection is retained. No unbounded thread pool.
    ready=Signal(int,object,object,str)

    def __init__(self,parent):
        super().__init__(parent)
        self.condition=Condition()
        self.pending=None
        self.closing=False
        self.cancel=Event()

    def submit(self,serial,source,video,fraction):
        with self.condition:
            self.cancel.set()
            self.pending=(serial,source,video,max(0.,min(1.,fraction)))
            self.condition.notify()

    def stop(self):
        with self.condition:
            self.closing=True
            self.pending=None
            self.cancel.set()
            self.condition.notify()

    def run(self):
        previous=None
        stack=ExitStack()
        cache={}
        try:
            while True:
                with self.condition:
                    self.condition.wait_for(lambda:self.closing or self.pending)
                    if self.closing:
                        return
                    serial,source,video,fraction=self.pending
                    self.pending=None
                    self.cancel=cancel=Event()
                original=result=None
                error=''
                try:
                    if source!=previous:
                        previous=None
                        stack.close()
                        cache.clear()
                        parts=(stack.enter_context(components(source.path,source.pair,cancel))
                               if source.live else (source.path,))
                        outputs=source.output
                        packed=next((p for p in outputs if p.suffix.lower()=='.livp'),None)
                        if packed:
                            try:
                                outputs=stack.enter_context(components(packed,(),cancel))
                            except Exception as exc:
                                check_cancel(cancel)
                                error='结果包无法读取，'+str(exc)
                                outputs=()
                        if not error:
                            previous=source
                    def read(path):
                        if not path:
                            return None
                        if path.suffix.lower() in VIDEO_EXTENSIONS:
                            return movie(path,fraction,cancel,cache)
                        return picture(path,fraction,cancel)
                    original=read(choose_part(parts,video))
                    if original is None:
                        raise ValueError('没有可预览的组件')
                    result=read(choose_part(outputs,video,source.motion)
                                if not source.motion or video else None)
                except Exception as exc:
                    if not cancel.is_set():
                        error=('结果预览不可用，' if original else '预览不可用，')+str(exc)
                if not cancel.is_set():
                    self.ready.emit(serial,original,result,error)
        finally:
            stack.close()
