"""0.13.0 Task 6: SFX cues anchored to their own word ("at") — Review Focus 5, the unknown-id
rejection, and the offset-clash warning. Legacy offset-only cues keep byte-identical times."""
import json
import os
import subprocess
import sys

import pytest
from projfix import ROOT, make_project

from motion_pipeline import ai_layer, audio_mux

_CUE = 'sfx/x.wav'


def _project(tmp_path, name='p', cues=None):
    d = make_project(str(tmp_path / name))
    gdir = os.path.join(d, 'ai_graphics')
    os.makedirs(os.path.join(gdir, 'sfx'), exist_ok=True)
    with open(os.path.join(gdir, _CUE), 'wb') as f:
        f.write(b'RIFFstubWAVE')
    with open(os.path.join(gdir, 'sfx', 'LICENSES.md'), 'w') as f:
        f.write('sfx/x.wav — Test — CC0\n')
    if cues is not None:
        with open(os.path.join(gdir, 'manifest.json'), 'w') as f:
            json.dump({'graphics': [{'id': 'g1', 'file': 'x.html', 'anchor': {'word': 'w1'},
                                     'sfx': cues}], 'text': {}}, f)
        with open(os.path.join(gdir, 'x.html'), 'w') as f:
            f.write('<div id="g1"></div>')
    tm = json.load(open(os.path.join(d, 'timing.json')))
    mj = json.load(open(os.path.join(d, 'transcript_model.json')))
    return d, tm, mj


def _check(d):
    return subprocess.run([sys.executable, '-m', 'motion_pipeline.render_cli', '--check-graphics', d],
                          capture_output=True, text=True, cwd=ROOT)


def test_sfx_at_follows_retimed_word(tmp_path):
    d, tm, mj = _project(tmp_path, 'at', [{'file': _CUE, 'at': 'w5', 'offset': 0.2}])
    base = audio_mux.sfx_cues(d, tm, mj)[0]
    w5 = next(w for w in tm['words'] if w['id'] == 'w5')
    assert base['time'] == pytest.approx(w5['start'] + 0.2)
    w1 = next(w for w in tm['words'] if w['id'] == 'w1')
    assert base['time'] != pytest.approx(w1['start'] + 0.2)      # the anchor is NOT used
    tm2 = json.loads(json.dumps(tm))                             # retiming moves the cue
    for w in tm2['words']:
        if w['id'] == 'w5':
            w['start'] += 1.5
    moved = audio_mux.sfx_cues(d, tm2, mj)[0]
    assert moved['time'] == pytest.approx(w5['start'] + 1.5 + 0.2)


def test_legacy_offset_cues_stay_unchanged(tmp_path):
    d, tm, mj = _project(tmp_path, 'legacy', [{'file': _CUE, 'offset': 0.4}])
    w1 = next(w for w in tm['words'] if w['id'] == 'w1')
    out = audio_mux.sfx_cues(d, tm, mj)
    assert len(out) == 1
    assert sorted(out[0]) == ['file', 'gain_db', 'graphic', 'time']
    assert out[0]['time'] == pytest.approx(w1['start'] + 0.4)
    assert out[0]['gain_db'] == 0.0


def test_sfx_at_unknown_word_fails(tmp_path):
    d, _, mj = _project(tmp_path, 'bad', [{'file': _CUE, 'at': 'w999'}])
    with pytest.raises(ValueError) as e:
        ai_layer.load_manifest(d, mj['words'])
    assert 'w999' in str(e.value) and 'g1' in str(e.value), str(e.value)
    r = _check(d)
    assert r.returncode == 3, (r.stdout, r.stderr)                # manifest invalid → project error
    assert 'w999' in r.stderr, r.stderr


def test_offset_cue_landing_on_other_word_warns(tmp_path):
    d, tm, mj = _project(tmp_path, 'c1')
    w1 = next(w for w in tm['words'] if w['id'] == 'w1')
    w3 = next(w for w in tm['words'] if w['id'] == 'w3')
    off = round(w3['start'] - w1['start'], 6)
    d, tm, mj = _project(tmp_path, 'c2', [{'file': _CUE, 'offset': off}])
    r = _check(d)
    assert r.returncode == 0, r.stderr
    text = next(w['text'] for w in mj['words'] if w['id'] == 'w3')
    want = (f'check-graphics: warning: g1 cue 0 lands on w3 "{text}" — '
            f'anchor it with "at": "w3"')
    assert want in r.stdout, r.stdout


def test_offset_zero_cue_does_not_warn(tmp_path):
    d, _, _ = _project(tmp_path, 'z1', [{'file': _CUE, 'offset': 0.0}])
    r = _check(d)
    assert r.returncode == 0, r.stderr
    assert 'lands on' not in r.stdout, r.stdout


def test_at_cue_never_warns_of_a_clash(tmp_path):
    d, _, _ = _project(tmp_path, 'z2', [{'file': _CUE, 'at': 'w3', 'offset': 0.0}])
    r = _check(d)
    assert r.returncode == 0, r.stderr
    assert 'lands on' not in r.stdout, r.stdout