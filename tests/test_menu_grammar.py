"""0.10.0 Task 1: submenus are unnumbered (no implied mandatory order), disabled rows render
dim, and a row can be hidden until it is needed. Delivered, not declared: prompts are read off
the mounted menus and dimness off the exported SVG screenshot."""
import os
import re

import pytest
from projfix import make_project
from ttc_fixture import BOLD, REGULAR, build_ttc
from textual.widgets import Input, ListView

from motion_pipeline import font_index
from motion_pipeline.tui.app import STEPS, MenuApp, MenuScreen
from motion_pipeline.tui.base import ActionMenu
from motion_pipeline.tui.fonts_screen import FontsScreen
from motion_pipeline.tui.graphics_screen import GraphicsScreen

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
            assert prompts, f'{key}: menu rendered zero rows — the unnumbered check would be vacuous'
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
    async with app.run_test(size=(100, 40)) as pilot:   # 0.12 D2: fit gate height 40 (the colours screen grew)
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


@pytest.fixture
def ttc_fonts(tmp_path, monkeypatch):
    """Tiny font dir (same pattern as test_weight_persistence) so the fonts screen scan is fast."""
    d = tmp_path / 'fontdir'
    build_ttc(str(d / 'Duo.ttc'), [REGULAR, BOLD], weights=[400, 700], styles=['Regular', 'Bold'])
    monkeypatch.setattr(font_index, 'default_dirs', lambda: [str(d)])
    monkeypatch.setenv('MP_FONT_CACHE', str(tmp_path / 'font-index.json'))
    return d


@pytest.mark.asyncio
async def test_sharp_row_gated_until_a_family_is_picked(tmp_path, ttc_fonts):
    """0.10.0 Task 1.3: 'Sharp preview' errors without a picked family -> the row starts dim."""
    pd = make_project(tmp_path / 'p')
    app = MenuApp()
    app.project_dir = str(pd)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        scr = FontsScreen()
        app.push_screen(scr)
        for _ in range(100):
            await pilot.pause(0.05)
            if scr._all:
                break
        assert scr._all, 'font scan never finished'
        await pilot.pause(0.3)
        menu = scr.query_one('#actions', ActionMenu)
        assert menu.get_option('sharp').disabled            # condition unmet -> disabled
        scr.query_one('#fonts', ListView).focus()
        await pilot.press('down')                           # the streamed list starts unhighlighted
        await pilot.press('enter')                          # pick the highlighted family
        await pilot.pause(0.3)
        assert scr._selected, 'Enter on the font list picked nothing'
        assert not menu.get_option('sharp').disabled        # condition met -> enabled


@pytest.mark.asyncio
async def test_check_row_gated_until_ai_graphics_exists(tmp_path):
    """0.10.0 Task 1.3: 'Check AI graphics' without ai_graphics/ only reports nothing -> dim."""
    pd = make_project(tmp_path / 'p')
    app = MenuApp()
    app.project_dir = str(pd)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        app.push_screen(GraphicsScreen()); await pilot.pause()
        menu = app.screen.query_one('#actions', ActionMenu)
        assert menu.get_option('check').disabled            # no ai_graphics/ yet
        os.mkdir(os.path.join(pd, 'ai_graphics'))           # make_project returns a str path
        app.pop_screen(); await pilot.pause()
        app.push_screen(GraphicsScreen()); await pilot.pause()   # re-mount re-evaluates
        menu = app.screen.query_one('#actions', ActionMenu)
        assert not menu.get_option('check').disabled


@pytest.mark.asyncio
async def test_remux_row_gated_until_masters_exist(tmp_path):
    """0.10.0 Task 1.3: 'Re-mux audio' without masters would fail -> dim until scene masters exist
    WHERE REMUX READS THEM: render_cli --mode remux gets no --out, so it reads the latest default
    export (renders/default), never the output-directory field."""
    pd = make_project(tmp_path / 'p')
    out = tmp_path / 'p' / 'renders' / 'default'
    field = tmp_path / 'elsewhere'
    app = MenuApp()
    app.project_dir = str(pd)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        app.push_screen(app.SCREENS['render']()); await pilot.pause()
        scr = app.screen
        menu = scr.query_one('#actions', ActionMenu)
        assert menu.get_option('remux').disabled            # no masters yet
        field.mkdir()
        (field / 'scene_1.mov').write_bytes(b'')           # masters in the FIELD's dir don't count
        scr.query_one('#outdir', Input).value = str(field)
        app.push_screen(MenuScreen()); await pilot.pause()
        app.pop_screen(); await pilot.pause()
        assert menu.get_option('remux').disabled
        out.mkdir(parents=True)
        (out / 'scene_1.mov').write_bytes(b'')
        app.push_screen(MenuScreen()); await pilot.pause()
        app.pop_screen(); await pilot.pause()               # resume re-checks the output dir
        assert not menu.get_option('remux').disabled
