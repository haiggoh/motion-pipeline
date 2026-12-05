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
import shlex
import shutil

from .free_agents import _version_key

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


def find_direct_command(path=None):
    path = os.environ.get('PATH', '') if path is None else path
    if not path:
        return None
    for w in _KNOWN_WRAPPERS:
        if shutil.which(w[0], path=path):
            return w
    return ('claude',) if shutil.which('claude', path=path) else None


def available(env=None, home=None, path=None):
    return (find_rtc_launcher(env, home, path) is not None
            or find_direct_command(path) is not None)


def rtc_argv(rtc, model, effort, project_dir, prompt):
    return [rtc, '--route', 'auto', '--cwd', project_dir, '--prompt', prompt,
            '--label', 'motion-pipeline graphics', '--', '--model', model, '--effort', effort]


def direct_inner(cmd, model, effort, project_dir, prompt):
    """The shell line a new Terminal window runs. A wrapper takes Claude's flags after its own
    `--`; the prompt is always a positional after `--` (interactive, never -p)."""
    lead = list(cmd) + (['--'] if tuple(cmd) != ('claude',) else [])
    argv = lead + ['--model', model, '--effort', effort, '--', prompt]
    return f'cd {shlex.quote(project_dir)} && ' + ' '.join(shlex.quote(a) for a in argv)
