"""tools/env.sh version cache — regression tests for the 2026-11-30 defect cluster.

Line 73 read $MP_TOOLCHAIN_DIR (unset when env.sh is sourced standalone), so the cache path
became /hf-version.check: a read-only-FS write error on every source and a cache that never
persisted. Line 74 probed when the cache was FRESH (find -mmin -1440 matches files younger
than 1440 min — verified empirically), the inverse of "at most once a day"; line 88 would
then print an empty version whenever the probe was skipped. The sentinel-cache tests below
discriminate old from new: a FRESH sentinel must survive untouched (no probe runs), a STALE
sentinel must be replaced by the real pinned version (probe runs, cache restamped).
"""
import json
import os
import shutil
import subprocess
import time

import pytest
from projfix import ROOT

ENV_SH = os.path.join(ROOT, 'tools', 'env.sh')
PIN = json.load(open(os.path.join(ROOT, 'tools', 'versions.lock.json')))['hyperframes']
FNM_NODE_BIN = os.path.join(os.path.expanduser('~/.local/share/fnm/node-versions'),
                            'v24.19.0', 'installation', 'bin')


def _provisioned():
    return bool(shutil.which('fnm')) and os.path.isdir(FNM_NODE_BIN)


def _skip_without_repo_env():
    """env.sh returns before the cache code when the repo's own venv or hyperframes is missing
    (a fresh worktree before `npm ci`), and MP_ROOT is derived from env.sh's own path, so no
    stub can stand in. Skip with the reason instead of failing on an empty GOT= (2026-12-03)."""
    for rel in ('.venv/bin/python', 'node_modules/.bin/hyperframes'):
        if not os.access(os.path.join(ROOT, rel), os.X_OK):
            pytest.skip(f'{rel} missing in the repo — run npm ci / create .venv (env.sh needs it)')


def _source(env_extra, home=None, toolchain=None):
    env = {k: v for k, v in os.environ.items() if k != 'MP_TOOLCHAIN_DIR'}
    if home is not None:
        env['HOME'] = home
    if toolchain is not None:
        env['MP_TOOLCHAIN_DIR'] = toolchain
    env.update(env_extra)
    return subprocess.run(
        ['bash', '-c', f'source "{ENV_SH}"; echo "GOT=$MP_HF_GOT"; echo "CACHE=$MP_HF_CHECK_CACHE"'],
        capture_output=True, text=True, env=env, cwd=ROOT)


def test_cache_path_defaults_under_home_not_root(tmp_path):
    """MP_TOOLCHAIN_DIR unset + HOME=tmp: the cache must land under $HOME, not /hf-version.check."""
    _skip_without_repo_env()
    if not shutil.which('fnm'):
        pytest.skip('fnm not installed on this machine')
    fake_bin = tmp_path / '.local/share/fnm/node-versions/v24.19.0/installation/bin'
    fake_bin.mkdir(parents=True)
    node = fake_bin / 'node'
    node.write_text('#!/bin/sh\necho v24.19.0\n')
    node.chmod(0o755)
    r = _source({'MP_ENV_SKIP_HF_CHECK': '1'}, home=str(tmp_path))
    assert r.returncode == 0, r.stderr
    assert 'Read-only file system' not in r.stderr, r.stderr
    assert f'CACHE={tmp_path}/.cache/motion-pipeline/hf-version.check' in r.stdout, r.stdout


def test_fresh_cache_skips_probe(tmp_path):
    """A fresh stamped cache must be reused verbatim — the probe must NOT run on fresh cache."""
    _skip_without_repo_env()
    if not _provisioned():
        pytest.skip('fnm node 24.19.0 pin not present on this machine')
    cache_dir = tmp_path / 'toolchain'
    cache_dir.mkdir()
    cache = cache_dir / 'hf-version.check'
    cache.write_text('9.9.9-sentinel')
    now = time.time()
    os.utime(cache, (now, now))
    r = _source({}, toolchain=str(cache_dir))
    assert r.returncode == 0, r.stderr
    assert 'GOT=9.9.9-sentinel' in r.stdout, r.stdout + r.stderr  # old inverted code: GOT=<pin>


def test_stale_cache_triggers_probe_and_restarts_pin(tmp_path):
    """A stale (2-day-old) cache must trigger the probe and be restamped with the pin."""
    _skip_without_repo_env()
    if not _provisioned():
        pytest.skip('fnm node 24.19.0 pin not present on this machine')
    cache_dir = tmp_path / 'toolchain'
    cache_dir.mkdir()
    cache = cache_dir / 'hf-version.check'
    cache.write_text('9.9.9-sentinel')
    old = time.time() - 2 * 86400
    os.utime(cache, (old, old))
    r = _source({}, toolchain=str(cache_dir))
    assert r.returncode == 0, r.stderr
    assert f'GOT={PIN}' in r.stdout, r.stdout + r.stderr
    assert cache.read_text() == PIN
