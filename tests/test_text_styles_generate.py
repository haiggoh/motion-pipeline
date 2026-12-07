"""Task 5 (0.8.0): generate.py consumes TextStyle — default byte-identical (golden), per-style
span granularity, typewriter determinism, and the zone gate reads the style's layout.

RED before the wiring: the zone test (one-word-center block vs a left zone -> check_zone must
exit 1; with the default layout it exits 0) and the typewriter data-k spans are absent.
"""
import glob
import json
import os
import re
import subprocess

import pytest
from projfix import ROOT, make_project

from motion_pipeline import generate, text_styles
from motion_pipeline import project as project_mod

VENV_PY = os.path.join(ROOT, '.venv', 'bin', 'python')
GOLDEN = os.path.join(ROOT, 'tests', 'fixtures', 'golden_slide_up')


def _gen(sub, style_name=None, zones=None):
    pd = make_project(str(sub / 'proj'))
    p = project_mod.load(pd)
    if style_name:
        p['text_style'] = style_name
    if zones is not None:
        p['zones'] = zones
    project_mod.save(pd, p)
    generate.generate(pd)
    src = os.path.join(pd, 'src')
    return pd, {os.path.basename(f): open(f).read()
                for f in sorted(glob.glob(os.path.join(src, 'scene_*.html')))}


def _t_ids(html):
    i = html.index('const T = ') + len('const T = ')
    obj, _ = json.JSONDecoder().raw_decode(html[i:])
    return set(obj.keys())


SPAN_ID = __import__('re').compile(r'<span [^>]*data-id="([^"]+)"')
SPAN_K = __import__('re').compile(r'data-k="(\d+)"')


def test_default_style_pages_byte_identical_to_golden(tmp_path):
    """Review focus 1: a default project renders exactly the 0.7.x page (golden fixture)."""
    _, pages = _gen(tmp_path)
    golden = {f: open(os.path.join(GOLDEN, f)).read()
              for f in os.listdir(GOLDEN) if f.startswith('scene_')}
    assert set(pages) == set(golden), (sorted(pages), sorted(golden))
    for name in pages:
        assert pages[name] == golden[name], f'{name}: default style output drifted from golden'


@pytest.mark.parametrize('name', sorted(text_styles.STYLES))
def test_every_style_spans_match_granularity(tmp_path, name):
    """Every word id in T is spanned; word styles exactly once, letter styles with data-k."""
    st = text_styles.STYLES[name]
    _, pages = _gen(tmp_path / name, style_name=name)
    assert pages, 'no scene pages generated'
    for page, html in pages.items():
        t_ids = _t_ids(html)
        span_ids = SPAN_ID.findall(html)
        assert span_ids and set(span_ids) == t_ids, (
            f'{name}/{page}: spans vs T mismatch: only-in-T={sorted(t_ids - set(span_ids))} '
            f'only-in-spans={sorted(set(span_ids) - t_ids)}')
        if st.granularity == 'word':
            assert len(span_ids) == len(set(span_ids)), f'{name}/{page}: word id spanned twice'
            assert 'data-k=' not in html
            lines = re.findall(r'<div class="line".*?</div>', html, re.DOTALL)
            multi = any(len(SPAN_ID.findall(ln)) > 1 for ln in lines)
            assert (not multi) or ('</span> <span' in html), f'{name}/{page}: word spans are space-joined'
        else:
            ks = SPAN_K.findall(html)
            assert ks and len(ks) == len(span_ids), f'{name}/{page}: letter spans need data-k'
            # letters of ONE word are adjacent; words are space-joined (0.9.5)
            assert not re.search(r'data-id="([^"]+)"[^>]*>[^<]*</span> <span [^>]*data-id="\1"', html), (
                f'{name}/{page}: letter spans of one word must be adjacent, not spaced')


def test_typewriter_deterministic_with_fixed_seed(tmp_path):
    _, p1 = _gen(tmp_path / 'a', style_name='typewriter')
    _, p2 = _gen(tmp_path / 'b', style_name='typewriter')
    assert p1 == p2, 'typewriter pages must be byte-identical across generations (fixed seed)'
    assert any('MP.random(0x7e57)' in html for html in p1.values()), \
        'the documented per-style seed constant must be in the tween JS'


def _long_proj(sub, style_name, zones):
    """A saved project whose 'Welcome' chapter is a long heading-less-body text (forces
    pagination), with the given text_style and zones."""
    from motion_pipeline import align, transcript
    pd = make_project(str(sub / 'proj'))
    p = project_mod.load(pd)
    p['text_style'] = style_name
    p['zones'] = zones
    text = ' '.join(f'Sentence number {i} has six short words here.' for i in range(60))
    tr = transcript.parse('# Welcome\n' + text + '\n')
    with open(os.path.join(pd, 'transcript_model.json'), 'w') as f:
        json.dump(tr, f)
    align.save_timing(os.path.join(pd, 'timing.json'), align.estimate_timings(tr, wpm=140))
    project_mod.save(pd, p)
    return pd


def _run_gate(pd):
    return subprocess.run([VENV_PY, os.path.join(ROOT, 'tools', 'check_zone.py'),
                           '--project', pd], capture_output=True, text=True)


def test_zone_gate_uses_style_layout(tmp_path):
    """D4: the zone gate plans pages with the project's style layout (shared plan_pages).
    0.8.16: one-word-center shows ONE word at a time in one centred slot (user), so the long
    text fits ONE page while the wide default layout paginates — the discriminant flipped from
    'far more pages' (the stacked-column bug) to 'fewer pages'; both gates pass."""
    zone = {'section': 'Welcome', 'rect': [100, 500, 600, 400]}
    pd = _long_proj(tmp_path / 'owc', 'one-word-center', [zone])
    r = _run_gate(pd)
    assert r.returncode == 0 and 'zones OK' in r.stdout, (r.returncode, r.stdout, r.stderr[-400:])
    generate.generate(pd)
    scenes = json.load(open(os.path.join(pd, 'src', 'scenes.json')))
    first = open(os.path.join(pd, 'src', scenes[0]['file'])).read()
    lines = re.findall(r'<div class="line".*?</div>', first, re.DOTALL)
    assert lines and all(len(SPAN_ID.findall(ln)) == 1 for ln in lines)  # one word per line
    assert len(set(re.findall(r'<div class="line"[^>]*top:(\d+)px', first))) == 1   # ONE slot
    owc_pages = len(scenes)
    pd2 = _long_proj(tmp_path / 'su', 'slide-up', [zone])
    r2 = _run_gate(pd2)
    assert r2.returncode == 0, (r2.returncode, r2.stdout, r2.stderr[-400:])
    generate.generate(pd2)
    su_pages = len(json.load(open(os.path.join(pd2, 'src', 'scenes.json'))))
    # the shared planner consumes the style's layout (one word at a time -> one page; the wide
    # default layout paginates); the gate plans with the same function (D4)
    assert owc_pages == 1 and su_pages >= 2, (owc_pages, su_pages)


def test_zone_gate_full_frame_zone_is_offender(tmp_path):
    """A zone covering the whole frame: no page can fit -> the gate reports OFFENDER, exit 1
    (the same error generate raises). Mutation guard: ignoring zones exits 0 -> RED."""
    p0 = project_mod.default_project('x')
    W, H = p0['resolution']
    zone = {'section': 'Welcome', 'rect': [0, 0, W, H], 'aspect': p0['aspect']}
    pd = _long_proj(tmp_path / 'ff', 'slide-up', [zone])
    r = _run_gate(pd)
    assert r.returncode == 1 and 'OFFENDER' in r.stdout, (r.returncode, r.stdout, r.stderr[-400:])


LINE_DIV = re.compile(r'<div class="line"[^>]*>(.*?)</div>', re.DOTALL)
LETTER = re.compile(r'<span [^>]*data-id="([^"]+)" data-k="(\d+)"[^>]*>(.*?)</span>', re.DOTALL)


def _typewriter_lines(pages):
    """Per line: (visible text with tags stripped, [(word id, piece text), ...] in order)."""
    import html as html_mod
    out = []
    for page in pages.values():
        for inner in LINE_DIV.findall(page):
            pieces = []
            for wid, _k, ch in LETTER.findall(inner):
                ch = html_mod.unescape(ch)
                if pieces and pieces[-1][0] == wid:
                    pieces[-1] = (wid, pieces[-1][1] + ch)
                else:
                    pieces.append((wid, ch))
            out.append((html_mod.unescape(re.sub(r'<[^>]+>', '', inner)), pieces, inner))
    return out


def test_typewriter_keeps_spaces_between_words(tmp_path):
    """0.9.5: letter spans of one word are adjacent, but WORDS are joined by one space —
    the letter join swallowed every word gap, so typewriter text read as one run-on word."""
    _, pages = _gen(tmp_path, style_name='typewriter')
    lines = _typewriter_lines(pages)
    multi = [ln for ln in lines if len(ln[1]) > 1]
    assert multi, 'positive control: the fixture must have a line with two or more words'
    for text, pieces, inner in lines:
        assert text == ' '.join(p for _, p in pieces), (text, pieces)
        # no space between two letter spans of the same word
        assert not re.search(r'data-id="([^"]+)"[^>]*>[^<]*</span> <span [^>]*data-id="\1"', inner)


def test_typewriter_split_word_has_no_inner_space(tmp_path):
    """Review Focus 1: a word hyphenated across lines keeps its letters together on both
    lines, and its data-k offsets run on continuously across the split."""
    from motion_pipeline import align, transcript
    long_word = 'Donaudampfschifffahrtsgesellschaftskapitaensmuetzenhalterverein' * 2
    pd = make_project(str(tmp_path / 'proj'))
    p = project_mod.load(pd)
    p['text_style'] = 'typewriter'
    tr = transcript.parse(f'# Welcome\nA short {long_word} then words.\n')
    with open(os.path.join(pd, 'transcript_model.json'), 'w') as f:
        json.dump(tr, f)
    align.save_timing(os.path.join(pd, 'timing.json'), align.estimate_timings(tr, wpm=140))
    project_mod.save(pd, p)
    generate.generate(pd)
    pages = {os.path.basename(f): open(f).read()
             for f in sorted(glob.glob(os.path.join(pd, 'src', 'scene_*.html')))}
    lines = _typewriter_lines(pages)
    # the long word's id: the one whose letters span more than one line
    seen = {}
    for li, (_t, pieces, _i) in enumerate(lines):
        for wid, _p in pieces:
            seen.setdefault(wid, set()).add(li)
    split = [w for w, ls in seen.items() if len(ls) > 1]
    assert split, 'positive control: the long word must be hyphenated across lines'
    wid = split[0]
    for text, pieces, _inner in lines:
        for w, piece in pieces:
            if w == wid:
                assert ' ' not in piece and piece in text.split(' '), (piece, text)
    ks = [int(k) for page in pages.values() for w, k, _ in LETTER.findall(page) if w == wid]
    assert ks == list(range(len(ks))), 'data-k must run on with no gap across the split'
