"""0.13.0 Task 7c (A9–A13): render robustness — a failed rerun must not leave a stale output
(A9), hyperframes' count-only lint must print its detail (A10), spawn failures retry (A11),
the render reports a live ETA (A12), and staging snapshots ai_graphics (A13)."""
import json
import os
import subprocess

import pytest
from projfix import make_project

from motion_pipeline import generate, render_cli

_CUE = 'sfx/x.wav'


def _project(tmp_path, name='p'):
    d = make_project(str(tmp_path / name))
    gdir = os.path.join(d, 'ai_graphics')
    os.makedirs(os.path.join(gdir, 'sfx'), exist_ok=True)
    with open(os.path.join(gdir, _CUE), 'wb') as f:
        f.write(b'RIFFstubWAVE')
    with open(os.path.join(gdir, 'sfx', 'LICENSES.md'), 'w') as f:
        f.write('sfx/x.wav — Test — CC0\n')
    with open(os.path.join(gdir, 'manifest.json'), 'w') as f:
        json.dump({'graphics': [{'id': 'g1', 'file': 'x.html', 'anchor': {'word': 'w1'},
                                 'sfx': [{'file': _CUE}]}], 'text': {}}, f)
    with open(os.path.join(gdir, 'x.html'), 'w') as f:
        f.write('<div id="g1"></div>')
    return d


class _FakeCall:
    """A subprocess.call stub that records the argv and returns a chosen code."""

    def __init__(self, rc=0):
        self.rc, self.calls = rc, []

    def __call__(self, cmd, env=None, **kw):
        self.calls.append(cmd)
        return self.rc


def test_a9_failed_rerun_removes_the_stale_test_output(tmp_path, monkeypatch):
    d = _project(tmp_path)
    generate.generate(d)
    scenes = json.load(open(os.path.join(d, 'src', 'scenes.json')))
    s0 = scenes[0]
    stale = os.path.join(d, 'scratch', 'ai-test', f'{s0["slug"]}_{s0["start"]:.1f}-{s0["end"]:.1f}.mov')
    os.makedirs(os.path.dirname(stale), exist_ok=True)
    with open(stale, 'wb') as f:
        f.write(b'previous render - looks current, is not')
    fake = _FakeCall(rc=1)   # the rerun FAILS
    monkeypatch.setattr(render_cli, '_run_render', fake)
    rc = render_cli.render_test(d)
    assert rc == 1
    assert not os.path.exists(stale), 'a failed rerun left the previous output in place'
    assert fake.calls and any('--out' in c for c in [fake.calls[0]])


def test_a13_staging_snapshots_ai_graphics(tmp_path, monkeypatch):
    d = _project(tmp_path)
    monkeypatch.setattr(render_cli, '_run_render', _FakeCall(rc=0))
    assert render_cli.render_test(d) == 0
    # 0.13.2: the spec's location (plan Task 7c A13), outside the --clean-test-renders tree
    root = os.path.join(d, 'scratch', 'ai_graphics-snapshots')
    snaps = os.listdir(root)
    assert len(snaps) == 1
    snap = os.path.join(root, snaps[0])
    assert os.path.isfile(os.path.join(snap, 'x.html'))
    assert os.path.isfile(os.path.join(snap, 'manifest.json'))


def test_a12_eta_line_from_observed_throughput():
    assert render_cli._eta_line(60, 120, 10.0) == 'ETA: ~0:10 left (60/120 frames, 6.0 fps)'
    assert render_cli._eta_line(0, 120, 5.0) is None      # nothing measured yet
    assert render_cli._eta_line(120, 120, 20.0) is None    # done
    assert render_cli._eta_line(60, 0, 10.0) is None


class _FakePopen:
    """Feeds the render_scene.sh progress-line format and records the argv."""

    def __init__(self, cmd, env=None, **kw):
        self.cmd, self.env = cmd, env
        self._rc = 0

    def wait(self):
        return self._rc

    @property
    def stdout(self):
        return iter(['[render_cli] generate variant default\n',
                     'progress: frame 60/120 scene 1/2\n',
                     'progress: frame 120/120 scene 2/2\n'])


def test_a12_run_render_forwards_progress_and_prints_eta(tmp_path, monkeypatch, capsys):
    made = []
    monkeypatch.setattr(render_cli.subprocess, 'Popen', lambda cmd, **kw: made.append(cmd) or _FakePopen(cmd))
    rc = render_cli._run_render(['bash', 'tools/render_scene.sh', '--project', str(tmp_path)], env={})
    assert rc == 0
    out = capsys.readouterr().out
    assert 'progress: frame 60/120 scene 1/2' in out
    assert 'ETA: ~' in out, out
    assert made[0][0] == 'bash'   # the spawn-seam: the real argv reaches the real spawner


_STUB_HF = '''#!/bin/bash
# A hyperframes stand-in for the A10/A11 seam: the FIRST render call fails with the
# count-only lint line hyperframes prints, every later call runs the real tool.
if [ "$1" = "render" ] && [ ! -f "$HF_FAILED_ONCE" ]; then
  touch "$HF_FAILED_ONCE"
  echo 'Lint: 1 error(s), 0 warning(s)' >&2
  exit 1
fi
exec "$REAL_HF" "$@"
'''


@pytest.mark.slow
@pytest.mark.real_render
def _stubbed_render_env(tmp_path, monkeypatch, stub_text):
    """Point the capture spawn at a stub hyperframes (PATH-first, real toolchain pinned)."""
    import stat
    from render_env import render_env_or_skip
    render_env_or_skip()   # self-skips without the toolchain, like the other real renders
    real = os.path.expanduser('~/.cache/motion-pipeline/toolchain/node_modules/.bin/hyperframes')
    if not os.path.isfile(real):
        real = subprocess.run(['bash', '-lc', 'command -v hyperframes'], capture_output=True,
                              text=True).stdout.strip()
    assert real, 'hyperframes not found for the stub'
    stub_dir = tmp_path / 'stubbin'
    stub_dir.mkdir()
    stub = stub_dir / 'hyperframes'
    stub.write_text(stub_text)
    os.chmod(stub, os.stat(stub).st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv('REAL_HF', real)
    real_preflight = render_cli.preflight_or_setup

    def _stubbed_preflight():
        env, lines = real_preflight()
        # keep every real toolchain path (the frame gate needs the pinned binary's node_modules);
        # put the STUB first on the child's PATH, and pin the module dir the gate resolves from
        return dict(env, PATH=os.pathsep.join([str(stub_dir), env['PATH']]),
                    MP_NODE_MODULES=os.path.join(os.path.dirname(os.path.dirname(real)),
                                                 'node_modules')), lines
    monkeypatch.setattr(render_cli, 'preflight_or_setup', _stubbed_preflight)


_STUB_HF_FOREVER = '''#!/bin/bash
# A hyperframes stand-in that ALWAYS fails the capture with the count-only lint line.
if [ "$1" = "render" ]; then
  echo 'Lint: 1 error(s), 0 warning(s)' >&2
  exit 1
fi
exec "$REAL_HF" "$@"
'''


@pytest.mark.slow
@pytest.mark.real_render
def test_a11_capture_retries_and_recovers(tmp_path, monkeypatch, capfd):
    _stubbed_render_env(tmp_path, monkeypatch, _STUB_HF)   # fails its FIRST render only
    monkeypatch.setenv('HF_FAILED_ONCE', str(tmp_path / 'failed-once'))
    rc = render_cli.render_test(_project(tmp_path, name='r'))
    cap = capfd.readouterr()
    assert rc == 0, cap.err
    assert 'retrying' in cap.err.lower(), cap.err


@pytest.mark.real_render
def test_a10_lint_detail_prints_when_the_capture_fails_for_good(tmp_path, monkeypatch, capfd):
    _stubbed_render_env(tmp_path, monkeypatch, _STUB_HF_FOREVER)
    rc = render_cli.render_test(_project(tmp_path, name='r'))
    cap = capfd.readouterr()
    assert rc == 1, cap.err
    # the count line surfaced, and the "run hyperframes lint for full output" pointer did not
    assert 'Lint: 1 error(s)' in cap.err, cap.err
    assert 'run `hyperframes lint`' not in cap.err, cap.err
    assert 'render FAILED' in cap.err, cap.err          # the retries were exhausted (3 attempts)
    assert 'retrying' in cap.err.lower(), cap.err