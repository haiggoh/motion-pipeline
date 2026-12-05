"""Fast negative/positive controls for the render-stills style checker (no render needed).

test_style_render_still decides "this style renders differently from slide-up" by the largest
frame difference over SWEEP. Silent false-passes pinned here: a sweep collapsed back to one probe
frame (QC 2026-12-04, GLM 5.3), and render noise read as a style (0.8.19: mean xor turned +-1
encoder jitter into up to 1.60, over the old 1.0 threshold, so a style rendered AS slide-up passed)."""
import numpy as np
from test_style_render_stills import MOVED_MIN, SWEEP, max_style_diff, moved

SHAPE = (40, 60, 3)


def _frames(fill):
    return {n: fill(n) for n in SWEEP}


def _jitter(seed):
    """Render noise as measured 2026-12-05: every pixel off by up to 8 levels, around 127/128
    (where xor of 127 and 128 is 255 — the trap the old metric fell into)."""
    rng = np.random.default_rng(seed)
    return (127 + rng.integers(-8, 9, SHAPE)).astype(np.int16)


def test_render_noise_is_not_a_style():
    a = _frames(lambda n: np.full(SHAPE, 128, np.int16))
    b = _frames(_jitter)
    assert float((a[0] ^ b[0]).mean()) > 1.0, 'control: this noise DID fool the old xor metric'
    _top, diff = max_style_diff(b, a, lambda x: x)
    assert diff == 0.0 < MOVED_MIN, (diff, MOVED_MIN)


def test_a_difference_in_one_mid_frame_is_found():
    """Styles differ only while a word is mid-tween: words moved at ONE frame between two
    others (90 here — not the old single probe frame 120) must be found."""
    assert 90 in SWEEP and 120 in SWEEP
    a = _frames(lambda n: np.zeros(SHAPE, np.int16))

    def word_at_90(n):
        f = np.zeros(SHAPE, np.int16)
        if n == 90:
            f[10:14, 20:30] = 200     # a word: 40 of 2400 px = 1.7% moved
        return f
    top, diff = max_style_diff(_frames(word_at_90), a, lambda x: x)
    assert (top, diff > MOVED_MIN) == (90, True), (top, diff)


def test_moved_needs_a_real_change_per_pixel():
    a = np.zeros(SHAPE, np.int16)
    assert moved(a, a + 32) == 0.0          # at the level: not moved
    assert moved(a, a + 33) == 1.0          # above it: every pixel moved
