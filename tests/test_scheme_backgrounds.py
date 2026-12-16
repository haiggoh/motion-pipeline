"""0.12 D4–D6: contrast is checked against BOTH background colours (text can land anywhere on
the gradient), whichever of the two is darker; a new 'solid' shape uses one background colour
everywhere and is checked only against it. Strict at save, warn-only at render, so a 0.11.x
project whose text fails on background 2 still renders."""
import json

import pytest

from motion_pipeline import background, scheme
from motion_pipeline.scheme import (
    contrast_failures,
    derive_palette,
    save_scheme,
    save_variant,
    suggest_contrast_fix,
)

# "sevenone adf test" as literals (never read from ~/motion-pipeline/projects): text on
# background 2 is 3.96:1 < 4.5, everything else passes (accent on bg 2 = 3.06 >= 3.0)
SEVENONE = {'name': 'sevenone adf test', 'background_dark': '#951e3d',
            'background_light': '#ff0230', 'accent': '#00ffcf', 'text': '#ffffff'}


def _pairs(failures):
    return sorted((d['role'], d['bg_key']) for d in failures)


def test_contrast_checks_both_backgrounds_regardless_of_order():
    swapped = dict(SEVENONE, background_dark=SEVENONE['background_light'],
                   background_light=SEVENONE['background_dark'])
    assert _pairs(contrast_failures(SEVENONE)) == [('text', 'background_light')]
    assert _pairs(contrast_failures(swapped)) == [('text', 'background_dark')]
    assert [round(d['ratio'], 2) for d in contrast_failures(swapped)] == [3.96]


def test_legacy_scheme_failing_bg2_still_renders():
    warned = []
    pal = derive_palette(dict(SEVENONE), warn=warned.append)
    assert pal['gradient_stops'] == [SEVENONE['background_dark'], SEVENONE['background_light']]
    assert len(warned) == 1 and 'background 2' in warned[0] and '3.96' in warned[0], warned


def test_bg1_failure_still_refuses_to_render():
    bad = dict(SEVENONE, text='#a02040')   # text close to background 1
    with pytest.raises(ValueError, match='background 1'):
        derive_palette(bad, warn=lambda m: None)


def test_save_refuses_bg2_failure_without_override(tmp_path):
    p = str(tmp_path / 'scheme.json')
    with pytest.raises(ValueError, match='background 2'):
        save_scheme(p, dict(SEVENONE))
    assert not (tmp_path / 'scheme.json').exists()
    save_scheme(p, dict(SEVENONE, contrast_override=True))
    assert json.load(open(p))['contrast_override'] is True


def test_variant_save_refuses_bg2_failure_without_override(tmp_path):
    ok = dict(SEVENONE, background_light='#3a0a18')   # passes on both
    save_scheme(str(tmp_path / 'scheme.json'), ok)
    with pytest.raises(ValueError, match='background 2'):
        save_variant(str(tmp_path), 'loud', dict(ok, background_light='#ff0230'))
    assert not (tmp_path / 'variants' / 'loud.json').exists()


@pytest.mark.parametrize('bg', [1, 2])
def test_solid_uses_one_colour_everywhere(bg):
    key = 'background_dark' if bg == 1 else 'background_light'
    s = dict(SEVENONE, gradient={'shape': 'solid', 'background': bg}, contrast_override=True)
    c = s[key]
    pal = derive_palette(s, warn=lambda m: None)
    assert pal['gradient_stops'] == [c, c]
    assert pal['secondary_text'] == scheme.mix(s['text'], c, 0.30)
    assert pal['label_tint'] == scheme.mix(s['accent'], c, 0.35)
    assert pal['particle_colour'] == scheme.mix(s['accent'], c, 0.60)


def test_solid_checks_only_its_background():
    s1 = dict(SEVENONE, gradient={'shape': 'solid', 'background': 1})
    s2 = dict(SEVENONE, gradient={'shape': 'solid', 'background': 2})
    assert contrast_failures(s1) == []                      # bg 2's failure no longer applies
    assert _pairs(contrast_failures(s2)) == [('text', 'background_light')]
    warned = []
    derive_palette(dict(s1), warn=warned.append)
    assert warned == []


@pytest.mark.parametrize('bad', [{'shape': 'solid'}, {'shape': 'solid', 'background': 3},
                                 {'shape': 'solid', 'background': True},
                                 {'shape': 'solid', 'background': 1, 'center': [1, 1]},
                                 {'shape': 'horizontal', 'background': 1}])
def test_solid_shape_is_validated(bad):
    with pytest.raises(ValueError):
        scheme.validate_scheme(dict(SEVENONE, gradient=bad))


def test_solid_gradient_fn_is_constant_zero():
    js = background.gradient_fn_js({'shape': 'solid', 'background': 2}, 1920, 1080)
    assert js.strip() == 'function gradT(X,Y){ return 0; }'


def test_suggested_fix_repairs_a_bg2_failure():
    fix = suggest_contrast_fix(dict(SEVENONE))
    assert fix, 'no fix offered for a background-2 failure'
    fixed = dict(SEVENONE, **{f['key']: f['new'] for f in fix})
    assert contrast_failures(fixed) == [], (fix, contrast_failures(fixed))
