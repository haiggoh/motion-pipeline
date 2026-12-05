"""Paid Claude session (plan 2026-12-05): launcher detection (rtc's launch-claude-session: env ->
highest numeric plugin cache -> PATH; a direct wrapper/claude command otherwise), the exact
launch commands, rtc's outcome parsed into route-neutral text, one launch attempt per click, and
a repo-wide guard that the company wrapper is named in ONE module only."""
import os
import shlex
import subprocess

import pytest

from motion_pipeline import claude_session as cs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEEDLE = 'joy' + 'ia'          # built, so this file never carries the literal itself
WRAPPER = cs._KNOWN_WRAPPERS[0]


def _exe(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write('#!/bin/sh\nexit 0\n')
    os.chmod(path, 0o755)
    return path


def _rtc_cache(home, ver):
    return _exe(os.path.join(home, '.claude', 'plugins', 'cache', 'market', 'run-to-completion',
                             ver, 'bin', 'launch-claude-session'))


# ---- detection ---------------------------------------------------------------------------

def test_rtc_env_override_wins_and_invalid_fails_loudly(tmp_path):
    stub = _exe(str(tmp_path / 'lcs'))
    assert cs.find_rtc_launcher(env={'MP_LAUNCH_CLAUDE_SESSION': stub}, home=str(tmp_path / 'h'),
                                path='') == stub
    with pytest.raises(ValueError, match='MP_LAUNCH_CLAUDE_SESSION'):
        cs.find_rtc_launcher(env={'MP_LAUNCH_CLAUDE_SESSION': str(tmp_path / 'nope')},
                             home=str(tmp_path / 'h'), path='')


def test_rtc_cache_highest_numeric_version(tmp_path):
    home = str(tmp_path / 'home')
    vers = ('1.7.9', '1.7.12', '1.10.0')        # lexical max would be 1.7.9
    for v in vers:
        _rtc_cache(home, v)
    best = vers[2]
    stale = '2.0.0'                             # newer dir WITHOUT the executable: skipped
    os.makedirs(os.path.join(home, '.claude', 'plugins', 'cache', 'market', 'run-to-completion',
                             stale, 'bin'))
    got = cs.find_rtc_launcher(env={}, home=home, path='')
    assert got is not None and os.sep + best + os.sep in got, got


def test_rtc_path_fallback_then_none(tmp_path):
    bindir = tmp_path / 'bin'
    stub = _exe(str(bindir / 'launch-claude-session'))
    assert cs.find_rtc_launcher(env={}, home=str(tmp_path / 'h'), path=str(bindir)) == stub
    assert cs.find_rtc_launcher(env={}, home=str(tmp_path / 'h'), path='') is None


def test_wrapper_preferred_over_plain_claude_then_none(tmp_path):
    both, plain = tmp_path / 'both', tmp_path / 'plain'
    _exe(str(both / WRAPPER[0]))
    _exe(str(both / 'claude'))
    _exe(str(plain / 'claude'))
    assert cs.find_direct_command(path=str(both)) == WRAPPER
    assert cs.find_direct_command(path=str(plain)) == ('claude',)
    assert cs.find_direct_command(path='') is None


def test_available_needs_either_route(tmp_path):
    plain = tmp_path / 'plain'
    _exe(str(plain / 'claude'))
    assert cs.available(env={}, home=str(tmp_path / 'h'), path=str(plain)) is True
    assert cs.available(env={}, home=str(tmp_path / 'h'), path='') is False


def test_suite_never_reaches_the_hosts_launchers():
    """conftest isolation: default lookups must not find this machine's rtc / claude (a test
    would otherwise open real windows and spend real budget)."""
    assert cs.available() is False


# ---- commands ----------------------------------------------------------------------------

def test_rtc_argv_exact():
    assert cs.rtc_argv('/x/lcs', 'opus', 'max', '/p', 'PROMPT') == [
        '/x/lcs', '--route', 'auto', '--cwd', '/p', '--prompt', 'PROMPT',
        '--label', 'motion-pipeline graphics', '--', '--model', 'opus', '--effort', 'max']


def test_models_are_aliases_never_version_ids():
    assert cs.MODELS == (('Opus', 'opus'), ('Sonnet', 'sonnet'))


@pytest.mark.parametrize('cmd', [WRAPPER, ('claude',)])
def test_direct_inner_roundtrips_hostile_path(tmp_path, cmd):
    project = str(tmp_path / 'it\'s a "täst" & co')
    prompt = "Read it's playbook first — then ask"
    parts = shlex.split(cs.direct_inner(cmd, 'opus', 'max', project, prompt))
    assert parts[:3] == ['cd', project, '&&']
    rest = parts[3:]
    lead = list(cmd) + (['--'] if cmd != ('claude',) else [])   # a wrapper passes flags after --
    assert rest == lead + ['--model', 'opus', '--effort', 'max', '--', prompt]
    assert '-p' not in rest and '--print' not in rest            # never headless


# ---- the company wrapper is named in exactly one module ----------------------------------

def _files_naming(paths):
    hits = []
    for p in paths:
        try:
            with open(p, encoding='utf-8') as f:
                if NEEDLE in f.read().lower():
                    hits.append(p)
        except (UnicodeDecodeError, OSError):
            continue
    return hits


def test_wrapper_name_only_in_claude_session_module(tmp_path):
    planted = tmp_path / 'planted.md'
    planted.write_text(f'uses {NEEDLE.upper()} credentials\n')
    assert _files_naming([str(planted)]) == [str(planted)]      # the guard can see a leak
    tracked = subprocess.run(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
                             cwd=ROOT, capture_output=True,
                             check=True).stdout.decode().split('\0')
    tracked = [os.path.join(ROOT, t) for t in tracked if t]
    assert len(tracked) > 50                                    # a real listing, not an empty one
    hits = [os.path.relpath(h, ROOT) for h in _files_naming(tracked)]
    assert hits == [os.path.join('motion_pipeline', 'claude_session.py')], hits
