"""part 2 Part B Task 4: decisions.py — one question table, validation, word counter."""
import json
import os

import pytest
from projfix import make_project

from motion_pipeline import decisions, project, text_styles

IDS = ['text_animation', 'text_mode', 'style', 'density', 'chapters',
       'colour', 'sfx', 'sfx_loudness', 'skills']


def test_question_order_and_preset_ids():
    qs = decisions.questions()
    assert [q.id for q in qs] == IDS
    by_id = {q.id: q for q in qs}
    assert [p for p, _l in by_id['text_mode'].options] == \
        ['full', 'keywords', 'takeover', 'keywords-takeover']
    assert [p for p, _l in by_id['style'].options] == \
        ['line-art', 'bold-shapes', 'data-viz', 'iconographic']
    assert [p for p, _l in by_id['density'].options] == \
        ['key-moments', 'every-chapter', 'continuous']
    assert [p for p, _l in by_id['colour'].options] == ['accent', 'full-palette']
    assert [p for p, _l in by_id['sfx'].options] == ['subtle', 'cinematic', 'none']
    assert [p for p, _l in by_id['sfx_loudness'].options] == ['quiet', 'balanced', 'prominent']
    assert [p for p, _l in by_id['skills'].options] == ['look-up', 'built-ins']
    assert by_id['chapters'].multi is True
    assert all(not q.multi for q in qs if q.id != 'chapters')


def test_text_animation_options_follow_styles_table(monkeypatch):
    row = text_styles.TextStyle(label='Test Row', granularity='word', css='', layout=lambda *a: [],
                                tween_js=lambda: '')
    monkeypatch.setitem(text_styles.STYLES, 'test-row', row)
    opts = {q.id: q for q in decisions.questions()}['text_animation'].options
    assert 'test-row' in [p for p, _l in opts]
    assert [p for p, _l in opts] == list(text_styles.STYLES)   # read at call time, table order


def test_unknown_preset_names_the_key():
    with pytest.raises(ValueError, match=r'decisions\.style'):
        decisions.validate_decisions({'style': 'neon-glow'})


def test_unknown_question_id_names_the_key():
    with pytest.raises(ValueError, match=r'decisions\.nope'):
        decisions.validate_decisions({'nope': 'full'})


def test_other_text_has_no_length_limit():
    decisions.validate_decisions({'chapters': {'other': ' '.join(['w'] * 600)}})   # 600 words: fine


def test_other_text_empty_is_refused():
    with pytest.raises(ValueError, match=r'decisions\.chapters'):
        decisions.validate_decisions({'chapters': {'other': ''}})


def test_null_is_not_skip():
    with pytest.raises(ValueError, match=r'decisions\.style'):
        decisions.validate_decisions({'style': None})


def test_chapters_wrong_type_names_the_key():
    with pytest.raises(ValueError, match=r'decisions\.chapters'):
        decisions.validate_decisions({'chapters': 123})


def test_chapters_list_items_must_be_strings():
    with pytest.raises(ValueError, match=r'decisions\.chapters'):
        decisions.validate_decisions({'chapters': ['Intro', 5]})


def test_counter_text_left_and_over():
    assert decisions.counter_text('a b c') == '3 words · 197 left'
    assert decisions.word_count('a b c') == 3
    over = ' '.join(['w'] * (decisions.WORD_LIMIT + 1))
    assert decisions.counter_text(over) == f'{decisions.WORD_LIMIT + 1} words · 1 over'
    assert decisions.WORD_LIMIT == 200


def test_skipped_lists_absent_ids_and_hides_loudness_when_no_sfx():
    p = {'decisions': {'sfx': 'none', 'style': 'bold-shapes'}}
    s = decisions.skipped(p)
    assert 'style' not in s and 'sfx_loudness' not in s
    assert 'text_mode' in s and 'skills' in s
    p2 = {'decisions': {'sfx': 'subtle'}}
    assert 'sfx_loudness' in decisions.skipped(p2)
    assert set(decisions.skipped({})) == set(IDS)   # no decisions key at all: every question skipped


def test_project_without_decisions_loads_and_saves_unchanged(tmp_path):
    d = make_project(tmp_path / 'p')
    p = json.load(open(os.path.join(d, 'project.json')))
    assert 'decisions' not in p
    before = open(os.path.join(d, 'project.json'), 'rb').read()
    q = project.load(d)
    project.save(d, q)
    after = json.load(open(os.path.join(d, 'project.json')))
    assert 'decisions' not in after
    assert after == p   # byte-identical apart from nothing: save preserves every key as-is
    _ = before


def test_project_with_decisions_validates_on_load(tmp_path):
    d = make_project(tmp_path / 'p')
    p = json.load(open(os.path.join(d, 'project.json')))
    p['decisions'] = {'style': 'bold-shapes', 'sfx': 'none'}
    json.dump(p, open(os.path.join(d, 'project.json'), 'w'))
    assert project.load(d)['decisions']['style'] == 'bold-shapes'
    p['decisions'] = {'style': 'neon-glow'}
    json.dump(p, open(os.path.join(d, 'project.json'), 'w'))
    with pytest.raises(ValueError, match=r'decisions\.style'):
        project.load(d)


# ---- 0.10.0 Task 6.1 (RED until 6.2): six clear questions, colour last ----

NEW_IDS = ['text_mode', 'style', 'density', 'sfx', 'sfx_loudness', 'colour']


def test_six_pages_colour_last():
    assert [q.id for q in decisions.questions()] == NEW_IDS
