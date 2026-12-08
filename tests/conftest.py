"""Session tripwire: tests must never write into the repo's own projects/ folder (2026-11-10:
a menu test created projects/1/ via a cwd-relative default). Fails the session if the set of
files under projects/ changed. Each xdist worker checks its own session."""
import json
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECTS = os.path.join(ROOT, 'projects')


def _snapshot():
    out = set()
    for d, _, files in os.walk(PROJECTS):
        out.update(os.path.relpath(os.path.join(d, f), ROOT) for f in files)
    if os.path.isdir(PROJECTS):
        out.add('projects/')
    return out


@pytest.fixture(autouse=True, scope='session')
def _projects_tripwire():
    before = _snapshot()
    yield
    after = _snapshot()
    assert after == before, f'tests wrote into the repo projects/ folder: {sorted(after ^ before)}'


@pytest.fixture(autouse=True)
def _isolated_config(tmp_path_factory, monkeypatch):
    """Every test gets its own config dir with a projects root already chosen (so the
    first-run screen does not appear) — never the user's real ~/.config/motion-pipeline.
    Tests of the first-run flow clear it with `fresh_config`."""
    cfg = tmp_path_factory.mktemp('mpcfg')
    root = tmp_path_factory.mktemp('mproot')
    monkeypatch.setenv('MP_CONFIG_DIR', str(cfg))
    (cfg / 'config.json').write_text(json.dumps({'projects_root': str(root)}) + '\n')
    return root


@pytest.fixture(autouse=True)
def _no_host_free_agents(tmp_path_factory, monkeypatch):
    """A default free_agents.detect() never finds the HOST's install (0.8.15: every Graphics-
    screen test ran the real `remote-session.sh --inventory` — ~9 s on the event loop, and hung
    the ship gate for 2 h 52 min while free-agents was busy). Explicit env/home/path args and a
    test's own monkeypatch of detect still win."""
    from motion_pipeline import free_agents
    real, empty = free_agents.detect, str(tmp_path_factory.mktemp('nofa'))

    def detect(env=None, home=None, path=None):
        return real(env={} if env is None else env, home=empty if home is None else home,
                    path='' if path is None else path)
    monkeypatch.setattr(free_agents, 'detect', detect)


@pytest.fixture(autouse=True)
def _no_host_claude_launchers(tmp_path_factory, monkeypatch):
    """Default claude_session lookups never find the HOST's rtc launcher, wrapper or claude (a
    test would open a real Terminal window and spend real budget). Explicit args still win."""
    from motion_pipeline import claude_session as cs
    rtc, direct, empty = cs.find_rtc_launcher, cs.find_direct_command, str(tmp_path_factory.mktemp('nocl'))

    def find_rtc_launcher(env=None, home=None, path=None):
        return rtc(env={} if env is None else env, home=empty if home is None else home,
                   path='' if path is None else path)

    def find_direct_command(path=None, env=None):
        return direct(path='' if path is None else path, env={} if env is None else env)
    monkeypatch.setattr(cs, 'find_rtc_launcher', find_rtc_launcher)
    monkeypatch.setattr(cs, 'find_direct_command', find_direct_command)


@pytest.fixture
def fresh_config(_isolated_config, monkeypatch, tmp_path):
    d = tmp_path / 'freshcfg'
    d.mkdir()
    monkeypatch.setenv('MP_CONFIG_DIR', str(d))
    return d


@pytest.fixture(autouse=True)
def _no_free_agents_prefetch(monkeypatch):
    """0.8.16: the app prefetches the free-agents inventory at start — a real 3-8 s subprocess
    against THIS machine's install. Off for every test, and the shared result is reset so one
    test's fake never leaks into the next; prefetch tests switch it back on themselves."""
    from motion_pipeline import free_agents
    monkeypatch.setattr(free_agents, '_pending', None)
    monkeypatch.setattr(free_agents, 'prefetch', lambda: None)


# ---- 0.8.18: a real-render test must never skip again while the toolchain is present ----
# Ten real-render tests skipped on every gate since <= 0.8.6 (they looked for hyperframes on
# PATH) and read green. Each now carries @pytest.mark.real_render; a skipped one fails the WHOLE
# session when render_cli.preflight() finds the toolchain. Reports reach the xdist controller.
_REAL_RENDER_SKIPS = []


def pytest_runtest_logreport(report):
    if report.skipped and 'real_render' in report.keywords:
        # no exemptions, not even the low-disk skip: a gate that ran zero real renders is not
        # green (0.9.6). The reason is kept so the failure says what to fix (e.g. free disk).
        lr = report.longrepr
        _REAL_RENDER_SKIPS.append((report.nodeid, lr[2] if isinstance(lr, tuple) else str(lr)))


def pytest_sessionfinish(session, exitstatus):
    if not _REAL_RENDER_SKIPS or hasattr(session.config, 'workerinput'):
        return                      # workers report; the controller (or a plain run) decides
    from render_env import toolchain_present
    if toolchain_present():
        print(f'\nreal_render guard: {len(_REAL_RENDER_SKIPS)} real-render test(s) SKIPPED although '
              'render_cli.preflight() finds the toolchain — a skip must not hide them:')
        for n, why in _REAL_RENDER_SKIPS:
            print(f'  {n} — {why}')
        session.exitstatus = 1


# ---- Finder fence (0.9.3) -------------------------------------------------------------------
# A test reaching the app's "reveal in Finder" (tui/app.py _reveal_in_finder and the open-output /
# XML actions, graphics_screen.py 'reveal') opened a REAL Finder window on its pytest temp folder
# on every full run (found 2026-12-07: test_bgtest_preview_shows_the_last_frame_not_frame_0, since
# the 0.9.1 reveal). The app calls `open` by name, so a fake `open` first on PATH is the one choke
# point for all of them, in this process and in child processes. It only logs; a test that reaches
# it without consuming the call through the `open_calls` fixture fails.
_OPEN_DIR = None


def _open_log():
    return os.path.join(_OPEN_DIR, 'calls.log')


@pytest.fixture(autouse=True, scope='session')
def _finder_fence(tmp_path_factory):
    global _OPEN_DIR
    _OPEN_DIR = str(tmp_path_factory.mktemp('openfence'))
    shim = os.path.join(_OPEN_DIR, 'open')
    with open(shim, 'w') as f:
        f.write('#!/bin/sh\nprintf \'%s\\t%s\\n\' "$PYTEST_CURRENT_TEST" "$*" >> '
                f'"{_open_log()}"\nexit 0\n')
    os.chmod(shim, 0o755)
    old = os.environ.get('PATH', '')
    os.environ['PATH'] = _OPEN_DIR + os.pathsep + old
    yield
    os.environ['PATH'] = old


def _read_open_log():
    try:
        with open(_open_log()) as f:
            return f.read().splitlines()
    except FileNotFoundError:
        return []


@pytest.fixture(autouse=True)
def _no_real_finder(_finder_fence):
    before = len(_read_open_log())
    _no_real_finder.consumed = before
    yield
    new = _read_open_log()[_no_real_finder.consumed:]
    if new:
        pytest.fail('test reached the app\'s `open` (a real Finder window outside pytest) — stub '
                    'the reveal or take the call with the open_calls fixture:\n' + '\n'.join(new))


@pytest.fixture
def open_calls():
    """For a test that MEANS to reach `open`: call it to get (and consume) the argv strings logged
    since the test started or since the last call."""
    def take():
        lines = _read_open_log()
        got = [ln.split('\t', 1)[1] for ln in lines[_no_real_finder.consumed:]]
        _no_real_finder.consumed = len(lines)
        return got
    return take
