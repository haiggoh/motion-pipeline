"""part 2 Part C Task 6: AI-picked key-word / takeover text modes (manifest "text" key).

The AI picks word ids in ai_graphics/manifest.json; the generator renders them according to
the CURRENT decisions.text_mode. full / absent / no picks => the page is byte-identical to today.
"""
import glob
import json
import os
import re
import subprocess
import sys

import pytest
from projfix import ROOT, make_project

from motion_pipeline import ai_layer, align, generate, project, transcript


def _setup(tmp_path, mode=None, text=None, name='p'):
    d = make_project(str(tmp_path / name))
    p = project.load(d)
    if mode is not None:
        p.setdefault('decisions', {})['text_mode'] = mode
    project.save(d, p)
    if text is not None:
        os.makedirs(os.path.join(d, 'ai_graphics'), exist_ok=True)
        with open(os.path.join(d, 'ai_graphics', 'manifest.json'), 'w') as f:
            json.dump({'graphics': [], 'text': text}, f)
    return d


def _pages(d):
    generate.generate(d)
    return {os.path.basename(f): open(f).read() for f in sorted(glob.glob(os.path.join(d, 'src', 'scene_*.html')))}


def _ids(html):
    return set(re.findall(r'data-id="(w\d+)"', html))


def _words(d, section):
    tr = json.load(open(os.path.join(d, 'transcript_model.json')))
    return [w['id'] for w in tr['words'] if w['section'] == section]


def _rel(d, wid, scene_start):
    t = {w['id']: w for w in json.load(open(os.path.join(d, 'timing.json')))['words']}
    return t[wid]['start'] - scene_start, t[wid]['end'] - scene_start


TAKEOVER = r"^tl\.set\(document\.querySelectorAll\('\.line'\), \{visibility: '(\w+)'\}, ([\d.]+)\);$"


def _check_graphics(d):
    return subprocess.run([sys.executable, '-m', 'motion_pipeline.render_cli', '--check-graphics', d],
                          capture_output=True, text=True, cwd=ROOT)


def test_full_and_absent_modes_are_byte_identical(tmp_path):
    base = _pages(_setup(tmp_path, name='a'))
    picks = {'keywords': ['w1'], 'takeover': [{'from': 'w1', 'to': 'w3'}]}
    assert _pages(_setup(tmp_path, 'full', picks, name='b')) == base       # full ignores picks
    assert _pages(_setup(tmp_path, None, picks, name='c')) == base         # absent mode ignores picks
    # 0.13.0 (D19): a typed text mode is never silently full — its picks act
    assert _pages(_setup(tmp_path, {'other': 'my own idea'}, picks, name='e')) != base


def test_keywords_page_shows_only_keyword_spans(tmp_path):
    d = _setup(tmp_path, 'keywords', {'keywords': ['w1', 'w3']})
    pages = _pages(d)
    assert _ids(pages['scene_00_welcome.html']) == {'w1', 'w3'}


def test_keywords_page_without_keyword_renders_empty_block(tmp_path):
    d = _setup(tmp_path, 'keywords', {'keywords': ['w1']})               # only Welcome has one
    pages = _pages(d)
    assert _ids(pages['scene_01_explore.html']) == set()
    assert 'class="line"' not in pages['scene_01_explore.html']
    r = _check_graphics(d)
    assert r.returncode == 0, r.stderr
    assert 'Explore' in r.stdout and 'no key word' in r.stdout, r.stdout


def test_takeover_tweens_are_positional(tmp_path):
    d = _setup(tmp_path, 'takeover', {'takeover': [{'from': 'w2', 'to': 'w4'}]})
    page = _pages(d)['scene_00_welcome.html']
    calls = re.findall(r"^tl\.set\(document\.querySelectorAll\('\.line'\), \{visibility: '(\w+)'\}, ([\d.]+)\);$",
                       page, re.MULTILINE)
    s0, _ = _rel(d, 'w2', 0.0)
    _, e1 = _rel(d, 'w4', 0.0)
    assert calls == [('hidden', f'{s0:.3f}'), ('visible', f'{e1:.3f}')], calls
    takeover_lines = [ln for ln in page.splitlines() if "visibility:" in ln]
    assert takeover_lines and not any('delay' in ln for ln in takeover_lines)
    assert _ids(page) == set(_words(d, 'Welcome'))                       # takeover keeps all words


def test_empty_picks_fall_back_to_full_text_with_warning(tmp_path):
    base = _pages(_setup(tmp_path, name='a'))
    d = _setup(tmp_path, 'keywords', {'keywords': []}, name='b')
    assert _pages(d) == base
    r = _check_graphics(d)
    assert ("check-graphics: warning: text_mode 'keywords' is set but manifest.json has no "
            '"keywords" picks — full text renders') in r.stdout, r.stdout
    assert r.returncode == 0, r.stderr                                    # a warning, not a failure


def test_bad_word_id_names_the_field(tmp_path):
    d = _setup(tmp_path, 'keywords', {'keywords': ['w999']})
    words = json.load(open(os.path.join(d, 'transcript_model.json')))['words']
    with pytest.raises(ValueError, match=r'manifest\.json text\.keywords'):
        ai_layer.load_text_picks(d, words)
    d2 = _setup(tmp_path, 'takeover', {'takeover': [{'from': 'w4', 'to': 'w2'}]}, name='q')
    with pytest.raises(ValueError, match=r'manifest\.json text\.takeover'):
        ai_layer.load_text_picks(d2, words)
    d3 = _setup(tmp_path, 'takeover', {'takeover': [{'from': 'w999', 'to': 'w1'}]}, name='u')
    with pytest.raises(ValueError, match=r'manifest\.json text\.takeover\[0\]\.from'):
        ai_layer.load_text_picks(d3, words)
    assert _check_graphics(d).returncode == 3
    assert _check_graphics(d3).returncode == 3


def test_overlapping_takeover_spans_are_accepted(tmp_path):
    d = _setup(tmp_path, 'takeover', {'takeover': [{'from': 'w1', 'to': 'w3'}, {'from': 'w2', 'to': 'w5'}]})
    words = json.load(open(os.path.join(d, 'transcript_model.json')))['words']
    assert ai_layer.load_text_picks(d, words)['takeover'] == [('w1', 'w3'), ('w2', 'w5')]
    calls = re.findall(TAKEOVER, _pages(d)['scene_00_welcome.html'], re.MULTILINE)
    s0, _ = _rel(d, 'w1', 0.0)
    _, e1 = _rel(d, 'w5', 0.0)
    assert calls == [('hidden', f'{s0:.3f}'), ('visible', f'{e1:.3f}')], calls   # ONE merged span


def test_keywords_takeover_mode_does_both(tmp_path):
    d = _setup(tmp_path, 'keywords-takeover', {'keywords': ['w1', 'w3'], 'takeover': [{'from': 'w2', 'to': 'w4'}]})
    page = _pages(d)['scene_00_welcome.html']
    assert _ids(page) == {'w1', 'w3'}
    s0, _ = _rel(d, 'w2', 0.0)
    _, e1 = _rel(d, 'w4', 0.0)
    assert re.findall(TAKEOVER, page, re.MULTILINE) == [('hidden', f'{s0:.3f}'), ('visible', f'{e1:.3f}')]


def test_takeover_mode_with_only_keyword_picks_warns(tmp_path):
    d = _setup(tmp_path, 'takeover', {'keywords': ['w1']})
    r = _check_graphics(d)
    assert ("check-graphics: warning: text_mode 'takeover' is set but manifest.json has no "
            '"takeover" picks — full text renders') in r.stdout, r.stdout
    # 0.13 D20 supersedes 0.12's "stale other-kind picks are ignored": the check now FAILS
    assert r.returncode == 1, r.stderr
    assert ("check-graphics: text.keywords picks are ignored: text mode is 'takeover'") in r.stderr, r.stderr
    assert '"keywords" picks' not in r.stdout                           # the error is stderr, not a warning


def test_cross_page_takeover_clamps_per_page(tmp_path):
    d = _setup(tmp_path, 'takeover', {'takeover': []})
    last = _words(d, 'Welcome')[-1]
    second = _words(d, 'Explore')[1]
    with open(os.path.join(d, 'ai_graphics', 'manifest.json'), 'w') as f:
        json.dump({'graphics': [], 'text': {'takeover': [{'from': last, 'to': second}]}}, f)
    pages = _pages(d)
    scenes = json.load(open(os.path.join(d, 'src', 'scenes.json')))
    pat = r"^tl\.set\(document\.querySelectorAll\('\.line'\), \{visibility: '(\w+)'\}, ([\d.]+)\);$"
    w = re.findall(pat, pages['scene_00_welcome.html'], re.MULTILINE)
    e = re.findall(pat, pages['scene_01_explore.html'], re.MULTILINE)
    s0, _ = _rel(d, last, scenes[0]['start'])
    dur0 = scenes[0]['end'] - scenes[0]['start']
    assert w == [('hidden', f'{s0:.3f}'), ('visible', f'{dur0:.3f}')], w   # clamped to page end
    _, e1 = _rel(d, second, scenes[1]['start'])
    assert e == [('hidden', '0.000'), ('visible', f'{e1:.3f}')], e        # clamped to page start


def _paginated_project(tmp_path):
    d = make_project(str(tmp_path / 'long'))
    with open(os.path.join(d, 'transcript.txt'), 'w') as f:
        f.write('# Intro\n' + ' '.join(f'word{i} lengthy' for i in range(150)) + '\n')
    tr = transcript.load(os.path.join(d, 'transcript.txt'))
    json.dump(tr, open(os.path.join(d, 'transcript_model.json'), 'w'))
    align.save_timing(os.path.join(d, 'timing.json'), align.estimate_timings(tr, wpm=140))
    generate.generate(d)
    scenes = json.load(open(os.path.join(d, 'src', 'scenes.json')))
    p = project.load(d)
    W, H = p['resolution']
    # a PAGE-named zone: planning does not see it, the gate does — a wide full-text block
    # collides at every y; a single short key word clears it
    p['zones'] = [{'section': scenes[1]['name'], 'rect': [int(W * 0.3), 0, W - int(W * 0.3), H]}]
    project.save(d, p)
    return d, scenes


def test_zone_gate_uses_reduced_layout(tmp_path):
    d, scenes = _paginated_project(tmp_path)
    cz = [sys.executable, os.path.join(ROOT, 'tools', 'check_zone.py'), '--project', d]
    r = subprocess.run(cz, capture_output=True, text=True)
    assert r.returncode == 1 and scenes[1]['name'] in r.stdout, (r.returncode, r.stdout)
    p = project.load(d)
    p['decisions'] = {'text_mode': 'keywords'}
    project.save(d, p)
    os.makedirs(os.path.join(d, 'ai_graphics'), exist_ok=True)
    with open(os.path.join(d, 'ai_graphics', 'manifest.json'), 'w') as f:
        json.dump({'graphics': [], 'text': {'keywords': ['w40']}}, f)  # one short word on page 2
    r = subprocess.run(cz, capture_output=True, text=True)
    assert r.returncode == 0, (r.returncode, r.stdout, r.stderr)


@pytest.mark.slow
@pytest.mark.real_render
def test_takeover_hides_text_in_rendered_frame(tmp_path):
    """Three renders: full, takeover(w5..w7), and a background-only reference. BEFORE the span
    full == takeover; INSIDE it takeover == background (text GONE, not merely changed) while
    full != background. The reference must NOT use the takeover code under test (a takeover-built
    reference is tinted by the same mutant and matched it — M3 QC 2026-12-06): key-words mode with
    the only key word on the NEXT page leaves the first page with no text block at all."""
    import numpy as np
    from PIL import Image
    from render_env import render_env_or_skip
    env = render_env_or_skip()

    def render(name, mode, text):
        d = _setup(tmp_path, mode, text, name=name)
        generate.generate(d)
        out = os.path.join(d, 'renders', 'r')
        r = subprocess.run(['bash', os.path.join(ROOT, 'tools', 'render_scene.sh'), '--project', d,
                            '--variant', 'default', '--mode', 'test', '--frames', '0-200', '--out', out],
                           capture_output=True, text=True, timeout=900, env=env)
        assert r.returncode == 0, (r.returncode, r.stderr[-600:])
        master = os.path.join(out, next(f for f in os.listdir(out) if f.endswith('.mov')))
        frames = {}
        for n in (120, 180):            # t=2.0 s before the span, t=3.0 s inside it (w5 starts 2.14 s)
            png = os.path.join(d, f'f{n}.png')
            subprocess.run(['ffmpeg', '-v', 'error', '-i', master, '-vf', f'select=eq(n\\,{n})',
                            '-frames:v', '1', '-y', png], check=True)
            frames[n] = np.asarray(Image.open(png).convert('RGB'), dtype=np.int16)
        return frames

    full = render('full', None, None)
    take = render('take', 'takeover', {'takeover': [{'from': 'w5', 'to': 'w7'}]})
    other_page_word = _words(make_project(str(tmp_path / 'probe')), 'Explore')[0]
    bg = render('bg', 'keywords', {'keywords': [other_page_word]})

    def moved(a, b):
        return float((abs(a - b).max(axis=2) > 32).mean())
    assert moved(full[120], take[120]) < 0.0005, 'before the span the frames must match'
    assert moved(full[180], bg[180]) > 0.0005, 'the full render must show text at 3.0 s'
    assert moved(take[180], bg[180]) < 0.0005, 'inside the span only the background may show'
