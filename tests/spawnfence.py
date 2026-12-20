"""spawnfence.py — K8 test fence for the vendored spawn kit: every opener test runs the REAL
lib/spawn/spawn.sh under SPAWN_SINK with every GUI driver (osascript/open/hc/launchctl) stubbed
first on PATH, so no test ever opens a window, tab or claude:// draft. The caller's own surface
(HC_TERMINAL_ID, CLAUDE_CODE_ENTRYPOINT) is an input of every auto path, so it is scrubbed.
Pretrust runs against a tmp CLAUDE_CONFIG_DIR/HOME — never the real ~/.claude.json."""
import json
import os
import shutil
import subprocess

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPAWN_SH = os.path.join(REPO, 'lib', 'spawn', 'spawn.sh')
LABELS = os.path.join(REPO, 'lib', 'spawn', 'labels.json')
TLS_TRUST = os.path.join(REPO, 'lib', 'tls', 'tls_trust.py')

HC_LIVE_STUB = ('#!/bin/sh\nif [ "$1" = "get" ]; then\n'
                '  printf \'%s\\n\' \'{"state":"live","labels":{"herdr.space":"spTEST1"}}\'\n'
                '  exit 0\nfi\nexit 0\n')


def scrub_surface_env(monkeypatch):
    for k in ('CLAUDE_CODE_ENTRYPOINT', 'HC_TERMINAL_ID', 'SPAWN_HC_BIN', 'TERM_PROGRAM',
              'MP_LAUNCH_CLAUDE_SESSION', 'MP_FREE_AGENTS'):
        monkeypatch.delenv(k, raising=False)


def driver_stubs(tmp_path, monkeypatch):
    """Fake every driver spawn.sh can reach, first on PATH; any REAL call lands in the log."""
    d = tmp_path / 'drivers'
    d.mkdir(exist_ok=True)
    log = tmp_path / 'driver-calls.log'
    # no hc: since spawn kit 1.19.0 an installed, answering hc means "open a Herdr tab", so the
    # default fence is "Herdr not installed" (Herdr cases pass make_hc's SPAWN_HC_BIN stub), and
    # every PATH dir holding a REAL hc is dropped (fence() also moves HOME, the kit's last lookup)
    for name in ('osascript', 'open'):
        p = d / name
        p.write_text(f'#!/bin/sh\necho "{name} $*" >> "{log}"\nexit 0\n')
        p.chmod(0o755)
    lc = d / 'launchctl'
    lc.write_text('#!/bin/sh\necho Aqua\n')     # GUI session present, deterministically
    lc.chmod(0o755)
    keep = [p for p in os.environ.get('PATH', '').split(os.pathsep)
            if p and not os.access(os.path.join(p, 'hc'), os.X_OK)]
    path = os.pathsep.join([str(d)] + keep)
    assert shutil.which('hc', path=path) is None, 'a real hc is reachable from the spawn fence'
    monkeypatch.setenv('PATH', path)
    return log


def fence(monkeypatch, tmp_path, sink):
    """Full hermetic spawn env; returns the driver-call log path (must stay empty)."""
    scrub_surface_env(monkeypatch)
    log = driver_stubs(tmp_path, monkeypatch)
    monkeypatch.setenv('SPAWN_SINK', str(sink))
    monkeypatch.setenv('SPAWN_NOTIFY', '0')
    home = tmp_path / 'home'
    home.mkdir(exist_ok=True)
    monkeypatch.setenv('HOME', str(home))
    cfg = tmp_path / 'claude-cfg'
    cfg.mkdir(exist_ok=True)
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(cfg))
    return log


def make_hc(monkeypatch, tmp_path, body=HC_LIVE_STUB):
    stub = tmp_path / 'hc-stub'
    stub.write_text(body)
    stub.chmod(0o755)
    monkeypatch.setenv('SPAWN_HC_BIN', str(stub))
    monkeypatch.setenv('HC_TERMINAL_ID', 't1')
    return str(stub)


def records(sink):
    if not os.path.exists(str(sink)):
        return []
    with open(sink, encoding='utf-8') as f:
        return [json.loads(ln) for ln in f if ln.strip()]


def kit_lines(sink):
    """The kit's SPAWN_SINK records — exactly the lines carrying a "surface" field."""
    return [r for r in records(sink) if 'surface' in r]


def rtc_root():
    """The run-to-completion checkout next to this repo's canonical checkout (worktree-safe)."""
    common = subprocess.run(['git', 'rev-parse', '--path-format=absolute', '--git-common-dir'],
                            cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()
    common = os.path.abspath(common)
    if os.path.basename(common) == '.git':
        return os.path.join(os.path.dirname(os.path.dirname(common)), 'run-to-completion')
    return os.path.join(os.path.dirname(REPO), 'run-to-completion')
