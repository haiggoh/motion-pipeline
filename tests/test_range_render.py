"""0.10.0 Task 5b (issue #8 item 6): --frames S-E captures ONLY the range.

The fake hyperframes records its argv: --frames 60-89 at 60 fps must pass
--start 1.0 --end 1.5 (seconds, --end exclusive), and the master encode must NOT
carry a trim= filter (the capture is already limited). Progress totals are the
range (30, not the whole 120-frame scene), and the audio mux span recorded in
render_info.json is the range.
"""
import json
import os
import subprocess

from test_render_gates import make_bin, make_project

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENV_BIN = os.path.join(ROOT, '.venv', 'bin')

FAKE_FFMPEG = '''#!/usr/bin/env bash
echo "$@" >> "$FFMPEG_CALLS"
out="${@: -1}"
case "$out" in *.mkv|*.mp4|*.mov) : > "$out";; esac
exit 0
'''
FAKE_FFPROBE = '''#!/usr/bin/env bash
echo 3   # the fake hyperframes writes 3 PNGs
exit 0
'''


def _run_range(tmp_path, frames='60-89', fps=60):
    p = make_project(tmp_path / 'proj', duration=2.0, fps=fps)
    b, calls = make_bin(tmp_path)
    ffmpeg_log = tmp_path / 'ffmpeg-calls.log'
    for name, body in (('ffmpeg', FAKE_FFMPEG), ('ffprobe', FAKE_FFPROBE)):
        f = os.path.join(b, name)
        open(f, 'w').write(body.replace('$FFMPEG_CALLS', str(ffmpeg_log)))
        os.chmod(f, 0o755)
    env = dict(os.environ)
    env['PATH'] = b + ':' + VENV_BIN + ':' + env['PATH']
    env['MP_NODE_MODULES'] = os.path.join(ROOT, 'node_modules')
    env['MP_SKIP_CHROMA_GATE'] = '1'
    env['FFMPEG_CALLS'] = str(ffmpeg_log)
    cmd = ['bash', os.path.join(ROOT, 'tools', 'render_scene.sh'),
           '--project', p, '--variant', 'default', '--mode', 'full', '--frames', frames]
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    ff = open(ffmpeg_log).read() if ffmpeg_log.exists() else ''
    return p, r, open(calls).read(), ff


def test_range_render_passes_start_end(tmp_path):
    p, r, hf_calls, ff_calls = _run_range(tmp_path, frames='60-89', fps=60)
    assert r.returncode == 0, r.stderr[-800:]
    assert '--start 1.0' in hf_calls and '--end 1.5' in hf_calls, hf_calls
    # capture already limited: the master encode must not carry the old trim=start_frame filter
    # (audio_mux's own span trim is a different, legitimate filter)
    assert 'trim=start_frame' not in ff_calls, ff_calls


def test_range_progress_totals(tmp_path):
    p, r, hf_calls, ff_calls = _run_range(tmp_path, frames='60-89', fps=60)
    assert r.returncode == 0, r.stderr[-800:]
    assert 'progress: frame 30/30' in r.stdout, r.stdout[-800:]
    assert '/120' not in r.stdout, 'whole-scene total leaked into progress'


def test_range_audio_span(tmp_path):
    p, r, hf_calls, ff_calls = _run_range(tmp_path, frames='60-89', fps=60)
    assert r.returncode == 0, r.stderr[-800:]
    info = json.load(open(os.path.join(p, 'renders', 'default', 'render_info.json')))
    assert info['scenes'][0].get('mux') == [1.0, 1.5], info['scenes']
