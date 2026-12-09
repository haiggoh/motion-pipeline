"""0.10.0 Task 2: a 'Continue to …' row sits directly below Back on the project, colours and
font screens; it opens the next step, and Back from the target returns to the main menu."""
import pytest
from projfix import make_project
from tui_probe import choose

from motion_pipeline.tui.app import MenuApp, MenuScreen

EXPECTED = {'project': ('colours', 'Continue to CI colours'),
            'colours': ('fonts', 'Continue to Font'),
            'fonts': ('inputs', 'Continue to Transcript + voiceover')}
TARGET = {'colours': 'ColoursScreen', 'fonts': 'FontsScreen', 'inputs': 'InputsScreen'}


def _ids(menu):
    return [menu.get_option_at_index(i).id for i in range(menu.option_count)]


@pytest.mark.asyncio
async def test_shortcut_row_sits_right_below_back(tmp_path):
    pd = make_project(tmp_path / 'p')
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        app.push_screen(MenuScreen()); await pilot.pause()
        for key, (_step, label) in EXPECTED.items():
            app.push_screen(app.SCREENS[key]()); await pilot.pause()
            menu = app.screen.query_one('#actions')
            ids = _ids(menu)
            assert ids[-2:] == ['back', 'next-step'], (key, ids)
            assert str(menu.get_option('next-step').prompt) == label, (key, str(menu.get_option('next-step').prompt))
            app.pop_screen(); await pilot.pause()


@pytest.mark.asyncio
async def test_shortcut_row_below_continue_on_the_launch_screen():
    """Root-entry project screen at launch: the trailing row is 'Continue to main menu', and
    the shortcut sits directly below it."""
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        menu = app.screen.query_one('#actions')
        ids = _ids(menu)
        assert ids[-2:] == ['home', 'next-step'], ids
        assert str(menu.get_option('next-step').prompt) == 'Continue to CI colours'


@pytest.mark.asyncio
async def test_shortcut_opens_next_and_back_returns_to_menu(tmp_path):
    pd = make_project(tmp_path / 'p')
    app = MenuApp()
    app.project_dir = pd
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        app.push_screen(MenuScreen()); await pilot.pause()
        for key, (step_id, _label) in EXPECTED.items():
            app.push_screen(app.SCREENS[key]()); await pilot.pause()
            await choose(pilot, app.screen, 'next-step')
            assert type(app.screen).__name__ == TARGET[step_id], (key, type(app.screen).__name__)
            assert isinstance(app.screen_stack[-2], MenuScreen), key
            await choose(pilot, app.screen, 'back')
            assert isinstance(app.screen, MenuScreen), key  # Back from the target lands on the main menu


@pytest.mark.asyncio
async def test_shortcut_on_launch_screen_pushes_menu_then_next(tmp_path):
    """Root-entry launch screen: no MenuScreen on the stack yet, so the shortcut pushes one
    before the target — Back from the target still returns to the main menu."""
    from motion_pipeline.tui.activation import activate_project
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = app.screen
        activate_project(app, make_project(tmp_path / 'p'))
        await pilot.pause()
        await choose(pilot, scr, 'next-step')
        assert type(app.screen).__name__ == 'ColoursScreen', type(app.screen).__name__
        assert isinstance(app.screen_stack[-2], MenuScreen)
        await choose(pilot, app.screen, 'back')
        assert isinstance(app.screen, MenuScreen)


@pytest.mark.asyncio
async def test_shortcut_dim_without_project(tmp_path):
    """No project open: the row is dim and Enter on it does nothing; activating a project
    (the one activation point) un-dims it, also on a screen pushed afterwards."""
    from motion_pipeline.tui.activation import activate_project
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = app.screen
        menu = scr.query_one('#actions')
        assert menu.get_option('next-step').disabled
        await choose(pilot, scr, 'next-step')   # a disabled row is not selectable
        assert app.screen is scr
        activate_project(app, make_project(tmp_path / 'p'))
        await pilot.pause()
        assert not menu.get_option('next-step').disabled
        app.push_screen(app.SCREENS['colours']()); await pilot.pause()
        assert not app.screen.query_one('#actions').get_option('next-step').disabled


@pytest.mark.asyncio
async def test_shortcut_dim_on_colours_and_fonts_without_project():
    """QC M1 row D: the next-step row is dim on EVERY screen that declares one when no
    project is open — not only the launch screen (colours and fonts covered here)."""
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        app.push_screen(MenuScreen()); await pilot.pause()
        for key in ('colours', 'fonts'):
            app.push_screen(app.SCREENS[key]()); await pilot.pause()
            menu = app.screen.query_one('#actions')
            assert menu.get_option('next-step').disabled, key
            app.pop_screen(); await pilot.pause()
