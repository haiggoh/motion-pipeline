"""User 2026-11-30: a test render refused 'hf_version: existing 0.9.16 vs now 0.8.31'. Two bugs:
(1) preflight put node's bin dir FIRST on PATH, so a global hyperframes (hyperframes' own
auto-updater ran `npm install -g hyperframes@0.9.16` into fnm's node) shadowed the pinned one;
(2) render_scene.sh's resume check compared against ${HFV:-0.8.31} before HFV was computed,
so any non-0.8.31 hyperframes refused the SECOND render. RED pre-fix."""
import json
import os
import shutil
import stat
import subprocess
import sys

from projfix import ROOT

from motion_pipeline import project, render_cli


def _fake_hf(d, version):
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, 'hyperframes')
    with open(p, 'w') as f:
        f.write(f'#!/bin/sh\necho {version}\n')
    os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)
    return p


def test_preflight_pinned_hyperframes_wins_over_a_global_one_in_node_bin(tmp_path, monkeypatch):
    pinned = _fake_hf(str(tmp_path / 'pinned' / '.bin'), '0.8.31')
    node = tmp_path / 'node' / 'bin'
    _fake_hf(str(node), '0.9.16')                      # the global npm -g copy
    ff = tmp_path / 'ff'
    ff.mkdir()
    for t in ('ffmpeg', 'ffprobe'):
        shutil.copy(pinned, ff / t)
    monkeypatch.setattr(render_cli, 'find_hyperframes', lambda: pinned)
    monkeypatch.setattr(render_cli, 'node_bin_dir', lambda: str(node))
    monkeypatch.setattr(render_cli, 'ffmpeg_bin', lambda: str(ff / 'ffmpeg'))
    monkeypatch.setenv('PATH', f'{ff}:/usr/bin:/bin')
    env, _ = render_cli.preflight()
    assert shutil.which('hyperframes', path=env['PATH']) == pinned, env['PATH']
    assert env.get('HYPERFRAMES_NO_UPDATE_CHECK') == '1'  # no self-update during our renders


def _render_scene(tmp_path, hf_version_on_path, stored):
    pd = tmp_path / 'proj'
    project.save(str(pd), project.default_project('proj'))
    (pd / 'src').mkdir()   # enough to reach the resume check (before any real render step)
    out = tmp_path / 'out'
    out.mkdir()
    (out / 'render_info.json').write_text(json.dumps(
        {'rev': 'default', 'hf_arm': 'pinned', 'hf_version': stored, 'intermediate': 'ffv1-bgr0'}))
    bindir = tmp_path / 'bin'
    _fake_hf(str(bindir), hf_version_on_path)
    env = {**os.environ, 'PATH': f'{bindir}:{os.environ["PATH"]}', 'MP_PYTHON': sys.executable}
    return subprocess.run(['bash', os.path.join(ROOT, 'tools', 'render_scene.sh'), '--project', str(pd),
                           '--variant', 'default', '--mode', 'test', '--out', str(out)],
                          capture_output=True, text=True, timeout=120, env=env)


def test_resume_check_compares_against_the_hyperframes_that_will_render(tmp_path):
    r = _render_scene(tmp_path, '9.9.9', stored='9.9.9')     # same version both times
    assert 'made differently' not in r.stderr, r.stderr[-500:]


def test_version_change_no_longer_refuses_at_shell_level(tmp_path):
    """0.8.13: the exit-4 resume refusal is deleted — a stored hf_version differing from the
    toolchain no longer refuses in render_scene.sh ('made differently' moved one level up,
    to render_cli + exports.py fingerprints)."""
    r = _render_scene(tmp_path, '9.9.9', stored='0.8.31')
    assert r.returncode != 4 and 'made differently' not in r.stderr, (r.returncode, r.stderr[-500:])
