"""0.13.2: the final whole-branch review's Important findings (F1–F4) and the A13 spec gap,
each RED against v0.13.1 before its fix."""
import json
import os

from projfix import make_project

from motion_pipeline import ai_layer, generate, playbook, project, render_cli


class _FakeCall:
    def __init__(self, rc=0):
        self.rc, self.calls = rc, []

    def __call__(self, cmd, env=None, **kw):
        self.calls.append(cmd)
        return self.rc


def _gen(tmp_path):
    d = make_project(str(tmp_path / 'p'))
    generate.generate(d)
    return d, json.load(open(os.path.join(d, 'src', 'scenes.json')))


def _graphics(d, body='<div id="g1"></div>'):
    g = os.path.join(d, 'ai_graphics')
    os.makedirs(g, exist_ok=True)
    with open(os.path.join(g, 'x.html'), 'w') as f:
        f.write(body)


# F1 — a failed --stills rerun must not leave the previous still looking current
def test_failed_stills_rerun_removes_old_stills(tmp_path, monkeypatch):
    d, scenes = _gen(tmp_path)
    old = os.path.join(d, 'scratch', 'ai-test', 'stills', 'w1.png')
    os.makedirs(os.path.dirname(old))
    open(old, 'wb').write(b'previous still')
    monkeypatch.setattr(render_cli, '_run_render', _FakeCall(rc=1))
    assert render_cli._render_test_stills(d, 'w1', scenes) == 1
    assert not os.path.exists(old)


# F2 — the real render output is a DIRECTORY named <slug>_<S>-<E>.mov (render_scene.sh mkdir -p's
# --out); A9's isfile guard never fired on it. A failed rerun moves it to .stale.mov and says so.
def test_failed_rerun_moves_a_directory_output_aside(tmp_path, monkeypatch, capsys):
    d, scenes = _gen(tmp_path)
    s0 = scenes[0]
    out = os.path.join(d, 'scratch', 'ai-test', f'{s0["slug"]}_{s0["start"]:.1f}-{s0["end"]:.1f}.mov')
    os.makedirs(out)
    open(os.path.join(out, 'scene_00.mov'), 'wb').write(b'previous render')
    monkeypatch.setattr(render_cli, '_run_render', _FakeCall(rc=1))
    assert render_cli.render_test(d) == 1
    stale = out[:-len('.mov')] + '.stale.mov'
    assert not os.path.exists(out) and os.path.isfile(os.path.join(stale, 'scene_00.mov'))
    err = capsys.readouterr()
    assert 'FAILED (exit 1)' in err.err and os.path.basename(stale) in err.err


# F3 — the ignored-picks error names the user's own answers, not the internal effective mode
def test_ignored_picks_error_names_the_saved_answers(tmp_path):
    d, _ = _gen(tmp_path)
    p = project.load(d)
    p['decisions'] = {'text_mode': 'full', 'density': 'key-moments'}   # effective: takeover
    model = json.load(open(os.path.join(d, 'transcript_model.json')))
    errs = render_cli._text_mode_warnings(d, p, model, {'keywords': ['w1'], 'takeover': []})
    assert errs and "'full'" in errs[0] and 'key-moments' in errs[0], errs
    assert "text mode is 'takeover'" not in errs[0]


# F4 — the manifest example a weak model copies must follow section 8 (word-anchored "at")
def test_manifest_example_sfx_is_word_anchored(tmp_path):
    d = make_project(str(tmp_path / 'p'))
    text = open(playbook.write_playbook(d)).read()
    sec3 = text[text.index('## 3 Files and manifest'):text.index('## 4')]
    assert '"at": "' in sec3 and '"offset"' not in sec3, sec3[:600]


# A13 (plan Task 7c) — scratch/ai_graphics-snapshots/, newest 10, skip unchanged, confined
def _snaps(d):
    root = os.path.join(d, 'scratch', 'ai_graphics-snapshots')
    return sorted(os.listdir(root)) if os.path.isdir(root) else []


def test_snapshots_skip_unchanged_and_count_changes(tmp_path):
    d = make_project(str(tmp_path / 'p'))
    for i in range(3):
        _graphics(d, f'<div id="g{i}"></div>')
        assert ai_layer.snapshot_ai_graphics(d)
    assert len(_snaps(d)) == 3
    assert ai_layer.snapshot_ai_graphics(d) is None   # unchanged tree → no new snapshot
    assert len(_snaps(d)) == 3


def test_snapshots_keep_newest_ten_and_delete_nothing_else(tmp_path):
    d = make_project(str(tmp_path / 'p'))
    keep = os.path.join(d, 'scratch', 'ai-test', 'keep.txt')
    os.makedirs(os.path.dirname(keep))
    open(keep, 'w').write('x')
    for i in range(12):
        _graphics(d, f'<div id="g{i}"></div>')
        ai_layer.snapshot_ai_graphics(d)
    names = _snaps(d)
    assert len(names) == 10
    assert open(os.path.join(d, 'scratch', 'ai_graphics-snapshots', names[-1], 'x.html')).read() \
        == '<div id="g11"></div>'
    assert os.path.isfile(keep)


def test_render_test_and_generate_take_snapshots_outside_ai_test(tmp_path, monkeypatch, capsys):
    d, _ = _gen(tmp_path)
    _graphics(d)
    monkeypatch.setattr(render_cli, '_run_render', _FakeCall(rc=0))
    assert render_cli.render_test(d) == 0
    assert len(_snaps(d)) == 1 and 'ai_graphics-snapshots' in capsys.readouterr().out
    assert not [n for n in os.listdir(os.path.join(d, 'scratch', 'ai-test')) if 'snapshot' in n]
    _graphics(d, '<div id="g2"></div>')
    generate.generate(d)
    assert len(_snaps(d)) == 2


def test_snapshots_confine_deletion_to_timestamp_names_inside_their_root(tmp_path):
    """A13's confinement, with planted positives: a stray folder inside the snapshots root and
    files outside it must survive a prune that does delete the two oldest snapshots."""
    d = make_project(str(tmp_path / 'p'))
    root = os.path.join(d, 'scratch', 'ai_graphics-snapshots')
    stray = os.path.join(root, 'stray-keep')
    os.makedirs(stray)
    open(os.path.join(stray, 'note.txt'), 'w').write('mine')
    outside = os.path.join(d, 'scratch', 'keep-root.txt')
    open(outside, 'w').write('mine')
    for i in range(12):
        _graphics(d, f'<div id="g{i}"></div>')
        ai_layer.snapshot_ai_graphics(d)
    snaps = [n for n in os.listdir(root) if n[:4].isdigit()]
    assert len(snaps) == 10, sorted(os.listdir(root))          # the prune DID run
    assert os.path.isdir(stray) and open(os.path.join(stray, 'note.txt')).read() == 'mine'
    assert os.path.isfile(outside)
