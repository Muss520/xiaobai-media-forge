"""Predict effective per-file settings using the same display bounds as the encoders."""
from dataclasses import replace
from .models import LiveOptions, VideoOptions, human_size
from .resolution import resolve_options


def stream_rates(info):
    def bitrate(bps):
        return f'{round(bps / 1000)} kbps' if bps else '码率未知'
    audio = f'音频 {info.audio_codec.upper()} {bitrate(info.audio_bitrate)}' if info.audio_codec else '无音轨'
    return f'{info.video_codec.upper() or "编码未知"} {bitrate(info.video_bitrate)} · {audio}'


def frame_rate(fps):
    return f'{fps:.3f}'.rstrip('0').rstrip('.') + ' fps' if fps else '帧率未知'


def source_lines(info):
    line = f'{info.width} × {info.height}  /  {human_size(info.size)}'
    if info.duration:
        line += f'  /  {info.duration:.2f} 秒'
    if info.frames > 1:
        line += f'  /  {info.frames} 帧'
    lines = [line]
    if info.kind in ('video', 'live'):
        description = ''
        if info.kind == 'live':
            meta = info.metadata
            description = f'{meta.get("video_width","未知")} × {meta.get("video_height","未知")} · '
            if meta.get('video_size'):
                description += human_size(meta['video_size']) + ' · '
        lines.append('原始视频：' + description + frame_rate(info.fps) + ' · ' + stream_rates(info))
    return lines


def expected_bytes(info, video):
    """No pseudo-estimate for an unknown source rate, constant quality or a size ceiling."""
    if video.remux or video.mode != 'bitrate' or video.target_bytes or info.duration <= 0:
        return None
    bps = video.bitrate * 1000
    if info.audio_codec and video.audio_codec != 'none':
        if video.audio_codec == 'copy':
            if not info.audio_bitrate:
                return None
            bps += info.audio_bitrate
        else:
            bps += video.audio_bitrate * 1000
    return round(bps * info.duration / 8 * 1.04)


def _video(info, setting, budget=False):
    if setting.remux:
        return f'{setting.format.upper()} · {info.width} × {info.height} · 直接封装'
    effective = resolve_options(info, setting)
    fps = frame_rate(setting.fps or info.fps)
    rate = ('按体积控制' if budget or setting.target_bytes or setting.mode == 'size' else
            f'{setting.bitrate} kbps' if setting.mode == 'bitrate' else f'质量 {setting.quality}')
    audio = ('无音轨' if not info.audio_codec else '移除音频' if setting.audio_codec == 'none' else
             '保留原音频' if setting.audio_codec == 'copy' else
             f'{setting.audio_codec.upper()} {setting.audio_bitrate} kbps')
    return (f'{setting.format.upper()} · {effective.width} × {effective.height}（偶数对齐）'
            f' · {setting.codec.upper()} · {fps} · {rate} · {audio}')


def _photo(info, setting):
    effective = resolve_options(info, setting)
    description = f'{setting.format.upper()} · {effective.width} × {effective.height}'
    if setting.format in ('png','apng','bmp','tiff') or (setting.format == 'webp' and setting.lossless):
        return description + ' · 无损压缩' if setting.format in ('png','apng','webp') else description
    if setting.format in ('jpg','jpeg','webp','avif','heic'):
        description += f' · 质量 {setting.quality}'
    return description


def output_lines(info, options):
    settings = options
    estimate = None
    target = options.target_bytes
    group = isinstance(options, LiveOptions) and options.mode in ('both', 'preserve')
    if isinstance(options, LiveOptions):
        meta = info.metadata
        video = replace(info, kind='video', width=meta.get('video_width') or info.width,
                        height=meta.get('video_height') or info.height,
                        sample_aspect_ratio=meta.get('video_sar') or '1/1')
        if options.mode == 'video':
            settings = options.video
            info = video
        else:
            settings = options.image
    if group:
        copy = options.mode == 'preserve' or options.video_copy
        picture = settings if options.mode == 'preserve' else replace(settings, format=options.format)
        container = options.format.upper() + '  /  ' if options.mode == 'preserve' else ''
        lines = ['输出：' + container + _photo(info, picture)]
        if copy:
            lines.append('视频：原始 MOV · 不转码')
        else:
            lines.append('视频：' + _video(video, options.video, bool(target)))
    elif isinstance(settings, VideoOptions):
        lines = ['输出：' + _video(info, settings, bool(target))]
        estimate = expected_bytes(info, settings)
    elif isinstance(options, LiveOptions) and options.mode == 'animation':
        fps = frame_rate(min(30, options.animation_fps or video.fps or 15))
        lines = ['输出：' + _photo(video, settings) + ' · 动图 · ' + fps]
    else:
        lines = ['输出：' + _photo(info, settings)]
    if target:
        lines.append(('整组体积上限 ' if group else '体积上限 ') + human_size(target))
    elif estimate:
        lines.append(f'预计体积约 {human_size(estimate)}，以导出文件为准')
    else:
        lines.append('最终体积以导出文件为准')
    return lines
