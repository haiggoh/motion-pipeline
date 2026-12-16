"""0.12 D1: the graphics step's launch surface is a csl-style CYCLE ROW (`❮ value ❯`):
Left/Right step it, Enter steps forward, a click on a glyph steps that way, and its label names
no keyboard shortcut. Every assertion reads what the user sees — the rendered row, its region,
the computed hover colour — or what the launcher actually receives."""
import asyncio
from typing import ClassVar

import pytest
from projfix import make_project
from rich.cells import cell_len
from tui_probe import fg_is_blue, on_screen

from motion_pipeline import claude_session, free_agents
from motion_pipeline.tui.app import MenuApp
from motion_pipeline.tui.base import SubmenuScreen

AUTO = 'Claude Code (this terminal)'
DESKTOP = 'Claude Desktop'


@pytest.fixture
def no_fa(monkeypatch):
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: None)


async def _open(app, pilot):
    app.push_screen(app.SCREENS['graphics']())   # the registered entry, not a direct class
    await pilot.pause()
    await asyncio.sleep(0.8)
    scr = app.screen
    return scr, scr.query_one('#actions-above-list')


def _row(menu):
    """The row as drawn: its rendered line, whitespace-normalised (the value is centred)."""
    text = ''.join(seg.text for seg in menu.render_line(0))
    return ' '.join(text.split())


def _glyph_col(menu, glyph):
    col = 0
    for seg in menu.render_line(0):
        if glyph in seg.text:
            return col + cell_len(seg.text[:seg.text.index(glyph)])
        col += seg.cell_length
    raise AssertionError(f'{glyph} not drawn in {_row(menu)!r}')


@pytest.mark.asyncio
async def test_cycle_row_reads_value_between_glyphs_and_names_no_key(tmp_path, no_fa):
    app = MenuApp()
    app.project_dir = make_project(tmp_path / 'p')
    async with app.run_test(size=(80, 40)) as pilot:
        scr, menu = await _open(app, pilot)
        assert _row(menu) == f'Opens in ❮ {AUTO} ❯', _row(menu)
        assert 't =' not in _row(menu) and 'switch' not in _row(menu)
        assert on_screen(app, menu), 'cycle row not fully on-screen at 80x40'


@pytest.mark.asyncio
async def test_left_right_step_and_wrap(tmp_path, no_fa):
    app = MenuApp()
    app.project_dir = make_project(tmp_path / 'p')
    async with app.run_test(size=(80, 40)) as pilot:
        scr, menu = await _open(app, pilot)
        menu.focus()
        menu.highlighted = menu.get_option_index('surface')
        await pilot.press('right'); await pilot.pause()
        assert _row(menu) == f'Opens in ❮ {DESKTOP} ❯' and scr._surface == 'desktop'
        await pilot.press('right'); await pilot.pause()       # wraps forward
        assert _row(menu) == f'Opens in ❮ {AUTO} ❯' and scr._surface == 'auto'
        await pilot.press('left'); await pilot.pause()        # wraps backward
        assert _row(menu) == f'Opens in ❮ {DESKTOP} ❯' and scr._surface == 'desktop'
        await pilot.press('enter'); await pilot.pause()       # Enter steps forward
        assert scr._surface == 'auto'
        await pilot.press('t'); await pilot.pause()           # the old shortcut is gone
        assert scr._surface == 'auto'


@pytest.mark.asyncio
async def test_click_on_a_glyph_steps_that_way(tmp_path, no_fa):
    app = MenuApp()
    app.project_dir = make_project(tmp_path / 'p')
    async with app.run_test(size=(80, 40)) as pilot:
        scr, menu = await _open(app, pilot)
        await pilot.click('#actions-above-list', offset=(_glyph_col(menu, '❯'), 0))
        await pilot.pause()
        assert scr._surface == 'desktop', _row(menu)
        await pilot.click('#actions-above-list', offset=(_glyph_col(menu, '❮'), 0))
        await pilot.pause()
        assert scr._surface == 'auto', _row(menu)
        await pilot.click('#actions-above-list', offset=(_glyph_col(menu, '❮'), 0))
        await pilot.pause()                                    # ❮ from the first value wraps
        assert scr._surface == 'desktop', _row(menu)


@pytest.mark.asyncio
async def test_value_is_centred_in_the_widest_cell_odd_pad_in_front(tmp_path, no_fa):
    """csl rule: the value sits centred in a cell as wide as the row's widest value, so the
    glyphs never jump; odd padding goes in front."""
    app = MenuApp()
    app.project_dir = make_project(tmp_path / 'p')
    async with app.run_test(size=(80, 40)) as pilot:
        scr, menu = await _open(app, pilot)
        right_col = _glyph_col(menu, '❯')
        menu.focus()
        menu.highlighted = menu.get_option_index('surface')
        await pilot.press('right'); await pilot.pause()
        pad = cell_len(AUTO) - cell_len(DESKTOP)                 # 13: odd
        want = f'❮ {" " * (pad - pad // 2)}{DESKTOP}{" " * (pad // 2)} ❯'
        assert want in str(menu.get_option('surface').prompt), repr(str(menu.get_option('surface').prompt))
        assert _glyph_col(menu, '❯') == right_col, 'the ❯ glyph moved when the value changed'


class _ThreeWay(SubmenuScreen):
    """A 3-value cycle row: with two values +1 and -1 land on the same value, so only a third
    value makes the step DIRECTION observable."""
    TITLE = 'three-way'
    CYCLE_ROWS: ClassVar[dict] = {'pick': ('Pick', (('a', 'Alpha'), ('b', 'Beta'), ('c', 'Gamma')))}

    def compose_body(self):
        yield from ()

    def on_cycle(self, row_id, value_id):
        self.seen = value_id


@pytest.mark.asyncio
async def test_step_direction_left_right_enter_and_glyphs():
    app = MenuApp()
    async with app.run_test(size=(80, 40)) as pilot:
        scr = _ThreeWay()
        app.push_screen(scr); await pilot.pause()
        menu = scr.query_one('#actions-above-list')
        menu.focus()
        menu.highlighted = menu.get_option_index('pick')
        await pilot.press('left'); await pilot.pause()
        assert scr.seen == 'c', 'Left must step BACK (a -> c)'
        await pilot.press('right'); await pilot.pause()
        assert scr.seen == 'a', 'Right must step forward (c -> a)'
        await pilot.press('enter'); await pilot.pause()
        assert scr.seen == 'b', 'Enter must step forward (a -> b)'
        await pilot.click('#actions-above-list', offset=(_glyph_col(menu, '❮'), 0)); await pilot.pause()
        assert scr.seen == 'a', 'a click on ❮ must step back (b -> a)'
        await pilot.click('#actions-above-list', offset=(_glyph_col(menu, '❯'), 0)); await pilot.pause()
        assert scr.seen == 'b', 'a click on ❯ must step forward (a -> b)'


@pytest.mark.asyncio
async def test_hovered_glyph_is_bright_blue(tmp_path, no_fa):
    app = MenuApp()
    app.project_dir = make_project(tmp_path / 'p')
    async with app.run_test(size=(80, 40)) as pilot:
        scr, menu = await _open(app, pilot)
        col = _glyph_col(menu, '❯')
        await pilot.hover('#actions-above-list', offset=(col, 0))
        await pilot.pause()
        seg = next(s for s in menu.render_line(0) if '❯' in s.text)
        assert fg_is_blue(seg.style), seg.style


@pytest.mark.asyncio
async def test_one_step_reaches_the_launcher_as_desktop(tmp_path, no_fa, monkeypatch):
    """Delivered, not relabelled: the paid launch receives the stepped surface."""
    calls = []
    monkeypatch.setattr(claude_session, 'available', lambda *a, **k: True)
    monkeypatch.setattr(claude_session, 'launch',
                        lambda *a, **k: (calls.append(k), (True, 'opened'))[1])
    app = MenuApp()
    app.project_dir = make_project(tmp_path / 'p')
    async with app.run_test(size=(80, 40)) as pilot:
        scr, menu = await _open(app, pilot)
        menu.focus()
        menu.highlighted = menu.get_option_index('surface')
        await pilot.press('right'); await pilot.pause()
        await pilot.click('#cl-launch')
        for _ in range(40):
            if calls:
                break
            await pilot.pause(0.05)
        assert calls and calls[0].get('surface') == 'desktop', calls
