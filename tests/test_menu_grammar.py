"""0.10.0 Task 1: submenus are unnumbered (no implied mandatory order), disabled rows render
dim, and a row can be hidden until it is needed. Delivered, not declared: prompts are read off
the mounted menus and dimness off the exported SVG screenshot."""
import re

import pytest
from textual.widgets import Input

from motion_pipeline.tui.app import STEPS, MenuApp, MenuScreen
from motion_pipeline.tui.base import ActionMenu

NUMBERED = re.compile(r'^\d+\) ')


def _prompts(menu):
    return [str(menu.get_option_at_index(i).prompt) for i in range(menu.option_count)]


def _ids(menu):
    return [menu.get_option_at_index(i).id for i in range(menu.option_count)]


def _row_fill(svg, label_start):
    """The fill colour of the first SVG text run whose text starts with label_start."""
    want = label_start.replace(' ', '&#160;')
    for m in re.finditer(r'<text class="([^"]+)"[^>]*>([^<]*)</text>', svg):
        if m.group(2).startswith(want):
            cls = m.group(1).split()[-1]
            rule = re.search(r'\.' + re.escape(cls) + r' \{([^}]*)\}', svg)
            return rule.group(1).strip() if rule else ''
    raise AssertionError(f'{label_start!r} not drawn on screen')


@pytest.mark.asyncio
async def test_submenu_rows_unnumbered(tmp_path):
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        for key, _ in STEPS:
            app.push_screen(app.SCREENS[key]()); await pilot.pause()
            prompts = _prompts(app.screen.query_one('#actions', ActionMenu))
            assert not [p for p in prompts if NUMBERED.match(p)], (key, prompts)
            app.pop_screen(); await pilot.pause()


@pytest.mark.asyncio
async def test_main_menu_still_numbered():
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        app.push_screen(MenuScreen()); await pilot.pause()
        prompts = [p for p in _prompts(app.screen.query_one('#actions')) if p.strip()]
        assert prompts[0].startswith('0) ') and prompts[-1] == 'Quit', prompts


@pytest.mark.asyncio
async def test_digit_does_nothing_in_submenu(tmp_path):
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        app.push_screen(app.SCREENS['project']()); await pilot.pause()
        scr = app.screen
        scr.query_one('#dir', Input).value = str(tmp_path / 'p1')
        scr.query_one('#actions').focus(); await pilot.pause()
        await pilot.press('1'); await pilot.pause()
        assert app.screen is scr
        assert not (tmp_path / 'p1').exists()   # 1 used to run "Create new project"


@pytest.mark.asyncio
async def test_disabled_row_renders_dim(tmp_path):
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        app.push_screen(app.SCREENS['colours']()); await pilot.pause()
        menu = app.screen.query_one('#actions', ActionMenu)
        assert menu.get_option('fix').disabled and not menu.get_option('save').disabled
        svg = app.export_screenshot()
        assert _row_fill(svg, 'Fix contrast') != _row_fill(svg, 'Save colours'), \
            'a disabled row is drawn exactly like an enabled one'


@pytest.mark.asyncio
async def test_set_hidden_removes_and_restores_row(tmp_path):
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        app.push_screen(app.SCREENS['colours']()); await pilot.pause()
        menu = app.screen.query_one('#actions', ActionMenu)
        before = _ids(menu)
        menu.set_hidden('fix', True); await pilot.pause()
        assert 'fix' not in _ids(menu)
        assert 'Fix contrast' not in app.export_screenshot().replace('&#160;', ' ')
        menu.set_hidden('fix', False); await pilot.pause()
        assert _ids(menu) == before                  # same place, not appended
        assert menu.get_option('fix').disabled       # its disabled state survived the round trip
