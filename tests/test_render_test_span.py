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
from render_env import render_env_or_skip, require_disk_or_skip

pytestmark = [pytest.mark.slow, pytest.mark.real_render]


def _probe(path, stream):
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', stream, '-count_frames',
                        '-show_entries', 'stream=nb_read_frames,duration', '-of', 'json', path],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)['streams'][0]


def test_render_test_renders_the_whole_span(tmp_path):
    env = render_env_or_skip()
    require_disk_or_skip()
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


def _gray(mov, t):
    return subprocess.run(['ffmpeg', '-v', 'error', '-ss', f'{t:.3f}', '-i', mov, '-frames:v', '1',
                           '-vf', 'scale=192:108', '-f', 'rawvideo', '-pix_fmt', 'gray', '-'],
                          capture_output=True, check=True).stdout


def _diff(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def test_render_test_starts_at_from(tmp_path):
    """--from must move the picture: frame 0 of a 2.0-3.5 render is the scene at 2.0, not at 0
    (0.9.2 and earlier: byte-identical to t=0, mean diff 0.00)."""
    env = render_env_or_skip()
    require_disk_or_skip()
    pd = make_project(tmp_path / 'p')

    def run(S, E):
        r = subprocess.run([sys.executable, '-m', 'motion_pipeline', '--render-test', pd,
                            '--section', 'Welcome', '--from', str(S), '--to', str(E)],
                           capture_output=True, text=True, env=env, cwd=ROOT)
        assert r.returncode == 0, (r.stdout + r.stderr)[-2000:]
        return glob.glob(os.path.join(pd, 'scratch', 'ai-test', f'welcome_{S:.1f}-{E:.1f}.mov', 'scene_*.mov'))[0]
    full, part = run(0.0, 3.85), run(2.0, 3.5)
    assert _diff(_gray(full, 0.0), _gray(full, 2.0)) > 0.5, 'the scene must change between 0 and 2 s'
    # start, middle and end: a right start at the wrong SPEED (0.9.3 first try: 0..3.5 squeezed
    # into 1.5 s) must fail too, so every sample is compared with the same moment and with t itself
    for t in (0.0, 0.75, 1.45):
        p = _gray(part, t)
        same, unshifted = _diff(p, _gray(full, 2.0 + t)), _diff(p, _gray(full, t))
        assert same < unshifted / 4 and same < 0.3, (t, same, unshifted)
