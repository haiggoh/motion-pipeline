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
WRAPPER = cs._KNOWN_WRAPPERS[0]
NEEDLE = WRAPPER[0].lower()     # derived: renaming the wrapper moves the guard with it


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
    for bad in (str(tmp_path / 'nope'), _exe(str(tmp_path / 'not-exec'))):
        os.path.isfile(bad) and os.chmod(bad, 0o644)            # exists, but not executable
        with pytest.raises(ValueError, match=r'MP_LAUNCH_CLAUDE_SESSION=.*' + os.path.basename(bad)):
            cs.find_rtc_launcher(env={'MP_LAUNCH_CLAUDE_SESSION': bad}, home=str(tmp_path / 'h'),
                                 path='')


def test_rtc_cache_highest_numeric_version(tmp_path):
    home = str(tmp_path / 'home')
    vers = ('1.7.9', '1.7.12', '1.10.0')        # lexical max would be 1.7.9
    for v in vers:
        _rtc_cache(home, v)
    best = vers[2]
    stale = '2.0.0'                             # newer dir WITHOUT the executable: skipped
    os.makedirs(os.path.join(home, '.claude', 'plugins', 'cache', 'market', 'run-to-completion',
                             stale, 'bin'))
    os.chmod(_rtc_cache(home, '3.0.0'), 0o644)  # newest dir, file present but NOT executable: skipped
    got = cs.find_rtc_launcher(env={}, home=home, path='')
    assert got is not None and os.sep + best + os.sep in got, got


def test_rtc_lookup_precedence_env_then_cache_then_path(tmp_path):
    env_stub = _exe(str(tmp_path / 'env-lcs'))
    home = str(tmp_path / 'home')
    cache_stub = _rtc_cache(home, '1.0.0')
    bindir = tmp_path / 'bin'
    path_stub = _exe(str(bindir / 'launch-claude-session'))
    kw = {'home': home, 'path': str(bindir)}
    assert cs.find_rtc_launcher(env={'MP_LAUNCH_CLAUDE_SESSION': env_stub}, **kw) == env_stub
    assert cs.find_rtc_launcher(env={}, **kw) == cache_stub
    assert cs.find_rtc_launcher(env={}, home=str(tmp_path / 'empty'), path=str(bindir)) == path_stub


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
    assert cs.find_direct_command(path=str(both), env={}) == WRAPPER
    assert cs.find_direct_command(path=str(plain), env={}) == ('claude',)
    assert cs.find_direct_command(path='', env={}) is None


def test_shell_credentials_prefer_plain_claude_over_the_wrapper(tmp_path):
    """Path B follows rtc's order: credentials already in the shell -> plain claude uses them
    (the wrapper would stop at its per-folder key picker, seen in the 0.8.19 dogfood)."""
    both = tmp_path / 'both'
    _exe(str(both / WRAPPER[0]))
    _exe(str(both / 'claude'))
    for var in ('ANTHROPIC_BASE_URL', 'ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_API_KEY',
                'CLAUDE_CODE_OAUTH_TOKEN', 'CLAUDE_CODE_USE_BEDROCK'):
        assert cs.find_direct_command(path=str(both), env={var: 'x'}) == ('claude',), var
    # credential-free model-menu labels are NOT a route
    labels = {'ANTHROPIC_CUSTOM_MODEL_OPTION': 'x', 'ANTHROPIC_CUSTOM_MODEL_OPTION_NAME': 'y'}
    assert cs.find_direct_command(path=str(both), env=labels) == WRAPPER
    assert cs.find_direct_command(path=str(both), env={}) == WRAPPER
    only_wrapper = tmp_path / 'w'
    _exe(str(only_wrapper / WRAPPER[0]))
    assert cs.find_direct_command(path=str(only_wrapper), env={'ANTHROPIC_BASE_URL': 'x'}) == WRAPPER


def test_available_needs_either_route(tmp_path):
    plain = tmp_path / 'plain'
    _exe(str(plain / 'claude'))
    assert cs.available(env={}, home=str(tmp_path / 'h'), path=str(plain)) is True
    assert cs.available(env={}, home=str(tmp_path / 'h'), path='') is False


def test_available_survives_an_invalid_rtc_override(tmp_path):
    """M3 finding 2: a set-but-invalid MP_LAUNCH_CLAUDE_SESSION must not raise inside compose() —
    the row still renders via the direct route; launch() still reports the bad override loudly."""
    plain = tmp_path / 'plain'
    _exe(str(plain / 'claude'))
    env = {'MP_LAUNCH_CLAUDE_SESSION': str(tmp_path / 'moved-away')}
    assert cs.available(env=env, home=str(tmp_path / 'h'), path=str(plain)) is True
    assert cs.available(env=env, home=str(tmp_path / 'h'), path='') is False
    with pytest.raises(ValueError, match='MP_LAUNCH_CLAUDE_SESSION'):
        cs.find_rtc_launcher(env=env, home=str(tmp_path / 'h'), path='')


def test_suite_never_reaches_the_hosts_launchers(tmp_path, monkeypatch):
    """conftest isolation: default lookups must not find this machine's rtc / claude (a test
    would otherwise open real windows and spend real budget). A host that HAS all three is
    planted, so the check cannot pass just because this machine happens to be empty."""
    home, bindir = tmp_path / 'host-home', tmp_path / 'host-bin'
    _rtc_cache(str(home), '1.0.0')
    _exe(str(bindir / 'launch-claude-session'))
    _exe(str(bindir / WRAPPER[0]))
    _exe(str(bindir / 'claude'))
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('PATH', str(bindir) + os.pathsep + os.environ.get('PATH', ''))
    monkeypatch.setenv('MP_LAUNCH_CLAUDE_SESSION', str(bindir / 'launch-claude-session'))
    assert cs.find_rtc_launcher(env=dict(os.environ), home=str(home), path=str(bindir))  # planted host IS findable
    assert cs.available() is False
    r = Runner()
    assert cs.launch('opus', 'max', '/p', 'P', runner=r) == (False, 'Claude Code is not installed')
    assert r.calls == []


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


def _repo_files(root):
    """Every file git would ship or could pick up: tracked AND untracked-not-ignored."""
    out = subprocess.run(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
                         cwd=root, capture_output=True, check=True).stdout.decode().split('\0')
    return [os.path.join(root, t) for t in out if t]


def test_repo_listing_sees_an_untracked_leak(tmp_path):
    repo = tmp_path / 'r'
    repo.mkdir()
    subprocess.run(['git', 'init', '-q', str(repo)], check=True)
    (repo / 'tracked.txt').write_text('clean\n')
    subprocess.run(['git', '-C', str(repo), 'add', 'tracked.txt'], check=True)
    (repo / 'new-notes.md').write_text(f'uses {NEEDLE.upper()} credentials\n')   # never committed
    (repo / '.gitignore').write_text('ignored.md\n')
    (repo / 'ignored.md').write_text(NEEDLE)                                   # ignored: never shipped
    hits = sorted(os.path.basename(h) for h in _files_naming(_repo_files(str(repo))))
    assert hits == ['new-notes.md']


def test_wrapper_name_only_in_claude_session_module():
    files = _repo_files(ROOT)
    assert len(files) > 50                                      # a real listing, not an empty one
    hits = [os.path.relpath(h, ROOT) for h in _files_naming(files)]
    assert hits == [os.path.join('motion_pipeline', 'claude_session.py')], hits


def test_no_model_version_id_in_the_package():
    """Aliases only: a hardcoded model id keeps working until the next model, then goes stale."""
    import re
    pat = re.compile(r'claude-(?:opus|sonnet|haiku)-\d')
    pkg = os.path.join(ROOT, 'motion_pipeline')
    hits = [p for p in _repo_files(ROOT) if p.startswith(pkg + os.sep) and p.endswith('.py')
            and pat.search(open(p, encoding='utf-8').read())]
    assert hits == []

# ---- rtc outcome -> route-neutral status (lines copied from launch-claude-session 1.7.12) ----

STARTED = 'pre-trust: already trusted\nSTARTED pid=4242 session=abc-123 route=launcher lane=llmgw.example\n'
ROUTE_BITS = ('route=', 'lane=', 'llmgw', 'pid=', 'session=', 'transcript=')


@pytest.mark.parametrize('rc,out,ok,status', [
    (0, STARTED + 'REPLIED transcript=/tmp/t.jsonl\n', True, 'Claude session started and replied'),
    (0, STARTED, True, 'Claude session started'),
    (1, 'NOT_STARTED: no new interactive session on this window (tty ttys009) within 90s\n', False,
     'Claude session did not start — check the new Terminal window'),
    (1, STARTED + 'NO_REPLY within 180s — the route or the prompt may have failed (check the window)\n',
     False, 'Claude session started but has not replied yet — check its window'),
    (1, 'PRE_TRUST_FAILED: config locked — no window opened\n', False,
     'could not open a Claude session (launcher exit 1)'),
    (2, 'launch-claude-session: --cwd \'/x\' is not a directory\n', False,
     'could not open a Claude session (launcher exit 2)'),
])
def test_parse_rtc_table(rc, out, ok, status):
    got = cs.parse_rtc(rc, out)
    assert got == (ok, status)
    assert not any(b in got[1] for b in ROUTE_BITS)


class Runner:
    def __init__(self, rc=0, stdout='', stderr='', raise_timeout=False):
        self.calls, self.rc, self.stdout, self.stderr, self.raise_timeout = [], rc, stdout, stderr, raise_timeout

    def __call__(self, argv, timeout, env=None):
        self.calls.append((list(argv), timeout))
        self.envs = getattr(self, 'envs', []) + [env]
        if self.raise_timeout:
            raise subprocess.TimeoutExpired(argv, timeout)
        return subprocess.CompletedProcess(argv, self.rc, self.stdout, self.stderr)


def _rtc_env(tmp_path):
    return {'MP_LAUNCH_CLAUDE_SESSION': _exe(str(tmp_path / 'lcs'))}


def test_launch_rtc_path_calls_runner_once_with_rtc_argv(tmp_path):
    env, r = _rtc_env(tmp_path), Runner(0, STARTED + 'REPLIED transcript=/t\n')
    got = cs.launch('sonnet', 'high', '/proj', 'P', runner=r, env=env, home=str(tmp_path), path='')
    assert got == (True, 'Claude session started and replied')
    assert r.calls == [(cs.rtc_argv(env['MP_LAUNCH_CLAUDE_SESSION'], 'sonnet', 'high', '/proj', 'P'),
                        cs.RTC_TIMEOUT_S)]
    assert cs.RTC_TIMEOUT_S == 300


def test_launch_rtc_failure_never_falls_back(tmp_path):
    plain = tmp_path / 'plain'
    _exe(str(plain / 'claude'))                    # a direct route exists, and must NOT be used
    r = Runner(1, 'NOT_STARTED: no new interactive session\n')
    ok, _ = cs.launch('opus', 'max', '/proj', 'P', runner=r, env=_rtc_env(tmp_path),
                      home=str(tmp_path), path=str(plain))
    assert ok is False and len(r.calls) == 1 and r.calls[0][0][0] != 'osascript'


def test_launch_rtc_timeout_is_named(tmp_path):
    r = Runner(raise_timeout=True)
    assert cs.launch('opus', 'max', '/p', 'P', runner=r, env=_rtc_env(tmp_path), home=str(tmp_path),
                     path='') == (False, 'Claude session launch timed out')


def _unapplescript(s):
    assert s.startswith('"') and s.endswith('"')
    out, i, src = [], 0, s[1:-1]
    while i < len(src):
        if src[i] == '\\' and i + 1 < len(src):
            out.append(src[i + 1])
            i += 2
        else:
            out.append(src[i])
            i += 1
    return ''.join(out)


def test_launch_direct_path_osascript_roundtrip(tmp_path):
    both = tmp_path / 'both'
    _exe(str(both / WRAPPER[0]))
    project, prompt = str(tmp_path / 'a "b" c\'s'), 'say "hi" it\'s'
    r = Runner(0)
    got = cs.launch('opus', 'max', project, prompt, runner=r, env={}, home=str(tmp_path / 'h'),
                    path=str(both))
    assert got == (True, 'Claude session opening in a new Terminal window')
    (argv, _t), = r.calls
    head = 'tell application "Terminal" to do script '
    assert argv[:2] == ['osascript', '-e'] and argv[2].startswith(head)
    assert _unapplescript(argv[2][len(head):]) == cs.direct_inner(WRAPPER, 'opus', 'max', project, prompt)


@pytest.mark.parametrize('mode', ['claude', 'wrapper'])
def test_launch_direct_osascript_failure_status_is_route_neutral(tmp_path, mode):
    """M3 finding 1: a failed/timed-out osascript must not echo the command or stderr into the
    status — the command can name the wrapper, and so can osascript's error text."""
    bindir = tmp_path / mode
    if mode == 'claude':
        _exe(str(bindir / 'claude'))
    else:
        _exe(str(bindir / WRAPPER[0]))
    loud = f'{NEEDLE}: not allowed — cd /p && {NEEDLE} agent claude -- --model opus'
    for r, want in ((Runner(1, '', loud), 'could not open a Claude session (Terminal exit 1)'),
                    (Runner(raise_timeout=True), 'could not open a Claude session (Terminal timed out)')):
        ok, status = cs.launch('opus', 'max', '/p', 'P', runner=r, env={},
                               home=str(tmp_path / 'h'), path=str(bindir))
        assert (ok, status) == (False, want), status
        assert NEEDLE not in status.lower() and 'cd /p' not in status, status


def test_launch_nothing_installed(tmp_path):
    r = Runner()
    assert cs.launch('opus', 'max', '/p', 'P', runner=r, env={}, home=str(tmp_path), path='') == (
        False, 'Claude Code is not installed')
    assert r.calls == []


# ---- 0.8.20: credentials inherited from a RUNNING Claude session are not the user's --------
# (Terminal.app started from a Claude session hands every window that session's env and key —
# 2026-12-05 dogfood: the paid session opened on a capped old key while the user had moved on.)

LEAKED = {'CLAUDECODE': '1', 'CLAUDE_PID': '4242', 'CLAUDE_CODE_SESSION_ID': 's',
          'CLAUDE_CODE_CHILD_SESSION': '1', 'CLAUDE_CODE_ENTRYPOINT': 'cli', 'CLAUDE_PROJECT_DIR': '/x',
          'CLAUDE_CODE_MESSAGING_TOKEN': 't', 'ANTHROPIC_AUTH_TOKEN': 'old-key',
          'ANTHROPIC_BASE_URL': 'https://gw.example', 'ANTHROPIC_CUSTOM_MODEL_OPTION': 'menu-label',
          'PATH': '/usr/bin', 'HOME': '/h'}


@pytest.mark.parametrize('marker', ['CLAUDECODE', 'CLAUDE_PID', 'CLAUDE_CODE_SESSION_ID'])
def test_leaked_session_credentials_do_not_count_as_the_shells(tmp_path, marker):
    both = tmp_path / 'both'
    _exe(str(both / WRAPPER[0]))
    _exe(str(both / 'claude'))
    env = {'ANTHROPIC_AUTH_TOKEN': 'old-key', marker: '1'}
    assert cs.find_direct_command(path=str(both), env=env) == WRAPPER
    assert cs.find_direct_command(path=str(both), env={'ANTHROPIC_AUTH_TOKEN': 'k'}) == ('claude',)


def test_leaked_vars_lists_what_a_new_window_must_drop():
    got = set(cs.leaked_vars(LEAKED))
    assert got == set(LEAKED) - {'PATH', 'HOME', 'ANTHROPIC_CUSTOM_MODEL_OPTION'}   # exactly the leaks
    assert not got & {'PATH', 'HOME', 'ANTHROPIC_CUSTOM_MODEL_OPTION'}     # harmless: kept
    assert cs.leaked_vars({'ANTHROPIC_AUTH_TOKEN': 'k', 'PATH': '/usr/bin'}) == ()   # a real shell


def test_direct_inner_drops_leaked_vars_before_the_command(tmp_path):
    project = str(tmp_path / "it's here")
    parts = shlex.split(cs.direct_inner(WRAPPER, 'opus', 'max', project, 'P',
                                        scrub=('ANTHROPIC_AUTH_TOKEN', 'CLAUDECODE')))
    assert parts[:3] == ['cd', project, '&&']
    assert parts[3:8] == ['env', '-u', 'ANTHROPIC_AUTH_TOKEN', '-u', 'CLAUDECODE']
    assert parts[8:8 + len(WRAPPER)] == list(WRAPPER)
    assert 'env' not in shlex.split(cs.direct_inner(WRAPPER, 'opus', 'max', project, 'P'))


def test_launch_direct_in_a_leaked_env_uses_the_wrapper_and_drops_the_old_key(tmp_path):
    both = tmp_path / 'both'
    _exe(str(both / WRAPPER[0]))
    _exe(str(both / 'claude'))
    r = Runner(0)
    ok, _ = cs.launch('opus', 'max', '/p', 'P', runner=r, env=LEAKED, home=str(tmp_path / 'h'),
                      path=str(both))
    (argv, _t), = r.calls
    inner = _unapplescript(argv[2][len('tell application "Terminal" to do script '):])
    parts = shlex.split(inner)
    assert ok and parts[3] == 'env'
    dropped = {parts[i + 1] for i, x in enumerate(parts) if x == '-u'}
    assert dropped == set(cs.leaked_vars(LEAKED)) and len(dropped) > 2       # every leak, not 2
    assert parts[parts.index(WRAPPER[0]):parts.index(WRAPPER[0]) + len(WRAPPER)] == list(WRAPPER)


def test_launch_rtc_runs_without_the_leaked_vars(tmp_path):
    lcs = _exe(str(tmp_path / 'lcs'))
    env = dict(LEAKED, MP_LAUNCH_CLAUDE_SESSION=lcs)
    r = Runner(0, 'STARTED pid=1\n')
    cs.launch('opus', 'max', '/p', 'P', runner=r, env=env, home=str(tmp_path), path='')
    sent = r.envs[0]
    assert sent is not None
    assert not {'ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_BASE_URL', 'CLAUDECODE', 'CLAUDE_PID'} & set(sent)
    assert not set(cs.leaked_vars(LEAKED)) & set(sent)                            # none of them
    assert set(sent) == set(env) - set(cs.leaked_vars(env))                    # only the leaks go
    assert sent['PATH'] == '/usr/bin' and sent['ANTHROPIC_CUSTOM_MODEL_OPTION'] == 'menu-label'
    # a real shell's own credentials still reach rtc unchanged
    r2 = Runner(0, 'STARTED pid=1\n')
    real = {'ANTHROPIC_AUTH_TOKEN': 'k', 'PATH': '/usr/bin', 'MP_LAUNCH_CLAUDE_SESSION': lcs}
    cs.launch('opus', 'max', '/p', 'P', runner=r2, env=real, home=str(tmp_path), path='')
    assert r2.envs[0]['ANTHROPIC_AUTH_TOKEN'] == 'k'
