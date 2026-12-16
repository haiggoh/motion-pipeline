"""claude_session.py — start a paid Claude Code session for the "Add motion graphics" step.

Two routes, both an interactive session in a NEW Terminal window (never headless):
  A. run-to-completion's `launch-claude-session`, when installed (soft dependency): it picks the
     credential route itself (`--route auto`), pre-trusts the folder and reports whether the
     session started and replied.
  B. otherwise a command built here: a known wrapper on PATH, else plain `claude`.
Model values are Claude Code's aliases (`opus` / `sonnet`) — always the newest, never an id.
Lookup order for A (portable, no hardcoded checkout or cache version):
  MP_LAUNCH_CLAUDE_SESSION (set-but-invalid -> ValueError) -> highest NUMERIC version under
  ~/.claude/plugins/cache/*/run-to-completion/ -> launch-claude-session on PATH.
"""
import os
import re
import shlex
import shutil
import subprocess
import tempfile

from .free_agents import _version_key
from .util import _CREDENTIAL_VARS, SURFACES, leaked_vars, spawn_argv

MODELS = (('Opus', 'opus'), ('Sonnet', 'sonnet'))
RTC_NAME = 'launch-claude-session'

# company wrappers that start Claude Code with their own credentials
_KNOWN_WRAPPERS = (('joyia', 'agent', 'claude'),)


def _is_exe(p):
    return os.path.isfile(p) and os.access(p, os.X_OK)


def find_rtc_launcher(env=None, home=None, path=None):
    env = os.environ if env is None else env
    home = os.path.expanduser('~') if home is None else home
    path = os.environ.get('PATH', '') if path is None else path
    v = env.get('MP_LAUNCH_CLAUDE_SESSION')
    if v:
        p = os.path.abspath(os.path.expanduser(v))
        if not _is_exe(p):
            raise ValueError(f'MP_LAUNCH_CLAUDE_SESSION={v!r} is not an executable '
                             f'{RTC_NAME}')
        return p
    cache = os.path.join(home, '.claude', 'plugins', 'cache')
    best = None
    if os.path.isdir(cache):
        for market in sorted(os.listdir(cache)):
            d = os.path.join(cache, market, 'run-to-completion')
            if not os.path.isdir(d):
                continue
            for ver in os.listdir(d):
                p = os.path.join(d, ver, 'bin', RTC_NAME)
                if _is_exe(p) and (best is None or _version_key(ver) > _version_key(best[0])):
                    best = (ver, p)
    if best:
        return best[1]
    return shutil.which(RTC_NAME, path=path) if path else None


# The parent-session env a new window must not inherit (markers + credentials) lives in
# util.leaked_vars — shared with free_agents, which cannot import this module (this module
# imports free_agents).


def _shell_has_credentials(env):
    if leaked_vars(env):
        return False
    return any(env.get(v) for v in _CREDENTIAL_VARS) or any(
        k.startswith('CLAUDE_CODE_USE_') and v for k, v in env.items())


def find_direct_command(path=None, env=None):
    """rtc's order without rtc: the shell's own credentials (plain claude) -> a known wrapper
    -> plain claude (its login). The new window's login shell gets the same profile env."""
    path = os.environ.get('PATH', '') if path is None else path
    env = os.environ if env is None else env
    if not path:
        return None
    has_claude = shutil.which('claude', path=path) is not None
    if has_claude and _shell_has_credentials(env):
        return ('claude',)
    for w in _KNOWN_WRAPPERS:
        if shutil.which(w[0], path=path):
            return w
    return ('claude',) if has_claude else None


def available(env=None, home=None, path=None):
    try:
        rtc = find_rtc_launcher(env, home, path)
    except ValueError:
        rtc = None    # invalid override must not kill the screen; launch() still reports it
    return rtc is not None or find_direct_command(path, env) is not None


def rtc_argv(rtc, model, effort, project_dir, prompt, surface='auto'):
    # K10 dogfood 2026-12-15: rtc is route A whenever installed, so the TUI's surface toggle must
    # reach it; 'auto' adds nothing (byte-identical, and safe for an rtc without --surface).
    where = [] if surface == 'auto' else ['--surface', surface]
    return [rtc, '--route', 'auto', *where, '--cwd', project_dir, '--prompt', prompt,
            '--label', 'motion-pipeline graphics', '--', '--model', model, '--effort', effort]


def direct_argv(cmd, model, effort, scrub=()):
    """The argv a new window runs — no cd and no prompt: the vendored spawn kit adds both
    (`cd <realpath> && …`, the prompt as the last positional). A wrapper takes Claude's flags
    after its own `--`; `scrub` vars are dropped first (`env -u`): the window inherits
    Terminal.app's env, leaks included."""
    drop = ['env'] + [x for v in scrub for x in ('-u', v)] if scrub else []
    lead = drop + list(cmd) + (['--'] if tuple(cmd) != ('claude',) else [])
    return lead + ['--model', model, '--effort', effort, '--']


def direct_inner(cmd, model, effort, project_dir, prompt, scrub=()):
    """The shell line a new Terminal window runs (the manual fallback text and its tests)."""
    argv = direct_argv(cmd, model, effort, scrub) + [prompt]
    return f'cd {shlex.quote(project_dir)} && ' + ' '.join(shlex.quote(a) for a in argv)


RTC_TIMEOUT_S = 300      # rtc waits <= 90 s for the start and <= 180 s for the first reply
OSASCRIPT_TIMEOUT_S = 30
SPAWN_TIMEOUT_S = 30     # the kit: pretrust + detect + one open, all local


_TOKENISH = re.compile(r'(sk-|ghp_|gho_|eyJ)[A-Za-z0-9._-]{6,}|[A-Za-z0-9+/_=-]{40,}')


def _mask(line):
    """Token-shaped runs and the known wrappers' names, on a line about to be displayed."""
    out = _TOKENISH.sub('<masked>', line)
    for w in _KNOWN_WRAPPERS:
        out = re.sub(re.escape(w[0]), '<wrapper>', out)
    return out


def window_report(stderr):
    """The kit's EXITED_EARLY report — the only line anywhere that says WHY a window opened
    and then died. `launch-claude-session` already masks every token-shaped string in that
    window tail, so only its two known-prefix lines pass through, and every one is masked HERE
    before display: an arbitrary stderr line is dropped (M3 finding 1: stderr can carry the
    wrapper's name), but a window TAIL line can still name the launch route — `zsh: permission
    denied: /opt/bin/joyia` — or echo a token short enough to slip past the kit's own mask."""
    keep = [ln.strip() for ln in (stderr or '').splitlines()
            if ln.startswith(('EXITED_EARLY', '  | '))]
    if not keep:
        return ''
    # shortcut: the tail is `tail -15`; 7 joined lines read fine in the TUI's status row
    return ' '.join(_mask(x) for x in keep[:7])


def parse_rtc(returncode, stdout, stderr=''):
    """rtc's verdict lines -> (ok, route-neutral status). Its lines carry the route, the lane
    host and session ids, so they are read here and never shown. The one pass-through is
    window_report(): a window that opened and then died, which is otherwise undiagnosable."""
    tokens = {line.split(' ', 1)[0].rstrip(':') for line in (stdout or '').splitlines()}
    if returncode == 0 and 'REPLIED' in tokens:
        return True, 'Claude session started and replied'
    if returncode == 0 and 'STARTED' in tokens:
        return True, 'Claude session started'
    if returncode == 1 and 'NO_REPLY' in tokens:
        return False, 'Claude session started but has not replied yet — check its window'
    if returncode == 1 and 'NOT_STARTED' in tokens:
        return False, window_report(stderr) or \
            'Claude session did not start — check the new Terminal window'
    return False, f'could not open a Claude session (launcher exit {returncode})'


def _run(argv, timeout, env=None):
    return subprocess.run(argv, capture_output=True, text=True, check=False, timeout=timeout,
                          env=env)


def parse_spawn(returncode, stdout):
    """The spawn kit's verdict lines -> (ok, route-neutral status). FELL_BACK lines are the
    kit's announced substitutions (already noticed to the user); only the final line decides.
    Never echoes the command or stderr: either can carry the wrapper's name (M3 finding 1)."""
    lines = [ln for ln in (stdout or '').splitlines() if ln.strip()]
    final = lines[-1] if lines else ''
    if returncode == 0 and final.startswith('SPAWNED '):
        surf = final.split()[1]
        if surf == 'desktop':
            return True, 'Claude Desktop draft opened — send it in the app to start the session'
        if surf == 'herdr':
            return True, 'Claude session opening in a new Herdr tab'
        return True, 'Claude session opening in a new Terminal window'
    if final.startswith('FAILED '):
        return False, f'could not open a Claude session ({final[7:]})'
    return False, f'could not open a Claude session (exit {returncode})'


def launch(model, effort, project_dir, prompt, runner=None, env=None, home=None, path=None,
           surface='auto'):
    """ONE launch attempt -> (ok, status). Route A: rtc's launch-claude-session when installed
    (first and unchanged — it picks its own surface). Route B: the direct command opened
    through the vendored spawn kit on `surface` (auto = the parent's detected surface).
    A failed rtc launch is reported, never retried another way (two windows)."""
    if surface not in SURFACES:
        raise ValueError(f'surface must be one of {SURFACES}, got {surface!r}')
    run = runner or _run
    scrub = leaked_vars(os.environ if env is None else env)
    rtc = find_rtc_launcher(env, home, path)
    if rtc:
        clean = {k: v for k, v in (os.environ if env is None else env).items() if k not in scrub}
        try:
            r = run(rtc_argv(rtc, model, effort, project_dir, prompt, surface), RTC_TIMEOUT_S, env=clean)
        except subprocess.TimeoutExpired:
            return False, 'Claude session launch timed out'
        return parse_rtc(r.returncode, r.stdout, r.stderr)
    cmd = find_direct_command(path, env)
    if cmd is None:
        return False, 'Claude Code is not installed'
    inner = direct_argv(cmd, model, effort, scrub)   # no cd, no prompt: the kit adds both
    fd, prompt_file = tempfile.mkstemp(prefix='mp-spawn-', suffix='.txt')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(prompt)
        argv = spawn_argv(surface, project_dir, 'motion-pipeline graphics', prompt_file,
                          inner, model=model)
        try:
            # final review 2026-12-14: the kit process and its hc/pretrust children must not
            # inherit the parent session's identity/credentials — always pass the scrubbed
            # PROCESS env (the env param steers command discovery, not the child env)
            kit_env = {k: v for k, v in os.environ.items() if k not in leaked_vars(os.environ)}
            r = run(argv, SPAWN_TIMEOUT_S, env=kit_env)
        except subprocess.TimeoutExpired:
            # review 2026-12-14: the kit route opens any surface — "Terminal timed out"
            # was wrong whenever it routed via Herdr/Desktop
            return False, 'could not open a Claude session (launch timed out)'
    finally:
        os.unlink(prompt_file)
    return parse_spawn(r.returncode, r.stdout)
