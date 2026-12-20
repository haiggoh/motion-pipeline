"""Paid Claude session (plan 2026-12-05): launcher detection (rtc's launch-claude-session: env ->
highest numeric plugin cache -> PATH; a direct wrapper/claude command otherwise), the exact
launch commands, rtc's outcome parsed into route-neutral text, one launch attempt per click, and
a repo-wide guard that the company wrapper is named in ONE module only."""
import os
import re
import shlex
import subprocess

import pytest
import spawnfence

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


@pytest.mark.parametrize('surface', ['terminal', 'herdr', 'desktop'])
def test_rtc_argv_carries_a_non_auto_surface(surface):
    """K10 dogfood 2026-12-15: rtc is route A whenever installed, so the TUI toggle must reach
    it. auto stays byte-identical (also safe for an rtc that predates --surface)."""
    argv = cs.rtc_argv('/x/lcs', 'opus', 'max', '/p', 'PROMPT', surface=surface)
    assert argv[argv.index('--surface') + 1] == surface
    assert argv.index('--surface') < argv.index('--')      # rtc's own flag, not claude's
    assert cs.rtc_argv('/x/lcs', 'opus', 'max', '/p', 'PROMPT', surface='auto') == \
        cs.rtc_argv('/x/lcs', 'opus', 'max', '/p', 'PROMPT')


def test_launch_rtc_path_passes_the_toggle_surface(tmp_path):
    env, r = _rtc_env(tmp_path), Runner(0, 'SPAWNED desktop draft\n')
    cs.launch('sonnet', 'high', '/proj', 'P', runner=r, env=env, home=str(tmp_path), path='',
              surface='desktop')
    (argv, _), = r.calls
    assert argv[0] == env['MP_LAUNCH_CLAUDE_SESSION']
    assert argv[argv.index('--surface') + 1] == 'desktop'


def test_real_rtc_parses_the_desktop_argv_into_a_desktop_open(tmp_path):
    """Seam: the INSTALLED rtc launch-claude-session receives the exact argv mp builds and opens
    the desktop surface. SPAWN_SINK records instead of opening; CLAUDE_CONFIG_DIR keeps its
    pre-trust write in tmp."""
    import pwd                          # conftest points HOME at tmp: look up the REAL cache
    rtc = cs.find_rtc_launcher(env={}, home=pwd.getpwuid(os.getuid()).pw_dir)
    if not rtc:
        pytest.skip('run-to-completion launch-claude-session not installed')
    proj = tmp_path / 'proj'
    proj.mkdir()
    (tmp_path / 'cfg').mkdir()          # rtc >= 1.17 takes a .claude.json.lock inside it
    sink = tmp_path / 'sink.jsonl'
    env = {k: v for k, v in os.environ.items() if k not in cs.leaked_vars(os.environ)}
    env.update(SPAWN_SINK=str(sink), CLAUDE_CONFIG_DIR=str(tmp_path / 'cfg'), HOME=str(tmp_path))
    # rtc >= 1.19 refuses a launch with no usable route; a token-less local-proxy URL is one. Port 9
    # is closed and nothing calls it: SPAWN_SINK records the open instead of performing it.
    env['ANTHROPIC_BASE_URL'] = 'http://127.0.0.1:9'
    argv = cs.rtc_argv(rtc, 'sonnet', 'high', str(proj), 'P', surface='desktop')
    r = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=60)
    assert 'SPAWNED desktop' in r.stdout, (r.returncode, r.stdout, r.stderr)
    assert '"surface": "desktop"' in sink.read_text()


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


# ---- 0.11.6: a window that opened but died must say WHY (user 2026-12-15: neither surface
# launched in 0.11.5 and nothing anywhere said what the window actually printed) ----

WINDOW_DIED = ('EXITED_EARLY after 12s: the window\'s command is no longer running. Window tail:\n'
               '  | === Claude opened this window to motion-pipeline graphics ===\n'
               '  | Failed to spawn process: No such file or directory\n')


def test_parse_rtc_surfaces_the_masked_window_tail():
    """The kit already masks every token-shaped string in its window tail, so those lines are
    the ONLY evidence of why a window died — passing them through is the whole fix."""
    ok, status = cs.parse_rtc(1, 'NOT_STARTED: no new interactive session on tty ttys009\n',
                               WINDOW_DIED)
    assert ok is False
    assert 'Failed to spawn process: No such file or directory' in status, status
    assert not any(b in status for b in ROUTE_BITS), status


def test_parse_rtc_window_report_absent_keeps_the_generic_status():
    """No EXITED_EARLY lines (a usage error, a trust failure) must read exactly as before."""
    assert cs.parse_rtc(1, 'NOT_STARTED: nothing\n', 'some unrelated driver noise\n') == (
        False, 'Claude session did not start — check the new Terminal window')


def test_parse_rtc_never_shows_an_unlisted_stderr_line():
    """M3 finding 1: stderr can carry the wrapper's name, so ONLY the kit's two known-prefix
    lines pass through — an arbitrary line is dropped even when it looks diagnostic."""
    ok, status = cs.parse_rtc(1, 'NOT_STARTED: nothing\n',
                              f'{NEEDLE} agent claude is the launcher\n')
    assert ok is False and NEEDLE not in status.lower(), status


def test_window_report_masks_a_route_name_and_a_token_on_a_tail_line():
    """The whitelist stops arbitrary stderr, but a window TAIL line can still name the launch
    route (`zsh: permission denied: /opt/bin/<wrapper>`) or echo a token-shaped string — the kit's
    own mask is a heuristic, so mask both here, where the line is finally chosen for display."""
    tail = (WINDOW_DIED
            + f'  | zsh: permission denied: /opt/bin/{NEEDLE}\n'
            + '  | Authorization: Bearer sk-ant-api03-' + 'A' * 48 + '\n')
    ok, status = cs.parse_rtc(1, 'NOT_STARTED: nothing\n', tail)
    assert ok is False
    assert NEEDLE not in status.lower(), status
    assert 'sk-ant-api03-' + 'A' * 48 not in status, status
    assert 'Failed to spawn process: No such file or directory' in status, status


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


def test_launch_direct_path_hands_the_exact_command_to_the_spawn_kit(tmp_path):
    """K8: route B opens through the vendored spawn kit; the kit receives the exact inner
    command (direct_inner minus its `cd`, which the kit builds itself — realpath'd)."""
    both = tmp_path / 'both'
    _exe(str(both / WRAPPER[0]))
    project, prompt = str(tmp_path / 'a "b" c\'s'), 'say "hi" it\'s'
    r = Runner(0, 'SPAWNED terminal 1234\n')
    got = cs.launch('opus', 'max', project, prompt, runner=r, env={}, home=str(tmp_path / 'h'),
                    path=str(both))
    assert got == (True, 'Claude session opening in a new Terminal window')
    (argv, timeout), = r.calls
    assert timeout == cs.SPAWN_TIMEOUT_S
    assert argv[:3] == ['sh', os.path.join(ROOT, 'lib', 'spawn', 'spawn.sh'), 'open']
    assert argv[argv.index('--surface') + 1] == 'auto'
    assert argv[argv.index('--model') + 1] == 'opus'
    assert argv[argv.index('--cwd') + 1] == os.path.realpath(project)
    want = shlex.split(
        cs.direct_inner(WRAPPER, 'opus', 'max', os.path.realpath(project), prompt))[3:-1]
    assert argv[argv.index('--') + 1:] == want      # prompt rides --prompt-file, kit appends it


@pytest.mark.parametrize('mode', ['claude', 'wrapper'])
def test_launch_direct_spawn_failure_status_is_route_neutral(tmp_path, mode):
    """M3 finding 1: a failed/timed-out spawn must not echo the command or stderr into the
    status — the command can name the wrapper, and so can the kit's stderr noise."""
    bindir = tmp_path / mode
    if mode == 'claude':
        _exe(str(bindir / 'claude'))
    else:
        _exe(str(bindir / WRAPPER[0]))
    loud = f'{NEEDLE}: not allowed — cd /p && {NEEDLE} agent claude -- --model opus'
    for r, want in ((Runner(1, '', loud), 'could not open a Claude session (exit 1)'),
                    (Runner(1, 'FAILED no GUI session\n', loud),
                     'could not open a Claude session (no GUI session)'),
                    (Runner(raise_timeout=True), 'could not open a Claude session (launch timed out)')):
        ok, status = cs.launch('opus', 'max', '/p', 'P', runner=r, env={},
                               home=str(tmp_path / 'h'), path=str(bindir))
        assert (ok, status) == (False, want), status
        assert NEEDLE not in status.lower() and 'cd /p' not in status, status


def test_spawn_kit_process_runs_with_a_scrubbed_env(tmp_path, monkeypatch):
    """Final review 2026-12-14 (HIGH): route B handed the full parent env (identity markers
    + ANTHROPIC_* credentials) to the spawn kit process and its hc/pretrust children — the
    inner `env -u` only scrubs the claude child. The kit call must get the scrubbed env."""
    both = tmp_path / 'both'
    _exe(str(both / 'claude'))
    for k, v in LEAKED.items():
        monkeypatch.setenv(k, v)
    seen = {}

    class EnvRunner:
        def __call__(self, argv, timeout, env=None):
            seen['env'] = env

            class R:
                returncode = 0
                stdout = 'SPAWNED terminal 1\n'
            return R()

    ok, _ = cs.launch('opus', 'max', '/p', 'P', runner=EnvRunner(), env={},
                      home=str(tmp_path / 'h'), path=str(both))
    assert ok
    env = seen['env']
    assert env is not None, "the kit call must receive an explicit env, not inherit os.environ"
    dropped = set(cs.leaked_vars(LEAKED))
    assert dropped and all(k not in env for k in dropped), \
        f"leaked vars reached the kit process: {dropped & set(env)}"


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


def test_launch_direct_in_a_leaked_env_drops_the_old_key_before_the_command(tmp_path):
    both = tmp_path / 'both'
    _exe(str(both / WRAPPER[0]))
    _exe(str(both / 'claude'))
    r = Runner(0, 'SPAWNED terminal 1\n')
    ok, _ = cs.launch('opus', 'max', '/p', 'P', runner=r, env=LEAKED, home=str(tmp_path / 'h'),
                      path=str(both))
    assert ok
    (argv, _t), = r.calls
    parts = argv[argv.index('--') + 1:]       # the ARGV the kit runs in the new window
    assert parts[0] == 'env'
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


# ---- K8: route B opens through the vendored spawn kit, SPAWN_SINK-fenced (never a real window) ----


def _direct_kw(tmp_path):
    bindir = tmp_path / 'bin'
    _exe(str(bindir / 'claude'))
    return {'home': str(tmp_path / 'h'), 'path': str(bindir)}


class RecRunner:
    """Delegates to the real subprocess and keeps the result (seam tests need stdout)."""

    def __init__(self):
        self.calls = []
        self.r = None

    def __call__(self, argv, timeout, env=None):
        self.calls.append((list(argv), timeout))
        self.r = subprocess.run(argv, capture_output=True, text=True, env=env)
        return self.r


def test_launch_surface_desktop_writes_exactly_one_desktop_sink_line(tmp_path, monkeypatch):
    """2a: surface='desktop' -> one sink line, surface desktop, a claude://code/new draft URL
    carrying q= (the prompt) and folder= (the real-pathed cwd)."""
    from urllib.parse import parse_qs, urlparse
    sink = tmp_path / 'sink.jsonl'
    dlog = spawnfence.fence(monkeypatch, tmp_path, sink)
    proj = tmp_path / 'pro ject'          # spaces
    proj.mkdir()
    r = RecRunner()
    ok, status = cs.launch('opus', 'max', str(proj), 'PROMPT "x"', runner=r, env={},
                           surface='desktop', **_direct_kw(tmp_path))
    assert ok is True and 'Desktop' in status, status
    assert 'SPAWNED desktop draft sink pick=opus' in r.r.stdout, r.r.stdout
    kit = spawnfence.kit_lines(sink)
    assert len(kit) == 1, spawnfence.records(sink)
    rec = kit[0]
    assert rec['surface'] == 'desktop'
    assert rec['command'].startswith('claude://code/new?')
    q = parse_qs(urlparse(rec['command']).query)
    assert q['q'] == ['PROMPT "x"']
    assert q['folder'] == [os.path.realpath(str(proj))]      # real-pathed, spaces intact
    assert not dlog.exists(), dlog.read_text()               # no real driver ran


def test_launch_surface_auto_under_stub_herdr_spawns_herdr(tmp_path, monkeypatch):
    """2b: surface='auto' with a stub-Herdr env (stub hc via SPAWN_HC_BIN + HC_TERMINAL_ID)
    -> one herdr sink line naming the live space."""
    sink = tmp_path / 'sink.jsonl'
    dlog = spawnfence.fence(monkeypatch, tmp_path, sink)
    spawnfence.make_hc(monkeypatch, tmp_path)
    proj = tmp_path / 'p'
    proj.mkdir()
    ok, status = cs.launch('sonnet', 'high', str(proj), 'P', runner=None, env={},
                           surface='auto', **_direct_kw(tmp_path))
    assert ok is True and 'Herdr' in status, status
    kit = spawnfence.kit_lines(sink)
    assert len(kit) == 1 and kit[0]['surface'] == 'herdr', spawnfence.records(sink)
    assert 'herdr.space=spTEST1' in shlex.split(kit[0]['command'])
    assert kit[0]['cwd'] == os.path.realpath(str(proj))
    assert not dlog.exists(), dlog.read_text()


def test_launch_surface_auto_plain_env_spawns_terminal_and_roundtrips(tmp_path, monkeypatch):
    """2b/2g: plain env -> terminal sink line; the AppleScript literal round-trips a cwd with
    spaces + apostrophe and the exact inner argv (prompt appended last by the kit)."""
    sink = tmp_path / 'sink.jsonl'
    dlog = spawnfence.fence(monkeypatch, tmp_path, sink)
    proj = tmp_path / "a 'b' c"
    proj.mkdir()
    ok, status = cs.launch('opus', 'max', str(proj), 'say "hi"', runner=None, env={},
                           surface='auto', **_direct_kw(tmp_path))
    assert ok is True and status == 'Claude session opening in a new Terminal window', status
    kit = spawnfence.kit_lines(sink)
    assert len(kit) == 1 and kit[0]['surface'] == 'terminal', spawnfence.records(sink)
    rec = kit[0]
    assert rec['cwd'] == os.path.realpath(str(proj))
    m = re.search(r'do script "(.*)"', rec['command'], re.DOTALL)
    assert m, rec['command']
    src, out, i = m.group(1), [], 0
    while i < len(src):                       # undo the kit's AppleScript escaping
        if src[i] == '\\' and i + 1 < len(src):
            out.append(src[i + 1])
            i += 2
        else:
            out.append(src[i])
            i += 1
    parts = shlex.split(''.join(out))
    assert parts[:3] == ['cd', os.path.realpath(str(proj)), '&&']
    assert parts[3:] == ['claude', '--model', 'opus', '--effort', 'max', '--', 'say "hi"']
    assert not dlog.exists(), dlog.read_text()


def test_launch_realpaths_a_tmp_cwd_before_handing_it_to_the_opener(tmp_path, monkeypatch):
    """2g: /tmp/x -> /private/tmp/x in OUR --cwd argv (the mutation target) and in the sink."""
    sink = tmp_path / 'sink.jsonl'
    spawnfence.fence(monkeypatch, tmp_path, sink)
    d = '/tmp/ns-k8-cwd'
    os.makedirs(d, exist_ok=True)
    try:
        r = RecRunner()
        cs.launch('opus', 'max', d, 'P', runner=r, env={}, surface='terminal', **_direct_kw(tmp_path))
        argv = r.calls[0][0]
        assert argv[argv.index('--cwd') + 1] == '/private/tmp/ns-k8-cwd', argv
        kit = spawnfence.kit_lines(sink)
        assert len(kit) == 1 and kit[0]['cwd'] == '/private/tmp/ns-k8-cwd', spawnfence.records(sink)
    finally:
        os.rmdir(d)


def test_launch_route_a_stays_first_and_unchanged_with_any_surface(tmp_path):
    """2c: rtc's launch-claude-session (route A) stays first; since the K10 dogfood
    (2026-12-15) it carries a non-auto surface, so the TUI toggle reaches it."""
    env = _rtc_env(tmp_path)
    r = Runner(0, STARTED + 'REPLIED transcript=/t\n')
    got = cs.launch('opus', 'max', '/proj', 'P', runner=r, env=env, home=str(tmp_path),
                    path='', surface='desktop')
    assert got == (True, 'Claude session started and replied')
    (argv, _t), = r.calls
    assert argv == cs.rtc_argv(env['MP_LAUNCH_CLAUDE_SESSION'], 'opus', 'max', '/proj', 'P',
                               surface='desktop')
    assert 'spawn.sh' not in ' '.join(argv) and argv[argv.index('--surface') + 1] == 'desktop'


def test_launch_rejects_an_unknown_surface(tmp_path):
    with pytest.raises(ValueError, match='surface'):
        cs.launch('opus', 'max', '/p', 'P', runner=Runner(), env={}, home=str(tmp_path),
                  path='', surface='bogus')
