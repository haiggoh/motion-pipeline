"""0.11.5 (user): the graphics step's surface switch is a REAL ROW — arrow keys + Enter,
clickable, hover-reactive, never dim — sitting at the very top of the body, with the paid
Claude route above the free-agents route. A muted keyboard-only hint line read as inert text
and the desktop option went unnoticed."""
import json
import os

import pytest

from motion_pipeline import free_agents, project
from motion_pipeline.tui.app import MenuApp
from motion_pipeline.tui.graphics_screen import GraphicsScreen


def make_project(d):
    pd = str(d)
    p = project.default_project('demo')
    project.save(pd, p)
    json.dump({'sections': [{'name': 'default', 'char_start': 0}],
               'words': [{'id': 'w0', 'text': 'Eine', 'section': 'default',
                          'emphasized': False, 'line': 1}]},
              open(os.path.join(pd, 'transcript_model.json'), 'w'))
    return pd


@pytest.fixture
def no_fa(monkeypatch):
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: None)   # no free-agents


def _flat(prompt):
    return ' '.join(str(prompt).split())   # 0.12: the value is centred in a fixed cell


async def _settled(app, pilot):
    import asyncio
    await pilot.pause()
    await asyncio.sleep(0.8)
    return app.screen


@pytest.mark.asyncio
@pytest.mark.parametrize('size', [(80, 40), (100, 30)])   # 0.12 D2: the fit gate is 80x40
async def test_surface_row_is_first_and_paid_above_free(tmp_path, size, no_fa):
    pd = make_project(tmp_path / 'p')
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=size) as pilot:
        app.push_screen(GraphicsScreen())
        scr = await _settled(app, pilot)
        row_menu = scr.query_one('#actions-above-list')
        surface = row_menu.get_option('surface')
        assert not surface.disabled, 'the switch must be an enabled row, not a dim hint'
        heads = [w for w in scr.query('.route-head')]
        texts = [str(w.render()) for w in heads]
        paid_i = next(i for i, t in enumerate(texts) if 'Paid Claude session' in t)
        free_i = next(i for i, t in enumerate(texts) if 'Free-Agents' in t)
        assert paid_i < free_i, 'the paid route must come before the free-agents route'
        assert all(row_menu.region.y <= w.region.y for w in heads), \
            'the surface row must sit above the route blocks'
        assert not scr.query('#surface-line'), 'the old dim hint line is gone'
        assert 0 <= row_menu.region.y and row_menu.region.y + row_menu.region.height <= scr.region.height
        assert '❮ Claude Code (this terminal) ❯' in _flat(surface.prompt), str(surface.prompt)


@pytest.mark.asyncio
async def test_surface_row_toggles_on_enter(tmp_path, no_fa):
    """Arrow/Enter path: focus the row, highlight it, Enter switches the surface and the
    row's own label follows (the label IS the state display)."""
    pd = make_project(tmp_path / 'p')
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(GraphicsScreen())
        scr = await _settled(app, pilot)
        menu = scr.query_one('#actions-above-list')
        menu.focus()
        menu.highlighted = menu.get_option_index('surface')
        await pilot.press('enter')
        await pilot.pause()
        assert scr._surface == 'desktop', 'Enter on the row did not switch the surface'
        assert '❮ Claude Desktop ❯' in _flat(menu.get_option('surface').prompt), \
            str(menu.get_option('surface').prompt)
        await pilot.press('enter')      # 0.12: Enter steps forward; the `t` shortcut is gone
        await pilot.pause()
        assert scr._surface == 'auto'


@pytest.mark.asyncio
async def test_surface_row_toggles_on_click(tmp_path, no_fa):
    """Mouse path: a plain click on the row switches it and back."""
    pd = make_project(tmp_path / 'p')
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(GraphicsScreen())
        scr = await _settled(app, pilot)
        menu = scr.query_one('#actions-above-list')
        # click the row's LABEL (the cells that carry the option — same as every action row)
        await pilot.click('#actions-above-list', offset=(8, 0))
        await pilot.pause()
        assert scr._surface == 'desktop', 'clicking the row did not switch the surface'
        assert '❮ Claude Desktop ❯' in _flat(menu.get_option('surface').prompt)
        await pilot.click('#actions-above-list', offset=(8, 0))
        await pilot.pause()
        assert scr._surface == 'auto'
        assert '❮ Claude Code (this terminal) ❯' in _flat(menu.get_option('surface').prompt)
