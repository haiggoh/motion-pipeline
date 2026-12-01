"""User 2026-11-30: a test render refused 'hf_version: existing 0.9.16 vs now 0.8.31'. Two bugs:
(1) preflight put node's bin dir FIRST on PATH, so a global hyperframes (hyperframes' own
auto-updater ran `npm install -g hyperframes@0.9.16` into fnm's node) shadowed the pinned one;
(2) render_scene.sh's resume check compared against ${HFV:-0.8.31} before HFV was computed,
so any non-0.8.31 hyperframes refused the SECOND render. RED pre-fix."""
import json
import os
import pytest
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


# ---- 0.8.13 Task 4: a toolchain cache counts only at the pinned version (Review Focus 5) ----

def _toolchain(base, version):
    """An npm-shaped hyperframes install under <base>/node_modules; returns (base, bin path)."""
    hf_dir = base / 'node_modules' / 'hyperframes'
    hf_dir.mkdir(parents=True, exist_ok=True)
    (hf_dir / 'package.json').write_text(json.dumps({'name': 'hyperframes', 'version': version}))
    bin_dir = base / 'node_modules' / '.bin'
    bin_dir.mkdir(exist_ok=True)
    hf = bin_dir / 'hyperframes'
    hf.write_text(f'#!/bin/sh\necho {version}\n')
    hf.chmod(hf.stat().st_mode | stat.S_IEXEC)
    return base, hf


def _isolate_toolchain(monkeypatch, tmp_path, tc):
    monkeypatch.setenv('MP_TOOLCHAIN_DIR', str(tc))
    monkeypatch.delenv('MP_HYPERFRAMES', raising=False)
    pin = render_cli.hf_pin()
    pkg = tmp_path / 'pkg'                       # fake package root: no dev node_modules,
    (pkg / 'tools').mkdir(parents=True)           # but a versions.lock.json so hf_pin() works
    (pkg / 'tools' / 'versions.lock.json').write_text(json.dumps({'hyperframes': pin}))
    monkeypatch.setattr(render_cli, 'PKG_ROOT', str(pkg))


def test_toolchain_at_pin_is_used(tmp_path, monkeypatch):
    tc, hf = _toolchain(tmp_path / 'toolchain',render_cli.hf_pin())
    _isolate_toolchain(monkeypatch, tmp_path, tc)
    assert render_cli.find_hyperframes() == str(hf)


def test_stale_toolchain_version_triggers_reinstall(tmp_path, monkeypatch):
    """A cache whose hyperframes != the pin is NOT a candidate: Missing names found and pin,
    so preflight_or_setup() reinstalls instead of rendering on the stale version."""
    tc, _hf = _toolchain(tmp_path / 'toolchain','0.8.31')
    _isolate_toolchain(monkeypatch, tmp_path, tc)
    with pytest.raises(render_cli.Missing) as ei:
        render_cli.find_hyperframes()
    assert '0.8.31' in str(ei.value) and render_cli.hf_pin() in str(ei.value), str(ei.value)


def test_toolchain_without_package_json_is_not_a_candidate(tmp_path, monkeypatch):
    """M3: an executable .bin/hyperframes with a missing/corrupt package.json (found=None)
    must NOT count as a candidate — it goes to Missing, not to a render."""
    tc = tmp_path / 'toolchain'
    bin_dir = tc / 'node_modules' / '.bin'
    bin_dir.mkdir(parents=True)
    hf = bin_dir / 'hyperframes'
    hf.write_text('#!/bin/sh\n')
    hf.chmod(0o755)
    _isolate_toolchain(monkeypatch, tmp_path, tc)
    with pytest.raises(render_cli.Missing):
        render_cli.find_hyperframes()


def test_dev_checkout_at_pin_is_used(tmp_path, monkeypatch):
    """M3: the pin rule applies to BOTH bases — a dev checkout (PKG_ROOT) at the pin is used."""
    pin = render_cli.hf_pin()
    pkg = tmp_path / 'pkg'
    _toolchain(pkg, pin)   # builds pkg/node_modules at the pin
    (pkg / 'tools').mkdir(parents=True)
    (pkg / 'tools' / 'versions.lock.json').write_text(json.dumps({'hyperframes': pin}))
    monkeypatch.setattr(render_cli, 'PKG_ROOT', str(pkg))
    monkeypatch.setenv('MP_TOOLCHAIN_DIR', str(tmp_path / 'empty-tc'))
    monkeypatch.delenv('MP_HYPERFRAMES', raising=False)
    assert render_cli.find_hyperframes() == str(pkg / 'node_modules' / '.bin' / 'hyperframes')


def test_mp_hyperframes_env_stays_authoritative(tmp_path, monkeypatch):
    """M3: MP_HYPERFRAMES wins even when the only toolchain candidate is stale."""
    tc, _hf = _toolchain(tmp_path / 'toolchain','0.8.31')
    _isolate_toolchain(monkeypatch, tmp_path, tc)
    env_hf = tmp_path / 'hf-env'
    env_hf.write_text('#!/bin/sh\n')
    env_hf.chmod(0o755)
    monkeypatch.setenv('MP_HYPERFRAMES', str(env_hf))
    assert render_cli.find_hyperframes() == str(env_hf)


def test_mp_hyperframes_set_but_not_executable_is_named(tmp_path, monkeypatch):
    _isolate_toolchain(monkeypatch, tmp_path, tmp_path / 'tc')
    monkeypatch.setenv('MP_HYPERFRAMES', str(tmp_path / 'nope'))
    with pytest.raises(ValueError, match='MP_HYPERFRAMES'):
        render_cli.find_hyperframes()


def test_preflight_or_setup_reinstalls_a_stale_toolchain(tmp_path, monkeypatch):
    """M3: the reinstall wiring is real — preflight_or_setup() calls setup() when the only
    candidate is stale, then preflight succeeds on the reinstalled pin."""
    tc, _hf = _toolchain(tmp_path / 'toolchain','0.8.31')
    _isolate_toolchain(monkeypatch, tmp_path, tc)
    calls = []

    def fake_setup(dry_run=False):
        calls.append(1)
        _toolchain(tmp_path / 'toolchain',render_cli.hf_pin())   # 'reinstall' at the pin into the same dir
        return 0

    monkeypatch.setattr(render_cli, 'setup', fake_setup)
    monkeypatch.setattr(render_cli, 'ffmpeg_bin', lambda: '/bin/true')
    monkeypatch.setattr(render_cli, 'node_bin_dir', lambda: '/bin')
    _env, _lines = render_cli.preflight_or_setup()
    assert calls, 'preflight_or_setup must reinstall when the only candidate is stale'
