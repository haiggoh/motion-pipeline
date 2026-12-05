"""free_agents.py — detect, query and launch free-agents (plan Task 23 / M5).

Portability rule (Playbook-portable-repos): never a hardcoded checkout path. Resolution order:
  1. MP_FREE_AGENTS env (must contain .claude-plugin/plugin.json + bin/launch-remote-window.sh;
     set-but-invalid -> ValueError naming it)
  2. highest NUMERIC version dir under ~/.claude/plugins/cache/*/free-agents/ that carries
     .claude-plugin/plugin.json (version-tuple sort: 0.59.3 > 0.6.0 — never lexical; cache
     dirs without plugin.json are stale/corrupt and skipped)
  3. free-agents-resolve.sh on PATH
Model lists are resolved LIVE through a preference ladder (never a hardcoded model id):
  (1) session order when the plugin config exposes one (FA_SESSION_ORDER env,
      config/session-preferences.json "order", or dispatch-preferences.json "session_order"),
  (2) dispatch-preferences order (FA_DISPATCH_PREFS / dispatch-preferences.local.json override),
  (3) raw --inventory order.
"""
import concurrent.futures
import contextlib
import os
import shlex
import subprocess
import threading

from .util import load_json

# The inventory runs inside GraphicsScreen.compose(), i.e. ON the TUI event loop: a stuck install
# froze the menu with no bound (0.8.15 ship gate, 2 h 52 min). Measured healthy run: ~9 s.
INVENTORY_TIMEOUT_S = 30


class InventoryTimeout(RuntimeError):
    """A stuck install: the screen shows it like any RuntimeError, but models() must not retry the
    full roster on it (that would block a second INVENTORY_TIMEOUT_S)."""


class FreeAgents:
    def __init__(self, root, launcher, inventory_cmd):
        self.root = root
        self.launcher = launcher
        self.inventory_cmd = list(inventory_cmd)


def _version_key(name):
    return tuple((0, int(p)) if p.isdigit() else (1, p) for p in name.split('.'))


def _mk(root):
    return FreeAgents(root=root,
                      launcher=os.path.join(root, 'bin', 'launch-remote-window.sh'),
                      inventory_cmd=[os.path.join(root, 'bin', 'remote-session.sh'), '--inventory'])


def _complete(root):
    """A usable install has the manifest AND the scripts we run — a partial one (manifest only)
    counts as not installed instead of crashing later (user 2026-11-30)."""
    return all(os.path.isfile(os.path.join(root, *p)) for p in (
        ('.claude-plugin', 'plugin.json'), ('bin', 'launch-remote-window.sh'),
        ('bin', 'remote-session.sh')))


def detect(env=None, home=None, path=None):
    env = os.environ if env is None else env
    home = os.path.expanduser('~') if home is None else home
    path = os.environ.get('PATH') if path is None else path
    v = env.get('MP_FREE_AGENTS')
    if v:
        root = os.path.abspath(os.path.expanduser(v))
        if not (os.path.isfile(os.path.join(root, '.claude-plugin', 'plugin.json'))
                and os.path.isfile(os.path.join(root, 'bin', 'launch-remote-window.sh'))):
            raise ValueError(f'MP_FREE_AGENTS={v!r} is not a free-agents checkout: needs '
                             f'.claude-plugin/plugin.json and bin/launch-remote-window.sh')
        return _mk(root)
    cache = os.path.join(home, '.claude', 'plugins', 'cache')
    best = None
    if os.path.isdir(cache):
        for market in sorted(os.listdir(cache)):
            fad = os.path.join(cache, market, 'free-agents')
            if not os.path.isdir(fad):
                continue
            for ver in os.listdir(fad):
                root = os.path.join(fad, ver)
                if _complete(root) and (best is None or _version_key(ver) > _version_key(best[0])):
                    best = (ver, root)
    if best:
        return _mk(best[1])
    for d in (path or '').split(os.pathsep):
        if not d:
            continue
        cand = os.path.join(d, 'free-agents-resolve.sh')
        if os.path.isfile(cand):
            try:
                r = subprocess.run(['bash', cand], capture_output=True, text=True, check=False,
                                   timeout=INVENTORY_TIMEOUT_S)
            except subprocess.TimeoutExpired:
                raise RuntimeError(f'{cand} timed out after {INVENTORY_TIMEOUT_S}s') from None
            if r.returncode == 0 and r.stdout.strip() and _complete(r.stdout.strip().splitlines()[0]):
                return _mk(r.stdout.strip().splitlines()[0])
            break
    return None


def _inventory(fa, aliases=()):
    """remote-session.sh --inventory [ALIAS ...] TSV, 8 fields (pinned live 2026-11-16/18, U7):
    alias, provider, display, tier, local-capable-hidden, key_ok, broken, catalog model id.
    With aliases a current free-agents returns only those rows (and key-checks only their
    providers); an older one ignores them and returns every row — callers filter either way."""
    try:
        r = subprocess.run(list(fa.inventory_cmd) + list(aliases), capture_output=True, text=True,
                           check=False, timeout=INVENTORY_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise InventoryTimeout(f'{os.path.basename(fa.inventory_cmd[0])} --inventory timed out '
                               f'after {INVENTORY_TIMEOUT_S}s') from None
    if r.returncode != 0:
        raise RuntimeError(f'{os.path.basename(fa.inventory_cmd[0])} --inventory failed '
                           f'(exit {r.returncode}): {r.stderr.strip()[:300]}')
    rows = []
    for line in r.stdout.splitlines():
        f = line.split('\t')
        if len(f) < 8:
            continue
        alias, prov, disp, tier, _lc, key, br, model = f[:8]
        rows.append({'alias': alias, 'provider': prov, 'display': disp, 'tier': tier,
                     'key_ok': key == '1', 'free': tier not in ('trial', 'paid_only'),
                     'broken': br == '1', 'model': model})
    return rows


def _dispatch_prefs_path(fa, env):
    v = env.get('FA_DISPATCH_PREFS')
    if v:
        if not os.path.isfile(v):
            raise ValueError(f'FA_DISPATCH_PREFS={v!r} does not exist')
        return v
    local = os.path.join(fa.root, 'config', 'dispatch-preferences.local.json')
    if os.path.isfile(local):
        return local
    p = os.path.join(fa.root, 'config', 'dispatch-preferences.json')
    return p if os.path.isfile(p) else None


def _ladder(fa, env):
    """Preference ladder resolved live; [] when no layer exposes an order."""
    v = env.get('FA_SESSION_ORDER')
    if v:
        return [x for x in v.replace(',', ' ').split() if x]
    sp = os.path.join(fa.root, 'config', 'session-preferences.json')
    if os.path.isfile(sp):
        try:
            order = load_json(sp).get('order')
            if isinstance(order, list) and order:
                return [str(x) for x in order]
        except (ValueError, OSError):
            pass
    dp = _dispatch_prefs_path(fa, env)
    if dp:
        try:
            d = load_json(dp)
            so = d.get('session_order')
            if isinstance(so, list) and so:
                return [str(x) for x in so]
            order = d.get('order')
            if isinstance(order, list):
                return [str(e.get('id', e)) if isinstance(e, dict) else str(e) for e in order]
        except (ValueError, OSError):
            pass
    return []


def models(fa, env=None):
    """Session-launch candidates: key_ok AND free-tier AND not broken/retired. 0.8.16 (user: "we
    only show a small model selection"): when a ladder exists (session order -> dispatch prefs)
    ONLY its models, in ladder order, and free-agents is asked only about them; no ladder = the
    whole inventory in its own order."""
    env = os.environ if env is None else env
    ladder = _ladder(fa, env)
    try:
        inv = _inventory(fa, ladder)
    except InventoryTimeout:
        raise
    except RuntimeError:
        if not ladder:
            raise
        inv = _inventory(fa)   # a ladder entry free-agents rejects (model id, retired alias): full roster
    rows = [r for r in inv if r['key_ok'] and r['free'] and not r['broken']]
    if ladder:
        rows = [r for r in rows if r['alias'] in ladder or r['model'] in ladder]

    def sort_key(item):
        idx, r = item
        for i, lid in enumerate(ladder):
            if lid == r['alias'] or lid == r['model']:
                return (0, i, idx)
        return (1, 0, idx)

    return [r for _, r in sorted(enumerate(rows), key=sort_key)]


def load_state():
    """(fa, models, error) for the graphics screen. A detected install whose inventory fails
    falls back to 'not installed' WITH the reason (user 2026-11-30) — never a crash."""
    try:
        fa = detect()
        return fa, (models(fa) if fa is not None else []), ''
    except (ValueError, RuntimeError, OSError) as e:
        return None, [], str(e)


_pending = None   # Future of the latest load_state(): the startup prefetch and a visit share one run


def load_async(refresh=False):
    """load_state() on a daemon thread — the inventory script takes 3-8 s (measured 2026-12-02),
    so it never runs on the UI thread. Reuses the last run; refresh=True starts a new one once
    that run has finished (a visit refreshes for the NEXT visit, e.g. after a new API key)."""
    global _pending
    # 0.8.19: a cancelled run is never handed out again — the next visit starts a fresh one
    if _pending is None or _pending.cancelled() or (refresh and _pending.done()):
        fut = concurrent.futures.Future()

        def run():
            try:
                res, exc = load_state(), None
            except Exception as e:   # anything else: the screen shows it instead of spinning forever
                res, exc = None, e
            # a cancelled future cannot be settled; that must not crash this thread (0.8.19)
            with contextlib.suppress(concurrent.futures.InvalidStateError):
                if exc is not None:
                    fut.set_exception(exc)
                else:
                    fut.set_result(res)
        threading.Thread(target=run, name='free-agents-inventory', daemon=True).start()
        _pending = fut
    return _pending


def prefetch():
    """Warm the inventory in the background (the app calls this once its first screen is drawn)."""
    load_async()


FIRST_PROMPT = ('Read {playbook} first and follow it exactly. Begin with section 0: ask me '
                'your design questions with AskUserQuestion before you create or change any file.')


def _applescript_string(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


def build_launch(fa, alias, effort, project_dir, playbook):
    """The exact inner shell command, the osascript argv and the first prompt (separated so
    tests can round-trip the quoting)."""
    prompt = FIRST_PROMPT.format(playbook=playbook)
    inner = f'cd {shlex.quote(project_dir)} && {shlex.quote(fa.launcher)} {shlex.quote(alias)} --effort {shlex.quote(effort)} --prompt {shlex.quote(prompt)}'
    script = 'tell application "Terminal" to do script ' + _applescript_string(inner)
    return inner, ['osascript', '-e', script], prompt


def launch(fa, alias, effort, project_dir, playbook, runner=None):
    """Open a NEW Terminal.app window running the launcher (always interactive, never headless).
    The first prompt is always passed in LINK form (--prompt with the playbook path inside the
    text — never --prompt-file) and --effort is always explicit. FA_PRE_TRUST=1 pre-trusts the
    project folder. osascript failure -> RuntimeError quoting stderr + the manual fallback."""
    inner, argv, _prompt = build_launch(fa, alias, effort, project_dir, playbook)
    env = dict(os.environ, FA_PRE_TRUST='1')
    run = runner or (lambda a, e: subprocess.run(a, capture_output=True, text=True, env=e, check=False))
    r = run(argv, env)
    if r.returncode != 0:
        raise RuntimeError(f'osascript failed (exit {r.returncode}): '
                           f'{(getattr(r, "stderr", "") or "").strip()} — manual fallback: {inner}')
    return r
