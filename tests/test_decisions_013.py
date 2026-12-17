"""0.13.0 Task 1 (D8/D9/D10/D19): question order, genre table, legacy presets, effective_text_mode."""
import pytest

from motion_pipeline import decisions
from motion_pipeline.decisions import effective_text_mode

OLD_STYLE_IDS = ('line-art', 'bold-shapes', 'data-viz', 'iconographic', 'kinetic-type',
                 '3d-lowpoly', 'illustrated')


def test_question_order_and_options():
    qs = decisions.questions()
    assert [q.id for q in qs] == ['text_mode', 'density', 'style', 'sfx']
    by = {q.id: q for q in qs}
    assert by['text_mode'].options == (
        ('full', 'Full text — every spoken word on screen'),
        ('keywords', 'Key words only — the rest is only heard'),
        ('none', 'No text — graphics carry everything'))
    assert [p for p, _l in by['density'].options] == ['key-moments', 'every-chapter', 'continuous']
    assert by['style'].title == 'Graphics style — genre'
    assert by['style'].options == decisions.GENRE_OPTIONS
    assert [p for p, _l in by['sfx'].options] == ['subtle', 'cinematic', 'none']


def test_genre_options_verbatim():
    assert decisions.GENRE_OPTIONS == (
        ('geometric', 'Geometric & flat shapes'),
        ('line-art', 'Line art & hand-drawn'),
        ('data-viz', 'Data & infographics — charts, counters, icons'),
        ('kinetic-type', 'Kinetic typography'),
        ('3d', '3D & depth'),
        ('illustrated', 'Illustration & character animation'),
        ('photo-collage', 'Photo & collage — treated images blended into the scene'),
        ('generative', 'Abstract & generative — particles, fluid, noise fields'))


def test_legacy_presets_validate_but_are_not_offered():
    assert decisions.LEGACY_PRESETS['text_mode'] == ('takeover', 'keywords-takeover')
    assert decisions.LEGACY_PRESETS['style'] == OLD_STYLE_IDS
    offered = {q.id: {p for p, _l in q.options} for q in decisions.questions()}
    for qid, vals in decisions.LEGACY_PRESETS.items():
        for v in vals:
            decisions.validate_decisions({qid: v})          # no raise
    assert not ({'takeover', 'keywords-takeover'} & offered['text_mode'])
    assert not ({'bold-shapes', 'iconographic', '3d-lowpoly'} & offered['style'])


def test_unknown_values_still_refused():
    with pytest.raises(ValueError, match=r'decisions\.text_mode'):
        decisions.validate_decisions({'text_mode': 'subtitles'})
    with pytest.raises(ValueError, match=r'decisions\.style'):
        decisions.validate_decisions({'style': 'neon-glow'})


def test_legacy_style_to_genre_covers_every_old_id():
    assert decisions.LEGACY_STYLE_TO_GENRE == {
        'line-art': 'line-art', 'bold-shapes': 'geometric', 'data-viz': 'data-viz',
        'iconographic': 'data-viz', 'kinetic-type': 'kinetic-type', '3d-lowpoly': '3d',
        'illustrated': 'illustrated'}
    genre_ids = {g for g, _l in decisions.GENRE_OPTIONS}
    assert set(decisions.LEGACY_STYLE_TO_GENRE.values()) <= genre_ids


def _p(text_mode=None, density=None):
    d = {}
    if text_mode is not None:
        d['text_mode'] = text_mode
    if density is not None:
        d['density'] = density
    return {'decisions': d}


OTHER = {'other': 'full takeover no text'}
TABLE = [
    # text_mode, density, expected
    ('full', 'key-moments', 'takeover'), ('full', 'every-chapter', 'takeover'),
    ('full', 'continuous', 'full'), ('full', None, 'full'), ('full', {'other': 'lots'}, 'full'),
    ('keywords', 'key-moments', 'keywords-takeover'), ('keywords', 'every-chapter', 'keywords-takeover'),
    ('keywords', 'continuous', 'keywords'), ('keywords', None, 'keywords'),
    ('keywords', {'other': 'lots'}, 'keywords'),
    ('none', 'key-moments', 'none'), ('none', 'every-chapter', 'none'), ('none', 'continuous', 'none'),
    ('none', None, 'none'), ('none', {'other': 'lots'}, 'none'),
    ('takeover', 'key-moments', 'takeover'), ('takeover', 'continuous', 'takeover'),
    ('takeover', None, 'takeover'),
    ('keywords-takeover', 'key-moments', 'keywords-takeover'),
    ('keywords-takeover', 'continuous', 'keywords-takeover'), ('keywords-takeover', None, 'keywords-takeover'),
    (None, 'key-moments', 'full'), (None, 'continuous', 'full'), (None, None, 'full'),
]


@pytest.mark.parametrize(('tm', 'den', 'want'), TABLE)
def test_effective_text_mode_table(tm, den, want):
    assert effective_text_mode(_p(tm, den)) == want


@pytest.mark.parametrize('den', ['key-moments', 'every-chapter', 'continuous', None, {'other': 'x'}])
def test_other_text_mode_is_never_silently_full(den):
    """D19: a typed text mode maps to keywords-takeover so manifest picks act."""
    assert effective_text_mode(_p(OTHER, den)) == 'keywords-takeover'


def test_effective_text_mode_tolerates_missing_decisions():
    assert effective_text_mode({}) == 'full'
    assert effective_text_mode({'decisions': None}) == 'full'


def test_legacy_answers_keep_their_labels():
    assert decisions.LEGACY_LABELS['style']['bold-shapes'].startswith('Bold shapes')
    assert decisions.LEGACY_LABELS['text_mode']['takeover'] == 'Full text with takeovers'
    for qid, vals in decisions.LEGACY_PRESETS.items():
        assert set(vals) <= set(decisions.LEGACY_LABELS[qid]), qid
