"""The 0.8.18 real_render guard (tests/conftest.py): a skipped real-render test fails the whole
session while the toolchain is present. Ten real-render tests had skipped on every gate since
<= 0.8.6 and read green; 0.9.6 found a 'GB free' exemption that reopened that hole on low disk."""
from types import SimpleNamespace

import conftest
import render_env


def _skip_report(reason):
    return SimpleNamespace(skipped=True, keywords={'real_render': 1}, nodeid='tests/t.py::test_x',
                           longrepr=('tests/t.py', 1, f'Skipped: {reason}'))


def _finish(monkeypatch, toolchain, reason):
    monkeypatch.setattr(conftest, '_REAL_RENDER_SKIPS', [])    # never touch this session's list
    monkeypatch.setattr(render_env, 'toolchain_present', lambda: toolchain)
    conftest.pytest_runtest_logreport(_skip_report(reason))
    session = SimpleNamespace(config=SimpleNamespace(), exitstatus=0)   # no workerinput: controller
    conftest.pytest_sessionfinish(session, 0)
    return session.exitstatus


def test_a_low_disk_real_render_skip_still_fails_the_gate(monkeypatch, capsys):
    """0.9.6: on a low-disk machine the real renders skip with a readable reason, but the gate
    must still fail: a release gate that ran zero real renders is not green."""
    assert _finish(monkeypatch, True, 'needs 15 GB free, have 1.0') == 1
    assert 'needs 15 GB free' in capsys.readouterr().out, 'the failure must say why it skipped'


def test_without_the_toolchain_a_real_render_skip_is_allowed(monkeypatch):
    """Control: no toolchain means nothing could render, so the skip is honest (0.8.18 contract)."""
    assert _finish(monkeypatch, False, 'needs 15 GB free, have 1.0') == 0
