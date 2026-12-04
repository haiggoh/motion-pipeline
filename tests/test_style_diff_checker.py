"""Fast negative/positive controls for the render-stills style checker (no render needed).

test_style_render_still decides "this style renders differently from slide-up" by the largest
frame difference over SWEEP. Two silent false-passes are pinned here (QC 2026-12-04, GLM 5.3):
a sweep collapsed back to one probe frame, and a threshold lowered under the render-noise floor."""
import numpy as np
from test_style_render_stills import STYLE_DIFF_MIN, SWEEP, max_style_diff

SHAPE = (40, 60, 3)


def _frames(fill):
    return {n: fill(n) for n in SWEEP}


def _noise(frac, seed):
    rng = np.random.default_rng(seed)
    return (rng.random(SHAPE) < frac).astype(np.int16)     # xor vs zeros -> mean = frac


def test_render_noise_is_not_a_style():
    """Identical styles still differ by render noise: measured max 0.513. 0.6 must read SAME."""
    a = _frames(lambda n: np.zeros(SHAPE, np.int16))
    b = _frames(lambda n: _noise(0.6, n))
    _top, diff = max_style_diff(b, a, lambda x: x)
    assert 0.5 < diff < STYLE_DIFF_MIN, (diff, STYLE_DIFF_MIN)


def test_a_difference_in_one_mid_frame_is_found():
    """Styles differ only while a word is mid-tween: a difference at ONE frame between two
    words (90 here — not the old single probe frame 120) must be found."""
    assert 90 in SWEEP and 120 in SWEEP
    a = _frames(lambda n: np.zeros(SHAPE, np.int16))
    b = _frames(lambda n: np.full(SHAPE, 7 if n == 90 else 0, np.int16))
    top, diff = max_style_diff(b, a, lambda x: x)
    assert (top, diff > STYLE_DIFF_MIN) == (90, True), (top, diff)
