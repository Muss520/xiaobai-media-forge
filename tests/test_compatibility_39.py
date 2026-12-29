import tempfile
from pathlib import Path
from threading import Event

import pytest

from mediaforge import paths, video
from mediaforge.models import VideoOptions


def test_startup_uses_profile_when_portable_directory_cannot_be_written(tmp_path, monkeypatch):
    install = tmp_path / 'MediaForge'
    install.mkdir()
    # A file occupying the required directory reproduces the startup write failure
    # on all test hosts, independent of the privileges of the test process.
    (install / 'data').write_text('leave in place')
    monkeypatch.setattr(paths, 'app_home', lambda: install)
    monkeypatch.setattr(paths, '_runtime_locations', {})
    monkeypatch.setattr(tempfile, 'tempdir', tempfile.tempdir)
    for variable in ('TEMP', 'TMP'):
        monkeypatch.setenv(variable, str(tmp_path))
    profile = tmp_path / 'profile'
    monkeypatch.setenv('LOCALAPPDATA', str(profile))

    assert paths.setup_paths() == install
    runtime = paths.runtime_home(install)
    assert runtime.is_relative_to(profile)
    assert paths.output_home(install).is_dir()
    assert paths.documents_home() == install / 'docs'
    assert (install / 'data').read_text() == 'leave in place'


@pytest.mark.parametrize('mode', ['quality', 'size'])
def test_hardware_failure_retries_with_identical_cpu_options(tmp_path, monkeypatch, mode):
    calls = []
    destination = tmp_path / 'output.mp4'
    options = VideoOptions(encoder='nvenc', mode=mode, target_bytes=200000)
    cancel = Event()

    def encode(info, parameters, output, event, progress):
        calls.append((parameters, output, event))
        if parameters.encoder == 'nvenc':
            raise video.EncodingError('device unavailable during encoding')
        output.write_bytes(b'encoded')
        return output

    monkeypatch.setattr(video, '_encode_video', encode)
    assert video.process_video(None, options, destination, cancel, lambda progress: None) == destination
    from dataclasses import replace
    assert calls == [(options, destination, cancel), (replace(options, encoder='cpu'), destination, cancel)]
