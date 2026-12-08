"""0.9.7: ffmpeg concat lists must survive an apostrophe in the project path. The list line is
`file '<path>'`; an unescaped ' in a folder like "Tom's video" ended the quoted string, so the
test-render preview and the joined master failed after every scene had rendered (dogfood of the
installed 0.9.6, 2026-12-08). Real ffmpeg on purpose: only ffmpeg can say it accepts the list."""
import os
import shutil
import subprocess

import pytest

from motion_pipeline import audio_mux

pytestmark = pytest.mark.skipif(not shutil.which('ffmpeg'), reason='ffmpeg not on PATH')


def _clip(path, seconds=0.5, fps=30):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                    f'testsrc=size=160x90:rate={fps}:duration={seconds}',
                    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', path], check=True)


def _frames(path):
    return int(subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v',
                               '-show_entries', 'stream=nb_read_frames', '-of', 'csv=p=0', path],
                              capture_output=True, text=True, check=True).stdout.strip())


@pytest.fixture
def quoted_dir(tmp_path):
    d = tmp_path / "Tom's video"
    d.mkdir()
    return str(d)


def test_preview_concat_accepts_an_apostrophe_in_the_path(quoted_dir):
    a, b = os.path.join(quoted_dir, 'scene_a.mov'), os.path.join(quoted_dir, 'scene_b.mov')
    _clip(a)
    _clip(b)
    out = os.path.join(quoted_dir, 'default_preview.mp4')
    audio_mux.preview([a, b], out)                     # raised RuntimeError (ffmpeg 254) on 0.9.6
    assert _frames(out) == 30, 'preview must hold both scenes'


def test_joined_master_concat_accepts_an_apostrophe_in_the_path(quoted_dir):
    a, b = os.path.join(quoted_dir, 'scene_a.mov'), os.path.join(quoted_dir, 'scene_b.mov')
    _clip(a)
    _clip(b)
    scenes = [{'file': a, 'start': 0.0, 'end': 0.5}, {'file': b, 'start': 0.5, 'end': 1.0}]
    ok, frames = audio_mux.join(scenes, os.path.join(quoted_dir, 'full.mov'), None, [])
    assert ok and frames == 30, (ok, frames)            # (False, -1) on 0.9.6
