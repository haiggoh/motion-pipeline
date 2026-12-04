"""Task 7b F1 (0.8.0 plan): per-style render stills — one scratch project per text style,
render frames 0-59 in test mode, extract frame 0 / 15 / 50, assert the master exists, the
landed frame differs from frame 0 (text actually appeared), non-default styles differ from
slide-up's landed frame, and the zone gate (exit 6) did not fire. The toolchain is found the
way the app finds it (tests/render_env.py) — it used to need hyperframes on PATH, so it
skipped on every gate.

Discriminant: a style whose tween_js is stubbed to empty leaves the words at their hidden
initial CSS -> the landed frame EQUALS frame 0 -> this test goes RED.
"""
import os
import subprocess

import pytest
from projfix import ROOT, make_project
from render_env import render_env_or_skip

from motion_pipeline import generate, text_styles
from motion_pipeline import project as project_mod

pytestmark = [pytest.mark.slow, pytest.mark.real_render]

FRAMES = (0, 120, 230)   # t=0 (words hidden), mid-scene, last frame of the 3.85 s scene
# NOTE: --frames 0-59 (the plan's test cap) shows only the card — gsap appends the word
# tweens after the card tweens, so words land later than 1 s. 0-230 at 60 fps covers the
# word landings, which is where the styles actually diverge.
# Style discrimination samples EVERY 5th frame (2026-12-04): styles differ only while a word is
# mid-tween (0.25-0.35 s per word), so ONE probe frame can fall between words — f120 (2.0 s) did,
# and words-appear read as "equals slide-up" (0.14) although it peaks at 4.3 elsewhere.
SWEEP = range(0, 231, 5)
STYLE_DIFF_MIN = 1.0   # measured 2026-12-04: a style forced to render as slide-up maxes at 0.513
                       # (render noise); a real style peaks at 1.2-4.3. tests/test_style_diff_checker.py
                       # pins both sides.


def max_style_diff(frames, ref, load):
    """-> (frame, diff): the LARGEST mean xor between two styles' frames over SWEEP."""
    diffs = {n: float((load(frames[n]) ^ load(ref[n])).mean()) for n in SWEEP}
    top = max(diffs, key=lambda n: diffs[n])
    return top, diffs[top]


def _render_style(base, name):
    env = render_env_or_skip()
    pd = make_project(str(base / name / 'proj'))
    p = project_mod.load(pd)
    p['text_style'] = name
    project_mod.save(pd, p)
    generate.generate(pd)
    out = os.path.join(pd, 'renders', name)
    r = subprocess.run(['bash', os.path.join(ROOT, 'tools', 'render_scene.sh'),
                        '--project', pd, '--variant', 'default', '--mode', 'test',
                        '--frames', '0-230', '--out', out],
                       capture_output=True, text=True, timeout=900, env=env)
    assert r.returncode == 0 and r.returncode != 6, (r.returncode, r.stderr[-600:])
    masters = [f for f in os.listdir(out) if f.endswith('.mov')]
    assert masters, f'no master in {out}'
    return pd, os.path.join(out, masters[0])


def _frame(master, n, dst):
    subprocess.run(['ffmpeg', '-v', 'error', '-i', master, '-vf', f'select=eq(n\\,{n})',
                    '-frames:v', '1', '-y', dst], check=True)
    return dst


def _sweep(master, dst_dir):
    """Every 5th frame in ONE decode: {n: png} for n in SWEEP."""
    os.makedirs(dst_dir, exist_ok=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-i', master, '-vf', "select='not(mod(n\\,5))'",
                    '-fps_mode', 'vfr', '-y', os.path.join(dst_dir, 's%03d.png')], check=True)  # ffmpeg 9 dropped -vsync
    got = {n: os.path.join(dst_dir, f's{i + 1:03d}.png') for i, n in enumerate(SWEEP)}
    assert all(os.path.isfile(p) for p in got.values()), f'sweep short in {dst_dir}'
    return got


@pytest.fixture(scope='module')
def stills(tmp_path_factory):
    base = tmp_path_factory.mktemp('stills')
    out = {}
    for name in sorted(text_styles.STYLES):
        _pd, master = _render_style(base, name)
        out[name] = _sweep(master, str(base / name / 'sweep'))   # FRAMES ⊂ SWEEP
    return out


@pytest.mark.parametrize('name', sorted(text_styles.STYLES))
def test_style_render_still(stills, name):
    import numpy as np
    from PIL import Image

    def a(p):
        return np.asarray(Image.open(p).convert('RGB'), dtype=np.int16)

    s = stills[name]
    f0, f120, f230 = a(s[0]), a(s[120]), a(s[230])
    assert (f0 ^ f230).mean() > 0.5, f'{name}: landed frame == frame 0 — text never appeared (tween_js empty?)'
    assert (f0 ^ f120).mean() > 0.5 or (f120 ^ f230).mean() > 0.5, f'{name}: no visible motion'
    if name != text_styles.DEFAULT:
        # the LARGEST difference from slide-up over the sweep: a real style differs while its
        # words are mid-tween; a style rendered as slide-up stays ~0 on every frame
        top, diff = max_style_diff(s, stills[text_styles.DEFAULT], a)
        assert diff > STYLE_DIFF_MIN, (f'{name}: equals slide-up on every sampled frame — style '
                                       f'not rendered (max {diff:.3f} at frame {top})')


def test_short_test_render_shows_words(tmp_path):
    """0.8.5 L0 T6: with positional tweens, a 60-frame test render (--frames 0-59, the
    render-test cap) must show the words — frame 45 differs from frame 0 in the text
    region. Pre-L0 this showed only the card (gsap appended the delay-carrying word
    tweens after the card tweens)."""
    import numpy as np
    from PIL import Image

    env = render_env_or_skip()
    pd = make_project(str(tmp_path / 'proj'))
    generate.generate(pd)
    out = os.path.join(pd, 'renders', 'short')
    r = subprocess.run(['bash', os.path.join(ROOT, 'tools', 'render_scene.sh'),
                        '--project', pd, '--variant', 'default', '--mode', 'test',
                        '--frames', '0-59', '--out', out],
                       capture_output=True, text=True, timeout=900, env=env)
    assert r.returncode == 0, (r.returncode, r.stderr[-600:])
    master = os.path.join(out, next(f for f in os.listdir(out) if f.endswith('.mov')))
    f0 = _frame(master, 0, str(tmp_path / 'f0.png'))
    f45 = _frame(master, 45, str(tmp_path / 'f45.png'))

    def a(p):
        return np.asarray(Image.open(p).convert('RGB'), dtype=np.int16)

    d0, d45 = a(f0), a(f45)
    diff = (d0 ^ d45)[400:900, 100:1800].mean()   # text block region at 16:9
    assert diff > 0.5, f'frame 45 == frame 0 in the text region (mean xor {diff}) — words not visible in a 60-frame render'
