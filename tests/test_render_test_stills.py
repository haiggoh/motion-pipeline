"""0.13.0 Task 7: --render-test --stills — one still per anchor word id or seconds, at the word
start + 0.25 s (clamped to the word's end), rendered through the --frames N-N frame mechanism
into <project>/scratch/ai-test/stills/<label>.png. Pure resolution tests need no toolchain;
the real render self-skips without one (render_env_or_skip + slow/real_render markers)."""
import json
import os
import subprocess
import sys

import pytest
from projfix import ROOT, make_project
from render_env import render_env_or_skip

from motion_pipeline import render_cli

pytestmark = [pytest.mark.slow]

TIMING_WORDS = [
    {'id': 'w1', 'start': 0.000, 'end': 0.500, 'word': 'Every'},
    {'id': 'w2', 'start': 0.500, 'end': 0.900, 'word': 'decision'},
    {'id': 'w3', 'start': 0.900, 'end': 1.200, 'word': 'matters'},
]
SCENE = {'name': 'S', 'start': 2.0, 'end': 5.0, 'file': 'scene_00_s.html', 'slug': 's'}


def test_stills_resolve_words_and_seconds():
    items, err = render_cli._stills_resolve('w1, w3, 0.75', TIMING_WORDS)
    assert err is None
    assert items == [('w1', 0.25), ('w3', 1.15), ('0.75s', 0.75)]


def test_stills_resolve_clamps_past_the_word_end():
    words = [dict(TIMING_WORDS[0], end=0.10)]        # the word is shorter than 0.25 s
    items, err = render_cli._stills_resolve('w1', words)
    assert err is None
    assert items == [('w1', 0.10)]                    # clamped to the word's end


def test_stills_unknown_word_id_named():
    items, err = render_cli._stills_resolve('w9', TIMING_WORDS)
    assert items == [] and 'w9' in err, err


def test_stills_time_outside_the_vo_named():
    items, err = render_cli._stills_resolve('99.0', TIMING_WORDS)
    assert items == [] and '99.00' in err and '1.20' in err, err


def test_still_frame_is_scene_relative():
    f = render_cli._still_frame(2.5, SCENE, 30)
    assert f == 15                                     # (2.5 - 2.0) * 30


def test_still_frame_clamps_to_the_scene_end():
    short = dict(SCENE, start=2.0, end=2.1)
    assert render_cli._still_frame(2.1, short, 30) == 2   # (2.1-2.0)*30 = 3 → last valid frame 2


def test_stills_without_render_test_exits_2(tmp_path):
    d = make_project(str(tmp_path / 'p'))
    r = subprocess.run([sys.executable, '-m', 'motion_pipeline.render_cli', '--stills', 'w1', d],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert 'stills' in r.stderr, r.stderr


@pytest.mark.real_render
def test_render_test_stills_renders_two_stills(tmp_path):
    env = render_env_or_skip()
    d = make_project(str(tmp_path / 'p'))
    tm = json.load(open(os.path.join(d, 'timing.json')))
    ids = [w['id'] for w in tm['words']][:2]
    r = subprocess.run([sys.executable, '-m', 'motion_pipeline.render_cli', '--render-test', d,
                        '--stills', ','.join(ids)], capture_output=True, text=True, cwd=ROOT,
                       env=env)
    assert r.returncode == 0, r.stderr
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith('still: ')]
    assert len(lines) == 2, r.stdout
    from PIL import Image
    for ln, wid in zip(lines, ids):
        p = ln.split('still: ', 1)[1]
        assert os.path.isfile(p), p
        assert Image.open(p).size == (1920, 1080), p
        assert os.path.basename(p) == f'{wid}.png', p
    sdir = os.path.join(d, 'scratch', 'ai-test', 'stills')
    assert sorted(os.listdir(sdir)) == sorted(f'{i}.png' for i in ids)

def test_stills_reaches_the_shipped_cli_entry(tmp_path):
    """0.13.1: the brew launcher runs `python -m motion_pipeline` — __main__.py forwards a fixed
    flag set to render_cli.main() and never learned --stills, so the flag died at the delivery
    point while every unit test went green. Reach the flag through the SHIPPED entry."""
    d = make_project(str(tmp_path / 'p'))
    r = subprocess.run([sys.executable, '-m', 'motion_pipeline', '--render-test', d,
                        '--stills', 'w999'], capture_output=True, text=True, cwd=ROOT)
    # forwarded and judged by render_cli (its message), not rejected by the entry's parser
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert 'unrecognized arguments' not in r.stderr, r.stderr
    assert 'w999' in r.stderr, r.stderr
    r2 = subprocess.run([sys.executable, '-m', 'motion_pipeline', '--stills', 'w1'],
                        capture_output=True, text=True, cwd=ROOT)
    assert r2.returncode == 2, (r2.stdout, r2.stderr)   # without --render-test, at the entry too
    assert 'stills' in r2.stderr, r2.stderr
