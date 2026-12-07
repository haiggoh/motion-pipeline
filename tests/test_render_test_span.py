"""0.9.3 SLOW real render: --render-test of a span longer than test mode's 60-frame default must
come out whole — round(span*fps) video frames, and a video track as long as its audio
(dogfood 0.9.2: a 3.85 s span gave 60 frames = 1.0 s of video under 3.85 s of audio)."""
import glob
import json
import os
import subprocess
import sys

import pytest
from projfix import ROOT, make_project
from render_env import render_env_or_skip

pytestmark = [pytest.mark.slow, pytest.mark.real_render]


def _probe(path, stream):
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', stream, '-count_frames',
                        '-show_entries', 'stream=nb_read_frames,duration', '-of', 'json', path],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)['streams'][0]


def test_render_test_renders_the_whole_span(tmp_path):
    env = render_env_or_skip()
    pd = make_project(tmp_path / 'p')
    fps = json.load(open(os.path.join(pd, 'project.json')))['fps']
    S, E = 0.0, 2.0
    assert (E - S) * fps > 60, 'the span must be longer than the 60-frame test default'
    r = subprocess.run([sys.executable, '-m', 'motion_pipeline', '--render-test', pd,
                        '--section', 'Welcome', '--from', str(S), '--to', str(E)],
                       capture_output=True, text=True, env=env, cwd=ROOT)
    assert r.returncode == 0, (r.stdout + r.stderr)[-2000:]
    masters = glob.glob(os.path.join(pd, 'scratch', 'ai-test', '*.mov', 'scene_*.mov'))
    assert len(masters) == 1, masters
    v = _probe(masters[0], 'v:0')
    assert int(v['nb_read_frames']) == round((E - S) * fps), v
    a = _probe(masters[0], 'a:0')
    assert abs(float(v['duration']) - float(a['duration'])) < 2 / fps, (v, a)
