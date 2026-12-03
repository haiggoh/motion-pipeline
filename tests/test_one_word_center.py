"""0.8.16 (user 2026-12-03): one-word-center means "one word on screen at a time, period" —
each word replaces the previous one, centred. It rendered as a growing left-aligned column:
every word got its own stacked line and the tween only faded words IN."""
import json
import os
import re
from itertools import pairwise

from test_text_styles_generate import _gen

from motion_pipeline import generate, text_styles

LINE = re.compile(r'<div class="line" data-line="\d+" style="([^"]*)">')


def _styles(html):
    out = []
    for st in LINE.findall(html):
        out.append(dict(kv.split(':', 1) for kv in st.strip(';').split(';')))
    return out


def _t(html):
    i = html.index('const T = ') + len('const T = ')
    return json.JSONDecoder().raw_decode(html[i:])[0]


def test_style_is_flagged_one_at_a_time():
    assert text_styles.STYLES['one-word-center'].one_at_a_time is True
    assert not any(s.one_at_a_time for n, s in text_styles.STYLES.items() if n != 'one-word-center')


def test_every_word_sits_in_one_centred_slot(tmp_path):
    _, pages = _gen(tmp_path, 'one-word-center')
    sx, _, sw, _ = generate.safe_rect(1920, 1080)
    for name, html in pages.items():
        st = _styles(html)
        assert len(st) >= 2, name
        assert len({s['top'] for s in st}) == 1, (name, {s['top'] for s in st})   # ONE slot
        for s in st:
            assert s['left'] == f'{sx}px' and s['width'] == f'{sw}px', s
            assert s['text-align'] == 'center', s


def test_each_word_is_hidden_when_the_next_starts(tmp_path):
    _, pages = _gen(tmp_path, 'one-word-center')
    for name, html in pages.items():
        t = _t(html)
        order = sorted(t, key=lambda k: t[k]['start'])
        for a, b in pairwise(order):
            assert t[a]['out'] == t[b]['start'], (name, a, t[a], t[b])
        assert 'out' not in t[order[-1]], 'the last word stays to the end of the scene'
        assert 'tl.set(el, {opacity: 0}, t.out)' in html
        assert 'Math.min(0.4, t.out - t.start)' in html   # fade-in can never outlive its slot


def test_words_sharing_a_start_never_show_together(tmp_path):
    pd, _ = _gen(tmp_path, 'one-word-center')
    tp = os.path.join(pd, 'timing.json')
    timing = json.load(open(tp))
    w0, w1 = timing['words'][0], timing['words'][1]
    w1['start'] = w0['start']
    json.dump(timing, open(tp, 'w'))
    generate.generate(pd)
    html = open(os.path.join(pd, 'src', 'scene_00_welcome.html')).read()
    t = _t(html)
    first = w0['id']   # transcript order: w0 precedes w1, so w1 (same start) supersedes it
    assert t[first]['out'] <= t[first]['start'], t[first]      # superseded at once
    assert 'if (t.out !== undefined && t.out <= t.start) continue;' in html


def test_fit_uses_the_widest_word_not_a_column():
    style = text_styles.STYLES['one-word-center']
    words = [{'id': f'w{i}', 'text': 'wort', 'emphasized': False} for i in range(40)]
    lines = style.layout(words, 30, 90)
    assert len(generate.fit_lines(style, lines)) == 1
    assert generate.fit_lines(text_styles.STYLES['slide-up'], lines) == lines


def _portrait_owc(tmp_path, text, chapter='Kapitel'):
    from projfix import make_project

    from motion_pipeline import align, project, transcript
    pd = make_project(str(tmp_path / 'p'))
    p = project.load(pd)
    p.update(text_style='one-word-center', aspect='9:16', resolution=[1080, 1920])
    project.save(pd, p)
    tr = transcript.parse(f'# {chapter}\n{text}\n')
    json.dump(tr, open(os.path.join(pd, 'transcript_model.json'), 'w'))
    align.save_timing(os.path.join(pd, 'timing.json'), align.estimate_timings(tr, wpm=140))
    return pd


def test_a_long_word_at_9_16_builds_and_only_that_word_shrinks(tmp_path):
    """Final review (Fable): at 9:16 a 40-char compound made generate refuse the chapter
    ('does not fit one frame') — a regression — and any long word shrank EVERY word of the
    chapter via the shared fit loop. Each word now gets its own font size."""
    pd = _portrait_owc(tmp_path, 'Das Bundesausbildungsförderungsgesetznovelle betrifft uns')
    generate.generate(pd)
    html = open(os.path.join(pd, 'src', 'scene_00_kapitel.html')).read()
    sizes = {re.sub(r'<[^>]+>', '', m.group(2)).strip(): int(m.group(1)) for m in
             re.finditer(r'<div class="line"[^>]*font-size:(\d+)px">(.*?)</div>', html)}
    base = sizes['Das']
    assert sizes['betrifft'] == base and sizes['uns'] == base, sizes          # chapter not shrunk
    assert sizes['Bundesausbildungsförderungsgesetznovelle'] < base, sizes     # only the long word
