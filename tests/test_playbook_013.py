"""0.13.0 Task 4 (D10–D13, D26–D31): the playbook rewrite for weaker models — verified
catalogues, beats per scene, the style-frame gate, and the sections a weak model needs."""
import itertools
import json
import os
import re

import pytest
from projfix import make_project

from motion_pipeline import decisions, generate, playbook, project

# 0.12.0 neutral-fixture playbook length, measured from tag v0.12.0 in Phase 0 (ledger)
V012_NEUTRAL_BYTES = 15174
GENRES = [g for g, _l in decisions.GENRE_OPTIONS]
CATS = ('skills_catalogue', 'illustration_sources', 'image_sources', 'sfx_kit')


def _pb(tmp_path, dec=None, name='p', gen=False):
    d = make_project(str(tmp_path / name))
    p = project.load(d)
    if dec is not None:
        p['decisions'] = dec
    project.save(d, p)
    if gen:
        generate.generate(d)
    return open(playbook.write_playbook(d)).read()


def _shipped(name):
    return json.load(open(os.path.join(os.path.dirname(playbook.__file__), 'templates', name + '.json')))


# ---- catalogues --------------------------------------------------------------------------

@pytest.mark.parametrize('name', CATS)
def test_shipped_catalogues_are_all_valid(name):
    """Every shipped entry has licence + verified + a commercial-use licence: the loader must
    drop NOTHING from what we ship (a dropped row is a row we should not have written)."""
    raw = _shipped(name)['entries']
    assert raw, name
    kept = playbook.load_catalogue(name)
    assert len(kept) == len(raw), [e['name'] for e in raw if e not in kept]
    for e in raw:
        assert re.fullmatch(r'\d{4}-\d{2}-\d{2}', e['verified']), e
        assert set(e['genres']) <= set(GENRES), e
        assert e['fits_hyperframes'] in ('yes', 'technique-reference'), e


def test_catalogue_rejects_noncommercial_and_unverified(tmp_path):
    bad = {'entries': [
        {'name': 'NC', 'repo_or_url': 'https://github.com/x/nc', 'genres': [], 'what': 'w',
         'licence': 'PolyForm-Noncommercial-1.0.0', 'verified': '2026-12-17', 'fits_hyperframes': 'yes'},
        {'name': 'BYNC', 'repo_or_url': 'https://github.com/x/bync', 'genres': [], 'what': 'w',
         'licence': 'CC BY-NC 4.0', 'verified': '2026-12-17', 'fits_hyperframes': 'yes'},
        {'name': 'NoLic', 'repo_or_url': 'https://github.com/x/nolic', 'genres': [], 'what': 'w',
         'verified': '2026-12-17', 'fits_hyperframes': 'yes'},
        {'name': 'NoDate', 'repo_or_url': 'https://github.com/x/nodate', 'genres': [], 'what': 'w',
         'licence': 'MIT', 'fits_hyperframes': 'yes'},
        {'name': 'Good', 'repo_or_url': 'https://github.com/x/good', 'genres': [], 'what': 'w',
         'licence': 'MIT', 'verified': '2026-12-17', 'fits_hyperframes': 'yes'}]}
    bad['entries'].append({'name': 'NC docs, films allowed', 'repo_or_url': 'https://github.com/x/q',
                           'genres': [], 'what': 'w', 'licence': 'docs CC BY-NC 4.0', 'verified': '2026-12-17',
                           'fits_hyperframes': 'yes', 'commercial_use': 'LICENSE: "films you make are yours, commercial included"'})
    bad['entries'].append({'name': 'NC, empty quote', 'repo_or_url': 'https://github.com/x/r', 'genres': [],
                           'what': 'w', 'licence': 'CC BY-NC 4.0', 'verified': '2026-12-17',
                           'fits_hyperframes': 'yes', 'commercial_use': ' '})
    f = tmp_path / 'c.json'
    f.write_text(json.dumps(bad))
    # an NC licence is listed ONLY with a quoted commercial-use clause (lemo-opuscar's case)
    assert [e['name'] for e in playbook.load_catalogue('skills_catalogue', path=str(f))] == \
        ['Good', 'NC docs, films allowed']


def test_planted_noncommercial_entry_never_prints(tmp_path, monkeypatch):
    """Discriminant: a PolyForm entry planted into the shipped catalogue must not reach the text."""
    real = playbook.load_catalogue
    planted = {'name': 'Planted NC', 'repo_or_url': 'https://github.com/x/y', 'genres': [],
               'what': 'w', 'licence': 'PolyForm-Noncommercial-1.0.0', 'verified': '2026-12-17',
               'fits_hyperframes': 'yes', 'phase': 'design', 'stars': 1}

    def fake(name, path=None):
        if name != 'skills_catalogue':
            return real(name, path)
        src = tmp_path / 'sk.json'
        data = _shipped('skills_catalogue')
        data['entries'].append(planted)
        src.write_text(json.dumps(data))
        return real(name, path=str(src))
    monkeypatch.setattr(playbook, 'load_catalogue', fake)
    text = _pb(tmp_path, {'style': 'geometric'})
    assert 'github.com/x/y' not in text and 'Planted NC' not in text


def _urls(text):
    return set(re.findall(r'https?://[^\s`)>\]"]+', text))


def _catalogued_urls():
    out = set()
    for n in CATS:
        out |= {e['repo_or_url'] for e in playbook.load_catalogue(n)}
    return out


@pytest.mark.parametrize('genre', [*GENRES, None, 'other'])
def test_no_uncatalogued_url_is_printed(tmp_path, genre):
    dec = {} if genre is None else {'style': {'other': 'chalk on slate'} if genre == 'other' else genre}
    text = _pb(tmp_path, dec)
    stray = {u.rstrip('.,;:') for u in _urls(text)} - _catalogued_urls()
    assert not stray, stray


# ---- genre conversation ------------------------------------------------------------------

@pytest.mark.parametrize('genre', GENRES)
def test_genre_lists_all_matching_entries(tmp_path, genre):
    text = _pb(tmp_path, {'style': genre})
    for e in playbook.load_catalogue('skills_catalogue'):
        if not e['genres'] or genre in e['genres']:
            assert e['repo_or_url'] in text, (genre, e['name'])
    assert 'something beyond these' in text


def test_other_genre_gets_lookup_and_neighbours(tmp_path):
    text = _pb(tmp_path, {'style': {'other': 'chalk drawings on a slate board'}})
    assert 'chalk drawings on a slate board' in text
    assert 'closest genres' in text
    for _g, label in decisions.GENRE_OPTIONS:
        assert label in text, label
    assert 'section 12' in text


def test_legacy_style_maps_to_its_genre(tmp_path):
    text = _pb(tmp_path, {'style': 'bold-shapes'})
    assert 'Geometric & flat shapes' in text.split('## 1')[0]


# ---- beats + scene table -----------------------------------------------------------------

@pytest.mark.parametrize(('density', 'd', 'first', 'tm', 'want'), [
    ('continuous', 4.0, True, None, 3), ('continuous', 30.0, True, None, 5),
    ('continuous', 6.1, False, None, 3), ('every-chapter', 10.0, True, None, 1),
    ('every-chapter', 31.0, True, None, 3), ('every-chapter', 31.0, False, None, 0),
    ('key-moments', 40.0, True, None, 0), (None, 40.0, True, None, 0),
    ('key-moments', 12.5, True, 'none', 3), ('every-chapter', 13.0, False, 'none', 3),
])
def test_beats_minimum(density, d, first, tm, want):
    assert playbook._beats_minimum(density, d, first_page=first, text_mode=tm) == want


def test_beat_minimum_floor_for_short_scene():
    """A 2 s scene under continuous still needs 3 beats — the floor, never 0 or 1."""
    assert playbook._beats_minimum('continuous', 2.0) == 3


def test_scene_table_has_beats_and_what_is_said(tmp_path):
    text = _pb(tmp_path, {'density': 'continuous'}, gen=True)
    rows = [ln for ln in text.splitlines() if ln.startswith('- `scene_')]
    assert rows, text
    for r in rows:
        assert re.search(r'needs ≥ \d+ beats', r), r
        assert 'what is said: "' in r, r
    assert 'Every idea starts with a single point of light.' in text
    assert 'Spin the world, watch the story' in text   # no space before punctuation


def test_what_is_said_caps_at_400_chars(tmp_path):
    assert playbook._said(['word'] * 300).endswith('…')
    assert len(playbook._said(['word'] * 300)) <= 401


# ---- the sections a weak model needs -----------------------------------------------------

COMBOS = list(itertools.product(['full', 'keywords', 'none', None], ['key-moments', 'every-chapter', 'continuous', None],
                                [*GENRES, None]))


@pytest.mark.parametrize(('tm', 'den', 'genre'), COMBOS)
def test_every_new_section_renders(tmp_path, tm, den, genre):
    dec = {k: v for k, v in (('text_mode', tm), ('density', den), ('style', genre)) if v is not None}
    text = _pb(tmp_path, dec)
    for marker in ('## 1 Read the text first', '## 1b One bad row, one good row',
                   '## 1c Style frame', '## 1d Quality floor', 'Images (optional)',
                   'Sound design', 'Self-critique', 'text-only'):
        assert marker in text, (marker, dec)
    # unfilled template placeholders (the template's own JS docs use literal {d, y, ease})
    assert not re.findall(r'\{[a-z]+_[a-z_]+\}', text), (re.findall(r'\{[a-z]+_[a-z_]+\}', text), dec)


def test_style_frame_gate_precedes_build_steps(tmp_path):
    text = _pb(tmp_path, {'style': 'illustrated'})
    gate = text.index('## 1c Style frame')
    assert gate < text.index('## 3 Files and manifest') < text.index('## 4 The page API')
    body = text[gate:text.index('##', gate + 5)]
    assert 'SHOW' in body and 'explicit yes' in body and 'every model' in body


def test_images_section_present_for_photo_collage(tmp_path):
    text = _pb(tmp_path, {'style': 'photo-collage'})
    sec = text[text.index('Images (optional)'):]
    for e in playbook.load_catalogue('image_sources'):
        assert e['repo_or_url'] in sec, e['name']
    assert 'never a plain rectangle' in sec


def test_illustrated_genre_names_the_asset_route(tmp_path):
    text = _pb(tmp_path, {'style': 'illustrated'})
    for e in playbook.load_catalogue('illustration_sources'):
        assert e['repo_or_url'] in text, e['name']
    assert 'Never hand-draw a detailed human figure path by path' in text
    assert 'if your environment offers image generation' in text.lower()


def test_sound_design_lists_roles_and_recorded_sources(tmp_path):
    text = _pb(tmp_path, {'sfx': 'subtle', 'density': 'continuous'})
    for r in _shipped('sfx_kit')['roles']:
        assert r['role'] in text, r['role']
    for e in playbook.load_catalogue('sfx_kit'):
        assert e['repo_or_url'] in text, e['name']
    assert '"at": "<word id>"' in text and '4 distinct files' in text
    assert 'never synthesi' in text.lower()


def test_self_critique_shows_stills_to_the_user(tmp_path):
    text = _pb(tmp_path, {})
    sec = text[text.index('Self-critique'):]
    assert '--stills' in sec and 'SHOW the stills' in sec


def test_playbook_density_skipped_explains_takeover_dependency(tmp_path):
    """Review Focus 2: text mode answered, density skipped → the takeover rule depends on the
    density answer the AI must ask — never a flat 'no takeovers'."""
    text = _pb(tmp_path, {'text_mode': 'full'})
    sec = text[text.index('## 11'):]
    assert 'depend on the density answer' in sec, sec
    assert 'no takeovers' not in sec.lower().replace('continuous → no takeovers', '')


def test_no_text_mode_section(tmp_path):
    sec = _pb(tmp_path, {'text_mode': 'none'})
    sec = sec[sec.index('## 11'):]
    assert 'no text' in sec.lower() and 'Write no "text" key' in sec


def test_neutral_playbook_length_bound(tmp_path):
    # 0.13 A12: the rendered playbook embeds the project dir (the copyable commands) — normalize
    # it so the byte budget measures CONTENT, not this machine's tmp path length (the ship gate
    # saw 21297 vs 20676 from the SAME tree purely on path length)
    n = len(_pb(tmp_path, None).replace(str(tmp_path / 'p'), '<dir>').encode())
    assert n <= 1.4 * V012_NEUTRAL_BYTES, n


@pytest.mark.parametrize('genre', GENRES)
def test_chosen_genre_prints_its_sharpening_question(tmp_path, genre):
    """M2 removed-lines review: the 0.12 per-style follow-up questions are kept, per genre."""
    assert playbook._GENRE_QUESTION[genre] in _pb(tmp_path, {'style': genre})


# ---- M2 review (gemini-3.8-flash) follow-ups, each verified green-under-mutation first -----
@pytest.mark.parametrize('genre', GENRES)
def test_genre_hides_other_genres_entries(tmp_path, genre):
    text = _pb(tmp_path, {'style': genre})
    shown = {e['repo_or_url'] for e in playbook.load_catalogue('skills_catalogue')
             if not e['genres'] or genre in e['genres']}
    for e in playbook.load_catalogue('skills_catalogue'):
        if e['genres'] and genre not in e['genres'] and e['repo_or_url'] not in shown:
            assert e['repo_or_url'] not in text, (genre, e['name'])


@pytest.mark.parametrize('genre', GENRES)
def test_every_genre_gets_design_and_build_rows(tmp_path, genre):
    # user, 2026-12-17: never gate the catalogue behind one or two genres
    rows = [e for e in playbook.load_catalogue('skills_catalogue')
            if not e['genres'] or genre in e['genres']]
    assert sum(e['phase'] == 'design' for e in rows) >= 3, genre
    assert sum(e['phase'] == 'build' for e in rows) >= 2, genre
    assert sum(not e['genres'] for e in rows) >= 5
    text = _pb(tmp_path, {'style': genre})
    for e in rows:
        assert e['repo_or_url'] in text, (genre, e['name'])


@pytest.mark.parametrize(('density', 'want'), [('continuous', 3), ('key-moments', 0)])
def test_scene_table_beats_come_from_the_density(tmp_path, density, want):
    text = _pb(tmp_path, {'density': density}, gen=True)
    rows = [ln for ln in text.splitlines() if ln.startswith('- `scene_')]
    assert rows and all(f'needs ≥ {want} beats;' in r for r in rows), rows


def test_sound_design_states_the_loudness_ranges(tmp_path):
    text = _pb(tmp_path, {'sfx': 'subtle'})
    assert '`sfx_loudness`' in text and 'balanced -14..-8 dB' in text and 'quiet -18..-12 dB' in text


def test_style_frame_command_is_copyable(tmp_path):
    text = _pb(tmp_path, None)
    gate = text.index('## 1c Style frame')
    body = text[gate:text.index('##', gate + 5)]
    assert '…' not in body and f'--render-test {tmp_path / "p"}' in body, body


def test_no_text_mode_frees_the_whole_frame(tmp_path):
    text = _pb(tmp_path, {'text_mode': 'none'})
    assert 'whole frame' in text[text.index('Text mode: no text'):][:400]


def test_storyboard_goes_in_the_chat(tmp_path):
    sec = _pb(tmp_path, None).split('## 1 Read the text first')[1].split('## 1b')[0]
    assert 'IN THE CHAT' in sec and 'not a file' in sec
