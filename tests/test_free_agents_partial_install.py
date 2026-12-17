"""User 2026-11-30: motion-pipeline must not crash when free-agents is missing. 'Not installed at
all' was handled (detect() -> None); a PARTIAL install (manifest present, scripts missing) was
detected and crashed on bin/remote-session.sh, and a failing inventory script crashed the
graphics screen while it was being built. RED pre-fix."""
import os

import pytest
from textual.widgets import Static

from motion_pipeline import free_agents
from motion_pipeline.tui.app import MenuApp


def _partial_install(home):
    # a plugin dir with only its manifest — no bin/remote-session.sh, no launcher
    d = os.path.join(home, '.claude', 'plugins', 'cache', 'x', 'free-agents', '0.1.0', '.claude-plugin')
    os.makedirs(d)
    with open(os.path.join(d, 'plugin.json'), 'w') as f:
        f.write('{}')


def test_partial_install_counts_as_not_installed(tmp_path):
    _partial_install(str(tmp_path))
    assert free_agents.detect(env={}, home=str(tmp_path), path='') is None


@pytest.mark.asyncio
async def test_failing_inventory_shows_the_reason_instead_of_crashing(tmp_path, monkeypatch):
    broken = free_agents.FreeAgents(root=str(tmp_path), launcher='/nonexistent',
                                    inventory_cmd=['/bin/sh', '-c', 'echo boom >&2; exit 7'])
    monkeypatch.setattr(free_agents, 'detect', lambda: broken)
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 40)) as pilot:
        app.push_screen(app.SCREENS['graphics']())
        await pilot.pause()
        for _ in range(100):   # 0.8.16: the inventory loads off the UI thread
            if getattr(app.screen, '_fa_loaded', False):
                break
            await pilot.pause(0.05)
        text = ' '.join(str(w.render()) for w in app.screen.query(Static))
        assert 'free-agents is not installed' in text or 'boom' in text, text[-600:]
        assert 'exit 7' in text, text[-600:]   # the reason is shown, not swallowed


@pytest.mark.asyncio
async def test_detected_install_with_failing_inventory_is_not_called_not_installed(
        tmp_path, monkeypatch):
    """0.12.1 (user 2026-12-16): the hint said 'free-agents is not installed — install it…'
    while the install was present and working. load_state() mapped ANY inventory failure onto
    (None, [], error), so a DETECTED install whose LISTING failed read as absent. A failed
    DETECTION is still 'not installed'; a failed listing says so and names the path, and the
    reason survives. RED on the old code (fail first, then fix; obs 0192: the RED must come
    from the assertions below, never an import error)."""
    broken = free_agents.FreeAgents(root=str(tmp_path), launcher='/nonexistent',
                                    inventory_cmd=['/bin/sh', '-c', 'echo boom >&2; exit 7'])
    monkeypatch.setattr(free_agents, 'detect', lambda: broken)
    fa, models, err = free_agents.load_state()
    assert fa is not None and err and not models, (fa, models, err)
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(80, 24)) as pilot:
        app.push_screen(app.SCREENS['graphics']())
        await pilot.pause()
        for _ in range(100):   # 0.8.16: the inventory loads off the UI thread
            if getattr(app.screen, '_fa_loaded', False):
                break
            await pilot.pause(0.05)
        assert app.screen._fa_loaded, 'the failing inventory never settled'
        hint = app.screen.query_one('#fa-install-hint')
        text = str(hint.render())
        assert 'not installed' not in text, text
        assert str(tmp_path) in text, text       # names the found root, never a false absence
        assert '7' in text, text                 # the reason is still shown
        r = hint.region
        assert r.y + r.height <= app.screen.size.height, (r, app.screen.size)   # no clipping at 80x24
