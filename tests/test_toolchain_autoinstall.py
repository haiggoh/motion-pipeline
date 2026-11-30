"""User 2026-11-30: a colleague's first render failed with 'missing hyperframes' — the toolchain
(hyperframes + node + pinned chrome) is not part of the brew install, and the menu only offered
'Install render toolchain' AFTER the failure. Now a render installs it on first use. RED pre-fix."""
import pytest

from motion_pipeline import render_cli


def _fakes(monkeypatch, preflight_results, setup_rc=0):
    calls = {'preflight': 0, 'setup': 0}
    results = list(preflight_results)

    def preflight():
        calls['preflight'] += 1
        r = results.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    def setup(dry_run=False):
        calls['setup'] += 1
        return setup_rc

    monkeypatch.setattr(render_cli, 'preflight', preflight)
    monkeypatch.setattr(render_cli, 'setup', setup)
    return calls


def test_missing_toolchain_is_installed_then_preflight_retried(monkeypatch, capsys):
    ok = ({'PATH': '/x'}, ['hyperframes: /x/hyperframes'])
    calls = _fakes(monkeypatch, [render_cli.Missing('hyperframes — run: …'), ok])
    assert render_cli.preflight_or_setup() == ok
    assert calls == {'preflight': 2, 'setup': 1}
    assert 'installing it now' in capsys.readouterr().out


def test_failed_install_stops_with_missing_naming_the_install(monkeypatch):
    calls = _fakes(monkeypatch, [render_cli.Missing('hyperframes — run: …')], setup_rc=1)
    with pytest.raises(render_cli.Missing, match='install failed'):
        render_cli.preflight_or_setup()
    assert calls == {'preflight': 1, 'setup': 1}   # no retry loop


def test_toolchain_present_installs_nothing(monkeypatch):
    ok = ({'PATH': '/x'}, [])
    calls = _fakes(monkeypatch, [ok])
    assert render_cli.preflight_or_setup() == ok and calls['setup'] == 0


def test_render_goes_through_the_autoinstall(monkeypatch, tmp_path):
    # wiring: render() must call the installer when preflight reports the toolchain missing
    calls = _fakes(monkeypatch, [render_cli.Missing('hf'), render_cli.Missing('still')], setup_rc=0)
    with pytest.raises(render_cli.Missing):
        render_cli.render(str(tmp_path), 'test')
    assert calls['setup'] == 1
