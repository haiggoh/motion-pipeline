"""0.8.14 (user 2026-12-02: 'i would prefer the most recent version of ffmpeg too'): the ship gate
fails while the pinned static ffmpeg fallback is behind the source's latest release, or when a
pinned download is dead (the evermeet 7.1 zip 404'd silently until a render needed it)."""
import os
import subprocess
import sys

from motion_pipeline import render_cli

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE = os.path.join(ROOT, 'tools', 'check_ffmpeg_latest.py')
PIN_BUILD = render_cli.FFMPEG_BUILD


def _fake_curl(tmp_path, latest_build, pinned_code=200, fail=False):
    b = tmp_path / 'bin'
    b.mkdir()
    c = b / 'curl'
    c.write_text(f'''#!/bin/bash
{"exit 7" if fail else ""}
for a in "$@"; do url="$a"; done
case "$url" in
  *redirect/latest*) printf '307 https://ffmpeg.martin-riedl.de/download/macos/arm64/{latest_build}/ffmpeg.zip' ;;
  *) printf '{pinned_code} ' ;;
esac
''')
    c.chmod(0o755)
    return str(b)


def _run(tmp_path, latest_build, pinned_code=200, fail=False, hold=None):
    env = dict(os.environ, PATH=_fake_curl(tmp_path, latest_build, pinned_code, fail) + ':' + os.environ['PATH'])
    env.pop('MP_FFMPEG_PIN_HOLD', None)
    if hold:
        env['MP_FFMPEG_PIN_HOLD'] = hold
    return subprocess.run([sys.executable, GATE], capture_output=True, text=True, env=env)


def test_pin_equal_to_latest_passes(tmp_path):
    r = _run(tmp_path, PIN_BUILD)
    assert r.returncode == 0, r.stderr


def test_pin_behind_latest_fails_naming_both(tmp_path):
    r = _run(tmp_path, '1899999999_9.2')
    assert r.returncode == 1 and '9.2' in r.stderr and render_cli.FFMPEG_PIN in r.stderr, r.stderr


def test_dead_pinned_download_fails(tmp_path):
    r = _run(tmp_path, PIN_BUILD, pinned_code=404)
    assert r.returncode == 1 and '404' in r.stderr, r.stderr


def test_unreachable_source_is_not_a_pass(tmp_path):
    r = _run(tmp_path, PIN_BUILD, fail=True)
    assert r.returncode == 1, (r.returncode, r.stderr)


def test_hold_must_name_the_latest_version_exactly(tmp_path):
    (tmp_path / 'a').mkdir()
    (tmp_path / 'b').mkdir()
    assert _run(tmp_path / 'a', '1899999999_9.2', hold='9.2').returncode == 0
    r = _run(tmp_path / 'b', '1899999999_9.3', hold='9.2')       # a newer release: the hold expired
    assert r.returncode == 1 and 'does not name it' in r.stderr, r.stderr


def test_help_prints_usage_and_runs_nothing():
    r = subprocess.run([sys.executable, GATE, '--help'], capture_output=True, text=True)
    assert r.returncode == 0 and 'MP_FFMPEG_PIN_HOLD' in r.stdout
