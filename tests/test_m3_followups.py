"""0.13.0 M3 follow-ups (gemini-3.8-flash review, each verified before fixing):
F4 --stills without --render-test must exit 2 on the REAL invocation; F1 a typed {"other": …}
mode must not print the legacy 'text_mode X is set but has no picks' warnings (its picks act);
F2 a cue landing on a DIFFERENT word that starts within 50 ms of the anchor must still warn;
F3 no clash warning when the section base cannot be resolved (scenes.json absent); F5 the
still's staged span must cover the captured frame at the scene's end."""
import json
import os
import subprocess
import sys

import pytest
from projfix import ROOT, make_project

from motion_pipeline import generate, render_cli

_CUE = 'sfx/x.wav'


def _project(tmp_path, mode=None, text=None, name='p'):
    d = make_project(str(tmp_path / name))
    p_render = None
    gdir = os.path.join(d, 'ai_graphics')
    os.makedirs(os.path.join(gdir, 'sfx'), exist_ok=True)
    with open(os.path.join(gdir, _CUE), 'wb') as f:
        f.write(b'RIFFstubWAVE')
    with open(os.path.join(gdir, 'sfx', 'LICENSES.md'), 'w') as f:
        f.write('sfx/x.wav — Test — CC0\n')
    with open(os.path.join(gdir, 'manifest.json'), 'w') as f:
        json.dump({'graphics': [{'id': 'g1', 'file': 'x.html', 'anchor': {'word': 'w1'},
                                 'sfx': [{'file': _CUE}]}], 'text': text or {}}, f)
    with open(os.path.join(gdir, 'x.html'), 'w') as f:
        f.write('<div id="g1"></div>')
    if mode is not None:
        from motion_pipeline import project as pm
        p_render = pm.load(d)
        p_render.setdefault('decisions', {})['text_mode'] = mode
        pm.save(d, p_render)
    return d


def test_f4_stills_without_render_test_exits_2_on_the_real_invocation(tmp_path):
    d = _project(tmp_path)
    r = subprocess.run([sys.executable, '-m', 'motion_pipeline.render_cli',
                        '--project', d, '--mode', 'test', '--stills', 'w1'],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert 'stills' in r.stderr, r.stderr


def test_f1_typed_mode_does_not_print_the_legacy_no_picks_warnings(tmp_path):
    d = _project(tmp_path, text={'keywords': ['w1']}, name='typed')
    with open(os.path.join(d, 'project.json')) as f:
        proj = json.load(f)
    proj.setdefault('decisions', {})['text_mode'] = {'other': 'calm preset'}
    with open(os.path.join(d, 'project.json'), 'w') as f:
        json.dump(proj, f)
    r = subprocess.run([sys.executable, '-m', 'motion_pipeline.render_cli', '--check-graphics', d],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stderr
    assert "text_mode 'keywords-takeover' is set" not in r.stdout, r.stdout
    assert 'is set but manifest.json has no' not in r.stdout, r.stdout


def test_f2_clash_warns_for_a_word_50ms_after_the_anchor(tmp_path):
    d = _project(tmp_path, name='clash')
    generate.generate(d)
    tm = json.load(open(os.path.join(d, 'timing.json')))
    mj = json.load(open(os.path.join(d, 'transcript_model.json')))
    if len(tm['words']) < 2:
        pytest.skip('fixture has a single word')
    w1, w2 = tm['words'][0], tm['words'][1]
    # force the M3 edge: the second word starts 40 ms after the anchor (inside the 50 ms window)
    tm['words'][1]['start'] = round(w1['start'] + 0.04, 6)
    with open(os.path.join(d, 'timing.json'), 'w') as f:
        json.dump(tm, f)
    w2 = tm['words'][1]
    text2 = next(w['text'] for w in mj['words'] if w['id'] == w2['id'])
    with open(os.path.join(d, 'ai_graphics', 'manifest.json'), 'w') as f:
        json.dump({'graphics': [{'id': 'g1', 'file': 'x.html', 'anchor': {'word': w1['id']},
                                 'sfx': [{'file': _CUE, 'offset': 0.04}]}], 'text': {}}, f)
    r = subprocess.run([sys.executable, '-m', 'motion_pipeline.render_cli', '--check-graphics', d],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stderr
    want = f'check-graphics: warning: g1 cue 0 lands on {w2["id"]} "{text2}" — anchor it with "at": "{w2["id"]}"'
    assert want in r.stdout, r.stdout


def test_f3_no_clash_warning_when_the_section_base_is_unresolvable(tmp_path):
    d = _project(tmp_path, name='nosec')
    generate.generate(d)
    tm = json.load(open(os.path.join(d, 'timing.json')))
    mj = json.load(open(os.path.join(d, 'transcript_model.json')))
    first = tm['words'][0]
    last_section = mj['sections'][-1]['name']   # a real section name from the fixture
    with open(os.path.join(d, 'ai_graphics', 'manifest.json'), 'w') as f:
        json.dump({'graphics': [{'id': 'g2', 'file': 'x.html',
                                 'anchor': {'section': last_section},
                                 'sfx': [{'file': _CUE, 'offset': first['start']}]}],
                   'text': {}}, f)
    os.remove(os.path.join(d, 'src', 'scenes.json'))
    r = subprocess.run([sys.executable, '-m', 'motion_pipeline.render_cli', '--check-graphics', d],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 0, r.stderr
    assert 'lands on' not in r.stdout, r.stdout


class _FakeRun:
    def __init__(self, rc=0):
        self.rc, self.calls = rc, []

    def __call__(self, cmd, env=None, **kw):
        self.calls.append(cmd)
        return self.rc


def test_f5_still_span_covers_the_captured_frame(tmp_path, monkeypatch):
    d = _project(tmp_path, name='span')
    generate.generate(d)
    fps = json.load(open(os.path.join(d, 'project.json')))['fps']
    scenes = json.load(open(os.path.join(d, 'src', 'scenes.json')))
    s0 = scenes[0]
    # a scene whose duration is NOT a whole number of frames (M3 F5's exact case)
    s0['end'] = round(s0['start'] + 1.02, 6)          # 30.6 frames at 30 fps
    scenes[0] = s0
    with open(os.path.join(d, 'src', 'scenes.json'), 'w') as f:
        json.dump(scenes, f)
    fake = _FakeRun(rc=0)
    monkeypatch.setattr(render_cli, '_run_render', fake)
    t = s0['end'] - 1e-6
    rc = render_cli.render_test(d, stills=f'{t:.3f}')
    assert rc == 0
    frame = int(fake.calls[0][fake.calls[0].index('--frames') + 1].split('-')[0])
    staged = os.path.join(d, 'scratch', 'ai-test', '_proj', 'src', s0['file'])
    dur = float(open(staged).read().split('data-duration="')[1].split('"')[0])
    assert dur * fps >= frame + 1, (dur, frame, fps)   # the page must COVER the captured frame