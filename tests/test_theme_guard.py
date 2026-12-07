"""0.9.2 — the theme guard: no screen may show Textual's stock look.

The user's ask (2026-12-07): "a central textual theme definition, so we don't have to switch out
each iteration of the stock design fallbacks individually". The theme lives in
motion_pipeline/tui/theme.py; this test is the barrier that keeps it complete. It mounts every
screen at both supported sizes and fails on:
  (a) a widget painting a background that is neither the terminal's own (ansi_default) nor none;
  (b) a toggle whose button paints a background, or keeps Textual's '▐' / '▌' side bars;
  (c) a RadioButton/Checkbox constructed outside tui/theme.py (screens must use the themed ones).
A planted stock widget must trip (a) — otherwise the walker is blind and every screen 'passes'.
"""
import os
import re

import pytest
from projfix import ROOT, make_project
from textual.screen import Screen
from textual.widgets import TextArea
from textual.widgets._toggle_button import ToggleButton

from motion_pipeline.tui.app import STEPS, MenuApp

SIZES = [(80, 24), (120, 45)]
SCREENS = ['menu'] + [s for s, _label in STEPS]


# Paint that IS the content, each with its reason (never widen without one):
ALLOWED_PAINT = {
    'swatch-': 'colours screen: a swatch shows the CI colour itself',
}


def _painted(color):
    """True when a background is a real paint: not the terminal's own and not transparent."""
    return color is not None and color.ansi != -1 and color.a > 0


def _leaks(screen):
    out = []
    for w in [screen, *screen.query('*')]:
        # hidden widgets too (a loader, the pinned bar, the Something-else field): their styles
        # resolve while hidden, and they paint the moment they show
        if _painted(w.styles.background) and not any((w.id or '').startswith(k) for k in ALLOWED_PAINT):
            out.append(f'{type(w).__name__}#{w.id} paints {w.styles.background}')
        if isinstance(w, ToggleButton):
            if w.BUTTON_LEFT or w.BUTTON_RIGHT:
                out.append(f'{type(w).__name__}#{w.id} keeps stock side bars '
                           f'{w.BUTTON_LEFT!r}{w.BUTTON_RIGHT!r}')
            bg = w.get_visual_style('toggle--button').background
            if bg is not None and _painted(bg):
                out.append(f'{type(w).__name__}#{w.id} toggle button paints {bg}')
    return out


async def _settle(pilot, n=6):
    for _ in range(n):
        await pilot.pause(0.05)


async def _mount(app, pilot, name):
    app.push_screen(app.SCREENS[name]())
    await _settle(pilot)
    return app.screen


def _app(tmp_path):
    app = MenuApp()
    app.project_dir = make_project(str(tmp_path / 'p'))
    return app


@pytest.mark.asyncio
@pytest.mark.parametrize('size', SIZES)
@pytest.mark.parametrize('name', SCREENS)
async def test_no_screen_shows_the_stock_look(tmp_path, name, size):
    app = _app(tmp_path)
    async with app.run_test(size=size) as pilot:
        await _settle(pilot)
        scr = await _mount(app, pilot, name)
        assert _leaks(scr) == [], f'{name} at {size}: stock look left:\n' + '\n'.join(_leaks(scr))


@pytest.mark.asyncio
@pytest.mark.parametrize('size', SIZES)
@pytest.mark.parametrize('page', ['style', 'chapters'])
async def test_design_pages_with_something_else_open(tmp_path, page, size, monkeypatch):
    """The design wizard mounts its widgets per page, and the Something-else TextArea only shows
    once picked — walk those states too, not just the first paint."""
    from motion_pipeline import align
    monkeypatch.setattr(align, 'timing_is_fresh', lambda pd, p=None: True)
    app = _app(tmp_path)
    async with app.run_test(size=size) as pilot:
        await _settle(pilot)
        scr = await _mount(app, pilot, 'design')
        scr.goto_page(page)
        await _settle(pilot, 20)
        await pilot.click('#opt-other' if page == 'style' else '#chk-other')
        await _settle(pilot, 8)
        assert scr.query_one('#other').display
        assert _leaks(scr) == [], f'design/{page} at {size}:\n' + '\n'.join(_leaks(scr))


@pytest.mark.asyncio
async def test_planted_stock_widget_is_caught(tmp_path):
    """Positive control: a stock TextArea on a bare screen MUST be reported by the walker."""
    class Bare(Screen):
        CSS = 'TextArea { background: #303030; }'   # what an unthemed surface looks like

        def compose(self):
            yield TextArea(id='planted')

    app = _app(tmp_path)
    async with app.run_test(size=(80, 24)) as pilot:
        await _settle(pilot)
        app.push_screen(Bare())
        await _settle(pilot)
        assert any('#planted' in leak for leak in _leaks(app.screen)), _leaks(app.screen)


def test_toggles_are_only_built_from_the_theme_module():
    tui = os.path.join(ROOT, 'motion_pipeline', 'tui')
    bad = []
    for f in sorted(os.listdir(tui)):
        if not f.endswith('.py') or f == 'theme.py':
            continue
        for n, line in enumerate(open(os.path.join(tui, f), encoding='utf-8'), 1):
            if line.lstrip().startswith('class '):
                continue
            if re.search(r'(?<![\w.])(RadioButton|Checkbox)\(', line):
                bad.append(f'{f}:{n}: {line.strip()}')
    assert bad == [], 'build toggles from tui/theme.py (RadioChoice/CheckChoice):\n' + '\n'.join(bad)


@pytest.mark.asyncio
@pytest.mark.parametrize('widget', ['DataTable', 'Switch', 'Tree'])  # each paints $surface grey without the theme (mutation-checked)
async def test_a_widget_nobody_styled_still_gets_the_theme(tmp_path, widget):
    """The point of a CENTRAL theme: a stock widget no screen uses yet, and no CSS rule names,
    must still draw on the terminal's own background — through the theme's variables."""
    import textual.widgets as tw

    class Fresh(Screen):
        def compose(self):
            if widget == 'Tree':
                yield tw.Tree('root', id='fresh')
            else:
                yield getattr(tw, widget)(id='fresh')

    app = _app(tmp_path)
    async with app.run_test(size=(80, 24)) as pilot:
        await _settle(pilot)
        assert app.theme == 'motion-pipeline', app.theme
        app.push_screen(Fresh())
        await _settle(pilot)
        assert _leaks(app.screen) == [], '\n'.join(_leaks(app.screen))


@pytest.mark.asyncio
async def test_text_cursors_stay_visible_under_the_theme(tmp_path):
    """0.9.2 review: the theme's ansi_default variables made Textual derive the TextArea cursor as
    ansi_default on ansi_default (no reverse) — an invisible cursor in the Something-else field."""
    from textual.widgets import Input

    class Fields(Screen):
        def compose(self):
            yield Input('abc', id='in')
            yield TextArea('abc', id='ta')

    app = _app(tmp_path)
    async with app.run_test(size=(80, 24)) as pilot:
        await _settle(pilot)
        app.push_screen(Fields())
        await _settle(pilot)
        for wid, comp in (('in', 'input--cursor'), ('ta', 'text-area--cursor')):
            w = app.screen.query_one(f'#{wid}')
            w.focus()
            await _settle(pilot, 3)
            st = w.get_visual_style(comp)
            same = (st.foreground is None or st.background is None or st.foreground == st.background
                    or (st.foreground.ansi == -1 and st.background.ansi == -1))
            assert st.reverse or not same, f'{wid} cursor invisible: fg={st.foreground} bg={st.background}'
