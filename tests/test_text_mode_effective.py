"""0.13.0 Task 2 (D8/D19): the renderer reads decisions.effective_text_mode; "No text" hides
every line on every page, heading cards included."""
import glob
import json
import os
import re

from projfix import ROOT, make_project

from motion_pipeline import align, decisions, generate, project, transcript

GOLDEN = os.path.join(ROOT, 'tests', 'fixtures', 'golden_takeover_v0120')
HIDE = r"tl\.set\(document\.querySelectorAll\('\.line'\), \{visibility: 'hidden'\}, ([\d.]+)\);"


def _project(tmp_path, decisions_, text=None, graphics=(), name='p', extra_chapter=False):
    d = make_project(str(tmp_path / name))
    if extra_chapter:
        tp = os.path.join(d, 'transcript.txt')
        with open(tp, 'a') as f:
            f.write('\n# Close\nThe light fades, and the story rests until tomorrow.\n')
        tr = transcript.load(tp)
        with open(os.path.join(d, 'transcript_model.json'), 'w') as f:
            json.dump(tr, f)
        align.save_timing(os.path.join(d, 'timing.json'), align.estimate_timings(tr, wpm=140))
    p = project.load(d)
    p['decisions'] = decisions_
    project.save(d, p)
    ag = os.path.join(d, 'ai_graphics')
    os.makedirs(ag, exist_ok=True)
    man = {'graphics': list(graphics)}
    if text is not None:
        man['text'] = text
    for g in graphics:
        open(os.path.join(ag, g['file']), 'w').write("var r = MP.el('div', {});\n")
    json.dump(man, open(os.path.join(ag, 'manifest.json'), 'w'))
    return d


def _pages(d):
    generate.generate(d)
    return {os.path.basename(f): open(f).read()
            for f in sorted(glob.glob(os.path.join(d, 'src', 'scene_*.html')))}


def test_legacy_takeover_value_renders_unchanged(tmp_path):
    """Review Focus 1: a 0.12 project saved with text_mode 'takeover' renders byte-identical
    to tag v0.12.0 (goldens made by tests/fixtures/golden_takeover_v0120/make_golden.py)."""
    d = _project(tmp_path, {'text_mode': 'takeover', 'density': 'key-moments'},
                 text={'takeover': [{'from': 'w5', 'to': 'w7'}]})
    pages = _pages(d)
    want = sorted(f for f in os.listdir(GOLDEN) if f.endswith('.html'))
    assert sorted(pages) == want
    for name in want:
        assert pages[name] == open(os.path.join(GOLDEN, name)).read(), name


def test_generate_text_mode_is_the_effective_mode():
    for dec in ({'text_mode': 'full', 'density': 'key-moments'}, {'text_mode': {'other': 'x'}},
                {'text_mode': 'none'}, {}, {'text_mode': 'keywords', 'density': 'continuous'}):
        pj = {'decisions': dec}
        assert generate.text_mode(pj) == decisions.effective_text_mode(pj), dec


def test_other_text_mode_applies_manifest_picks(tmp_path):
    """Review Focus 3: the real klosterfrau value with takeover picks — the picks render."""
    d = _project(tmp_path, {'text_mode': {'other': 'full takeover no text'}},
                 text={'takeover': [{'from': 'w5', 'to': 'w7'}]})
    pages = _pages(d)
    # M1 (gemini-3.8-flash): assert the span itself, not merely "some hide" — a mutant that
    # hid from 0.000 regardless of the picks passed the old `assert hides`
    t = {w['id']: w for w in json.load(open(os.path.join(d, 'timing.json')))['words']}
    sc = next(s for s in json.load(open(os.path.join(d, 'src', 'scenes.json')))
              if s['start'] <= t['w5']['start'] < s['end'])
    html = pages[sc['file']]
    assert re.findall(HIDE, html) == [f"{t['w5']['start'] - sc['start']:.3f}"], re.findall(HIDE, html)
    assert (f"tl.set(document.querySelectorAll('.line'), {{visibility: 'visible'}}, "
            f"{t['w7']['end'] - sc['start']:.3f});") in html


def test_no_text_hides_all_lines_every_page(tmp_path):
    """Review Focus 4: 3 pages, a graphic on page 1 only; every page hides its lines at 0.000,
    and every page's heading card is hidden too."""
    d = _project(tmp_path, {'text_mode': 'none'}, extra_chapter=True,
                 graphics=[{'id': 'g1', 'file': 'g.js', 'anchor': {'word': 'w0'}, 'layer': 'above'}])
    pages = _pages(d)
    assert len(pages) == 3, sorted(pages)
    for name, html in pages.items():
        assert '0.000' in re.findall(HIDE, html), f'{name}: lines not hidden from 0.000'
        # M1: nothing re-shows the text at the page end (a set at end-start could flash a frame)
        assert "{visibility: 'visible'}" not in html, f'{name}: lines re-shown under No text'
        m = re.search(r'<div id="(card-[^"]+)" class="card">', html)
        assert m, f'{name}: no heading card element'
        card = m.group(1)
        assert (f"tl.set(document.getElementById('{card}'), {{visibility: 'hidden'}}, 0.000);"
                in html), f'{name}: heading card not hidden'


def test_no_text_ignores_picks(tmp_path):
    """'none' hides the whole page whatever the picks say — a keyword pick never shows."""
    d = _project(tmp_path, {'text_mode': 'none'}, text={'keywords': ['w1']})
    for name, html in _pages(d).items():
        assert re.findall(HIDE, html) == ['0.000'], name


def test_no_text_needs_no_picks_warning(tmp_path, capsys):
    """'none' hides everything by itself: check-graphics must not ask for takeover picks."""
    from motion_pipeline import render_cli
    d = _project(tmp_path, {'text_mode': 'none'})
    p = project.load(d)
    model = json.load(open(os.path.join(d, 'transcript_model.json')))
    render_cli._text_mode_warnings(d, p, model, {'keywords': set(), 'takeover': []})
    assert 'picks' not in capsys.readouterr().out
