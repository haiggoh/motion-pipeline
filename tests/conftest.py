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
