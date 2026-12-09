"""0.10.0 Task 5 (plan rows E/F) RED tests: gradient shapes + scheme validation.

- no 'gradient' key in scheme.json -> output byte-identical to the golden recorded
  from e2c959f (background.py untouched since; fixtures under tests/fixtures/)
- ONE gradT shape function shared by the test page (PAGE_TMPL) and the scene JS
- each shape puts dark/light where expected (gradT evaluated via node)
- validate_scheme refuses a bad 'gradient' key (unknown shape, center out of 0..3,
  center on a non-offset shape)
"""
import os
import subprocess

import pytest

from motion_pipeline import background, scheme

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, 'tests', 'fixtures')
PAL = {'gradient_stops': ['#0b1e3a', '#7fd4ff'], 'particle_colour': '#ffffff', 'text': '#eaf6ff'}

SHAPES = ('horizontal', 'vertical', 'diagonal', 'radial', 'radial-offset')


def _scheme(**over):
    s = {'name': 't', 'background_dark': '#000000', 'background_light': '#ffffff',
         'accent': '#ff0000', 'text': '#ffffff',
         'gradient_stops': ['#000000', '#ffffff']}
    s.update(over)
    return s


def _gradT_fn(shape, center=None):
    g = None if shape is None else dict(shape=shape, **({'center': center} if center else {}))
    return background.gradient_js(g, 1920, 1080)


def _gradT_text(js_page):
    i = js_page.index('function gradT')
    return js_page[i:js_page.index('}', i) + 1]   # gradT bodies here are brace-free


def _t(fn, x, y):
    out = subprocess.run(['node', '-e', fn + f';console.log(gradT({x},{y}))'],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return float(out.stdout.strip())


def test_default_gradient_golden():
    assert background.generate_background_page(PAL) == open(os.path.join(FIX, 'golden_default_page.html')).read()
    assert background.background_js(PAL, 1920, 1080) == open(os.path.join(FIX, 'golden_default_bg.js')).read()


def test_one_shape_function_in_both_pages():
    pal = dict(PAL, gradient={'shape': 'radial-offset', 'center': [1, 2]})
    page = background.generate_background_page(pal)
    bjs = background.background_js(pal, 1920, 1080)
    assert 'function gradT' in page and 'function gradT' in bjs
    assert _gradT_text(page) == _gradT_text(bjs), 'PAGE_TMPL and background_js must share one gradT'


def test_shapes_put_dark_and_light_where_expected():
    def near(a, b):
        return abs(a - b) < 0.03
    fn = _gradT_fn('horizontal')
    assert near(_t(fn, 0, .5), 0) and near(_t(fn, 1, .5), 1)          # dark left, light right
    fn = _gradT_fn('vertical')
    assert near(_t(fn, .5, 1), 0) and near(_t(fn, .5, 0), 1)          # dark bottom
    fn = _gradT_fn('diagonal')
    assert near(_t(fn, 0, 1), 0) and near(_t(fn, 1, 0), 1)            # dark bottom-left
    fn = _gradT_fn('radial')
    assert near(_t(fn, .5, .5), 1) and near(_t(fn, 0, 0), 0)          # lightest at centre
    fn = _gradT_fn('radial-offset', [0, 0])
    assert near(_t(fn, 0, 0), 1) and _t(fn, 1, 1) < 0.5               # lightest at the picked point


def test_scheme_accepts_valid_gradient_key():
    scheme.validate_scheme(_scheme(gradient={'shape': 'radial-offset', 'center': [3, 0]}))
    scheme.validate_scheme(_scheme())   # absent key stays valid


@pytest.mark.parametrize('gradient', [
    {'shape': 'bogus'},
    {'shape': 'radial', 'center': [0, 0]},          # center only for radial-offset
    {'shape': 'radial-offset', 'center': [4, 0]},   # out of 0..3
    {'shape': 'radial-offset', 'center': [0, -1]},
    {'shape': 'radial-offset'},                      # missing center
])
def test_scheme_refuses_bad_gradient(gradient):
    with pytest.raises((ValueError, TypeError)):
        scheme.validate_scheme(_scheme(gradient=gradient))
