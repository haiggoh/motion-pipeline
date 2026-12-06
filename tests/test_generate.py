"""Task 8 tests: generator output — word-id anchoring, emphasis, section cards,
per-aspect bounds, zone routing, DE hyphenation, element ids, ai_graphics isolation."""
import json
import os
import re

import pytest

from motion_pipeline import align, generate, project, transcript
from motion_pipeline.scheme import save_scheme

DARK = {'name': 'default', 'background_dark': '#0b1a4c', 'background_light': '#1251a6',
        'accent': '#ffb400', 'text': '#f5f7ff'}
TR_TEXT = '# Intro\nThe *quick* brown fox jumps over.\n\n# Main\nDie lange Silbentrennung funktioniert.\n'


def make_project(tmp_path, aspect='16:9', fps=60, res=None, zones=None, name='gen'):
    d = tmp_path / 'projects' / name
    d.mkdir(parents=True)
    p = project.default_project(name, aspect=aspect, fps=fps)
    if res:
        p['resolution'] = res
    if zones is not None:
        p['zones'] = zones
    p['fonts'] = {'family': 'Montserrat'}
    project.save(str(d), p)
    save_scheme(str(d / 'scheme.json'), DARK)
    tr = transcript.parse(TR_TEXT)
    (d / 'transcript_model.json').write_text(json.dumps(tr))
    timing = align.estimate_timings(tr, wpm=140)
    align.save_timing(str(d / 'timing.json'), timing)
    (d / 'ai_graphics').mkdir(exist_ok=True)
    (d / 'ai_graphics' / 'marker.txt').write_text('ai-owned\n')
    return str(d), tr, timing


@pytest.fixture
def d(tmp_path):
    return make_project(tmp_path)


def read_scene(d, section):
    # Task 12: scene files are scene_<NN>_<slug>.html — resolve via scenes.json
    scenes = json.load(open(os.path.join(d, 'src', 'scenes.json')))
    name = next(s['file'] for s in scenes if s['name'] == section)
    return open(os.path.join(d, 'src', name)).read()


def test_page_declares_font_face_per_role(d):
    """Task 11: every role's face is embedded via an mp-<role> @font-face alias + loaded in the page."""
    d, tr, timing = d
    generate.generate(d)
    html = read_scene(d, 'Intro')
    for role in ('headline', 'label', 'body', 'emphasis'):
        assert f"font-family:'mp-{role}'" in html, role
        assert f"src:url('fonts/{role}-" in html, role
    assert "document.fonts.load" in html and 'MP_FONT_MISSING' in html  # the page-side gate
    assert "font-family:'mp-body'" in html  # alias used, not the raw family name (P6)


def test_fonts_copied_into_src(d):
    """Task 11: each role's face file lands in src/fonts/<role>-<basename>."""
    d, tr, timing = d
    generate.generate(d)
    fonts_dir = os.path.join(d, 'src', 'fonts')
    names = os.listdir(fonts_dir)
    for role in ('headline', 'label', 'body', 'emphasis'):
        assert any(n.startswith(role + '-') for n in names), (role, names)


def test_every_word_id_and_section_in_output(d):
    d, tr, timing = d
    generate.generate(d)
    intro = read_scene(d, 'Intro')
    for w in [w for w in tr['words'] if w['section'] == 'Intro']:
        assert f'data-id="{w["id"]}"' in intro
        assert f'"{w["id"]}":' in intro  # timing anchored by id
    assert 'card-intro' in intro  # Task 12: card ids come from slugs
    main = read_scene(d, 'Main')
    assert 'card-main' in main  # Task 12: card ids come from slugs
    ids = json.load(open(os.path.join(d, 'src', 'element_ids.json')))
    assert set(ids) >= {w['id'] for w in tr['words']} | {'Intro', 'Main'}


def test_card_see_through_and_first_scene_has_no_card(d):
    """0.9.1 Tasks 10+12: the chapter card's fill is transparent (the gradient shows through) and
    the lyric lines stay hidden exactly while the card is up (wrapper tween). The FIRST scene
    renders no visible card — the card div is kept (anchors) but empty, with no card/lines
    tweens — so the video opens on the lyrics instead of spelling out 'Intro'."""
    d, tr, timing = d
    generate.generate(d)
    scenes = json.load(open(os.path.join(d, 'src', 'scenes.json')))
    first = open(os.path.join(d, 'src', scenes[0]['file'])).read()
    second = open(os.path.join(d, 'src', scenes[1]['file'])).read()
    # Task 10: no opaque card background anywhere
    for html in (first, second):
        m = re.search(r'\.card\{[^}]*\}', html)
        assert m and 'background:transparent' in m.group(0), (m.group(0) if m else 'no .card rule')
        assert '<div id="lines">' in html, 'lines must be wrapped for the hide tween'
    # Task 10: later scenes hide the lines exactly during the card window (0-1.6 s)
    assert 'tl.to(card' in second and second.count('tl.to(card') == 2
    assert re.search(r'tl\.set\(lines, \{opacity: 0\}, 0\)', second), 'no lines-hide at card start'
    assert re.search(r'tl\.to\(lines, \{opacity: 1, duration: 0\.2\}, 1\.6\)', second)
    assert '>Main<' in second, 'later scenes keep their heading text'
    # Task 12: first scene — empty card, no card/lines tweens, no section text
    assert re.search(r'class="card"></div>', first), 'first scene card must be empty'
    assert 'tl.to(card' not in first and 'tl.set(lines' not in first
    assert '>Intro<' not in first
    ids = json.load(open(os.path.join(d, 'src', 'element_ids.json')))
    assert 'Intro' in ids, 'element_ids must still map the first section to its card'


def test_reveal_onset_equals_word_start(d):
    d, tr, timing = d
    generate.generate(d)
    intro = read_scene(d, 'Intro')
    tmap = {w['id']: w for w in timing['words']}
    emb = json.loads(re.search(r'const T = (\{.*?\});', intro, re.DOTALL).group(1))
    for wid, t in emb.items():
        assert t['start'] == tmap[wid]['start']
        assert t['end'] == tmap[wid]['end']
    assert '}, t.start);' in intro  # 0.8.5 L0: word tweens at explicit absolute positions


def test_emphasis_words_heavier(d):
    d, tr, timing = d
    generate.generate(d)
    intro = read_scene(d, 'Intro')
    assert re.search(r'data-id="w1" class="emph"', intro)  # *quick*


def test_per_aspect_bounds_and_zone_routing(tmp_path):
    for aspect, res in project.ASPECTS.items():
        zones = [{'section': 'Intro', 'rect': [int(res[0] * 0.05), int(res[1] * 0.5),
                                               int(res[0] * 0.9), int(res[1] * 0.45)]}]
        d, tr, timing = make_project(tmp_path / aspect.replace(':', '-'), aspect=aspect, zones=zones)
        generate.generate(d)
        intro = read_scene(d, 'Intro')
        # every .line box must be inside the frame and outside the zone rect
        for m in re.finditer(r'class="line" style="left:(\d+)px;top:(\d+)px;font-size:(\d+)px', intro):
            x, y, fs = int(m.group(1)), int(m.group(2)), int(m.group(3))
            assert 0 <= x < res[0] and 0 <= y < res[1], (aspect, x, y)
            block = (x, y, int(res[0] * 0.84), fs * 1.25)
            zx, zy, zw, zh = zones[0]['rect']
            assert not (block[0] < zx + zw and block[0] + block[2] > zx and
                        block[1] < zy + zh and block[1] + block[3] > zy), (aspect, block, zones[0]['rect'])


def test_uhd_and_25fps_project_settings(tmp_path):
    d, tr, timing = make_project(tmp_path / 'uhd', aspect='16:9', fps=25, res=[3840, 2160])
    generate.generate(d)
    scenes = json.load(open(os.path.join(d, 'src', 'scenes.json')))
    assert os.path.isfile(os.path.join(d, 'src', scenes[0]['file']))


def test_german_hyphenation(d):
    d, tr, timing = d
    from motion_pipeline.generate import hyphenate
    parts = hyphenate('Silbentrennung', 8)
    assert parts[0].endswith('-') and len(parts[0]) <= 8
    assert ''.join(parts).replace('-', '') == 'Silbentrennung'


def test_regenerate_leaves_ai_graphics_untouched(d):
    d, tr, timing = d
    generate.generate(d)
    before = (open(os.path.join(d, 'ai_graphics', 'marker.txt')).read())
    generate.generate(d)
    after = (open(os.path.join(d, 'ai_graphics', 'marker.txt')).read())
    assert before == after == 'ai-owned\n'


def test_generate_without_fonts_falls_back_to_bundled_default(tmp_path, capsys):
    """2026-11-22 user report: a project with fonts:{} must render, not error. The gate stays
    strict for Save; the render path falls back to a bundled family with a printed note."""
    import shutil as _sh

    from projfix import DARK

    from motion_pipeline import project
    from motion_pipeline.scheme import save_scheme
    d = str(tmp_path / 'p')
    _sh.copytree('samples/globe', d, dirs_exist_ok=True)
    p = project.default_project('demo')
    p['fonts'] = {}                      # no fonts configured — the user's case
    project.save(d, p)
    save_scheme(os.path.join(d, 'scheme.json'), DARK)
    from motion_pipeline import align, transcript
    tr = transcript.load(os.path.join(d, 'transcript.txt'))
    open(os.path.join(d, 'transcript_model.json'), 'w').write(json.dumps(tr))
    align.save_timing(os.path.join(d, 'timing.json'), align.estimate_timings(tr, wpm=140))
    from motion_pipeline import generate
    generate.generate(d)                 # must not raise
    out = capsys.readouterr().out
    assert 'no fonts config' in out and 'Montserrat' in out, out
    assert os.path.isdir(os.path.join(d, 'src', 'fonts'))


def test_pages_drive_animation_from_timeline_time_not_wall_clock(tmp_path):
    """0.8.14: the background (and globe) painted from performance.now() on gsap.ticker with a
    requestAnimationFrame fallback, so hyperframes captured frame 0 before the first tick
    (a transparent = black first frame in every master) and forced screenshot capture mode.
    Every page must paint at once and from the timeline's own (seeked) time."""
    import glob
    import shutil as _sh

    from projfix import DARK
    d = str(tmp_path / 'p')
    _sh.copytree('samples/globe', d, dirs_exist_ok=True)
    p = project.default_project('demo')
    p['fonts'] = {}
    project.save(d, p)
    save_scheme(os.path.join(d, 'scheme.json'), DARK)
    tr = transcript.load(os.path.join(d, 'transcript.txt'))
    open(os.path.join(d, 'transcript_model.json'), 'w').write(json.dumps(tr))
    align.save_timing(os.path.join(d, 'timing.json'), align.estimate_timings(tr, wpm=140))
    generate.generate(d)
    pages = sorted(glob.glob(os.path.join(d, 'src', 'scene_*.html')))
    assert pages
    for f in pages:
        html = open(f).read()
        assert not re.search(r'\brequestAnimationFrame\s*\(', html), f
        assert 'performance.now' not in html, f
        assert 'paintBg(0)' in html, f                      # painted before the first capture
        assert 'paintBg(tl.time())' in html, f
        if 'G.draw(' in html:
            assert 'G.draw(tl.time() * 12)' in html, f


def test_generate_removes_scene_pages_from_an_older_layout(tmp_path):
    """0.8.15: the user's project held 130 scene pages for 58 scenes — every layout change (new
    sections, older versions' page names) left its pages behind in src/. src/ scene pages are
    generated ('never edit' per the project's AGENTS.md), so a generate removes the scene_*.html
    files it did not write; anything else in src/ is left alone."""
    d = str(tmp_path / 'p')
    import shutil as _sh

    from projfix import DARK
    _sh.copytree('samples/globe', d, dirs_exist_ok=True)
    p = project.default_project('demo')
    p['fonts'] = {}
    project.save(d, p)
    save_scheme(os.path.join(d, 'scheme.json'), DARK)

    def gen(text):
        open(os.path.join(d, 'transcript.txt'), 'w').write(text)
        tr = transcript.load(os.path.join(d, 'transcript.txt'))
        open(os.path.join(d, 'transcript_model.json'), 'w').write(json.dumps(tr))
        align.save_timing(os.path.join(d, 'timing.json'), align.estimate_timings(tr, wpm=140))
        generate.generate(d)
        return {s['file'] for s in json.load(open(os.path.join(d, 'src', 'scenes.json')))}

    first = gen('# Alpha\none two three\n# Beta\nfour five six\n')
    open(os.path.join(d, 'src', 'keep_me.js'), 'w').write('// not a scene page\n')
    second = gen('# Gamma\nseven eight nine\n')
    on_disk = {f for f in os.listdir(os.path.join(d, 'src')) if f.startswith('scene_') and f.endswith('.html')}
    assert first - second, (first, second)                     # the layout really changed
    assert on_disk == second, sorted(on_disk - second)
    assert os.path.isfile(os.path.join(d, 'src', 'keep_me.js'))
