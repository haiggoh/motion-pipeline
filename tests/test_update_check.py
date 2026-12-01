"""0.8.11: in-app update notice — GitHub's latest release checked at most once a day
(cached in the config dir), silent when offline, shown on the menu when newer than the
running version. The exact notice text is the one the user approved 2026-11-30."""
import json
import os
import time

import pytest

from motion_pipeline import update_check


def test_parse_version_and_is_newer():
    assert update_check.parse_version('v0.8.11') == (0, 8, 11)
    assert update_check.parse_version('0.8.10') == (0, 8, 10)
    assert update_check.parse_version('junk') is None
    assert update_check.is_newer('v0.8.11', '0.8.10') is True
    assert update_check.is_newer('v0.8.10', '0.8.10') is False
    assert update_check.is_newer('v0.8.9', '0.8.10') is False
    assert update_check.is_newer('junk', '0.8.10') is False


def test_fresh_cache_is_used_without_any_network_call(tmp_path, monkeypatch):
    monkeypatch.setenv('MP_CONFIG_DIR', str(tmp_path))
    p = os.path.join(str(tmp_path), 'update-check.json')
    with open(p, 'w', encoding='utf-8') as f:
        json.dump({'ts': time.time(), 'tag': 'v9.9.9'}, f)

    def boom():
        raise AssertionError('network called despite a fresh cache')

    assert update_check.latest_release(fetch=boom) == 'v9.9.9'


def test_ttl_defaults_to_one_hour_and_env_overrides(monkeypatch):
    """0.8.12: default TTL is 1 h; MP_UPDATE_CHECK_TTL (seconds) overrides it."""
    monkeypatch.delenv('MP_UPDATE_CHECK_TTL', raising=False)
    assert update_check.ttl_seconds() == 3600
    monkeypatch.setenv('MP_UPDATE_CHECK_TTL', '60')
    assert update_check.ttl_seconds() == 60


def test_invalid_ttl_env_fails_loudly(monkeypatch):
    """An env override that is SET but invalid must raise naming the var — never a silent default."""
    for bad in ('abc', '0', '-5', '1.5'):
        monkeypatch.setenv('MP_UPDATE_CHECK_TTL', bad)
        with pytest.raises(ValueError, match='MP_UPDATE_CHECK_TTL'):
            update_check.ttl_seconds()
        with pytest.raises(ValueError, match='MP_UPDATE_CHECK_TTL'):
            update_check.latest_release(fetch=lambda: 'v1.0.0')


def test_cache_ttl_boundary(tmp_path, monkeypatch):
    """Inside the TTL -> cached, no fetch; one second past it -> fetch."""
    monkeypatch.setenv('MP_CONFIG_DIR', str(tmp_path))
    monkeypatch.setenv('MP_UPDATE_CHECK_TTL', '60')
    p = os.path.join(str(tmp_path), 'update-check.json')
    now = 1_800_000_000.0
    with open(p, 'w', encoding='utf-8') as f:
        json.dump({'ts': now - 60 + 1, 'tag': 'v1.0.0'}, f)

    def boom():
        raise AssertionError('fetched although inside the TTL')

    assert update_check.latest_release(now=now, fetch=boom) == 'v1.0.0'
    with open(p, 'w', encoding='utf-8') as f:
        json.dump({'ts': now - 60 - 1, 'tag': 'v1.0.0'}, f)
    assert update_check.latest_release(now=now, fetch=lambda: 'v2.0.0') == 'v2.0.0'


def test_stale_cache_triggers_fetch_and_rewrites_cache_atomically(tmp_path, monkeypatch):
    monkeypatch.setenv('MP_CONFIG_DIR', str(tmp_path))
    p = os.path.join(str(tmp_path), 'update-check.json')
    with open(p, 'w', encoding='utf-8') as f:
        json.dump({'ts': time.time() - 25 * 3600, 'tag': 'v0.0.1'}, f)
    now = 1_800_000_000.0
    assert update_check.latest_release(now=now, fetch=lambda: 'v0.8.11') == 'v0.8.11'
    with open(p, encoding='utf-8') as f:
        assert json.load(f) == {'ts': now, 'tag': 'v0.8.11'}
    assert not os.path.exists(p + '.tmp')


def test_offline_is_silent_and_caches_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv('MP_CONFIG_DIR', str(tmp_path))

    def boom():
        raise OSError('offline')

    assert update_check.latest_release(fetch=boom) is None
    assert not os.path.exists(os.path.join(str(tmp_path), 'update-check.json'))


def test_garbage_cache_is_ignored(tmp_path, monkeypatch):
    monkeypatch.setenv('MP_CONFIG_DIR', str(tmp_path))
    with open(os.path.join(str(tmp_path), 'update-check.json'), 'w', encoding='utf-8') as f:
        f.write('{not json')
    assert update_check.latest_release(fetch=lambda: 'v1.2.3') == 'v1.2.3'


async def test_menu_shows_the_notice_when_a_newer_release_exists(tmp_path, monkeypatch):
    from test_tui_colours import text_of

    from motion_pipeline import update_check as uc
    from motion_pipeline.tui.app import MenuApp
    cfg = tmp_path / 'cfg'
    cfg.mkdir()
    monkeypatch.setenv('MP_CONFIG_DIR', str(cfg))
    monkeypatch.setattr(uc, 'latest_release', lambda **kw: 'v99.0.0')
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['menu']())
        await pilot.pause()
        for _ in range(60):
            await pilot.pause(0.05)
            if app.screen.query('#update-note') and app.screen.query_one('#update-note').display:
                break
        note = app.screen.query_one('#update-note')
        assert note.display, 'update note never appeared for a newer release'
        text = text_of(note)
        assert 'motion-pipeline 99.0.0 is available' in text, text
        assert 'brew update && brew upgrade motion-pipeline' in text, text


async def test_menu_rechecks_on_resume_so_overnight_releases_are_seen(tmp_path, monkeypatch):
    """0.8.12: returning to the menu re-runs the check (cache may have gone stale while the
    app was open), so a release published overnight is noticed without an app restart."""
    from motion_pipeline import __version__
    from motion_pipeline import scheme as scheme_mod
    from motion_pipeline import update_check as uc
    from motion_pipeline.tui.app import MenuApp
    cfg = tmp_path / 'cfg'
    cfg.mkdir()
    monkeypatch.setenv('MP_CONFIG_DIR', str(cfg))
    scheme_mod.save_scheme(str(tmp_path / 'scheme.json'),
                           {'name': 't', 'background_dark': '#0b1a4c', 'background_light': '#1251a6',
                            'accent': '#ffb400', 'text': '#f5f7ff'})
    calls = []

    def fake(**kw):
        calls.append(1)
        return 'v' + __version__   # current version -> notice stays hidden

    monkeypatch.setattr(uc, 'latest_release', fake)
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['menu']())
        await pilot.pause()
        for _ in range(40):
            await pilot.pause(0.05)
            if calls:
                break
        assert calls, 'no check on mount'
        app.push_screen(app.SCREENS['colours']())   # leave the menu
        await pilot.pause()
        app.pop_screen()                            # resume the menu
        for _ in range(40):
            await pilot.pause(0.05)
            if len(calls) >= 2:
                break
        assert len(calls) >= 2, 'no re-check when the menu is resumed'
        assert not app.screen.query_one('#update-note').display


async def test_update_check_never_stacks_workers(tmp_path, monkeypatch):
    """Review finding 2026-12-01: Mount+Resume both fire on first show and every resume
    spawns a worker — one fetch in flight at a time, no pileup."""
    import threading

    from motion_pipeline import __version__
    from motion_pipeline import scheme as scheme_mod
    from motion_pipeline import update_check as uc
    from motion_pipeline.tui.app import MenuApp
    cfg = tmp_path / 'cfg'
    cfg.mkdir()
    monkeypatch.setenv('MP_CONFIG_DIR', str(cfg))
    scheme_mod.save_scheme(str(tmp_path / 'scheme.json'),
                           {'name': 't', 'background_dark': '#0b1a4c', 'background_light': '#1251a6',
                            'accent': '#ffb400', 'text': '#f5f7ff'})
    calls = []
    release = threading.Event()

    def fake(**kw):
        calls.append(1)
        release.wait(10)   # stay in flight while we toggle screens
        return 'v' + __version__

    monkeypatch.setattr(uc, 'latest_release', fake)
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['menu']())
        await pilot.pause()
        app.push_screen(app.SCREENS['colours']())
        await pilot.pause()
        app.pop_screen()   # resume -> would spawn a second worker without the guard
        await pilot.pause()
        app.push_screen(app.SCREENS['colours']())
        await pilot.pause()
        app.pop_screen()
        await pilot.pause()
        assert len(calls) == 1, f'stacked workers: {len(calls)} fetches in flight'
        release.set()


async def test_menu_hides_the_notice_when_not_newer(tmp_path, monkeypatch):
    from motion_pipeline import __version__
    from motion_pipeline import update_check as uc
    from motion_pipeline.tui.app import MenuApp
    cfg = tmp_path / 'cfg'
    cfg.mkdir()
    monkeypatch.setenv('MP_CONFIG_DIR', str(cfg))
    monkeypatch.setattr(uc, 'latest_release', lambda **kw: 'v' + __version__)  # same version
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['menu']())
        await pilot.pause()
        for _ in range(40):
            await pilot.pause(0.05)
        assert not app.screen.query_one('#update-note').display, 'notice shown for the current version'
