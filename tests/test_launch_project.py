"""0.5.2 UX (user 2026-11-10 12:44 CET): every setting depends on a saved project, so the
app always LAUNCHES in New / load project (never Home). On that launch screen the trailing
nav row is 'Continue to main menu', not 'Back', because we did not come from Home. Test users
did not see why a greyed-out Continue would not advance (user 2026-11-30), so it is always
enabled: with no project yet its label says what it will do, it creates (or loads) the project
the fields describe, and with nothing to create it explains and focuses Name. Entered from
Home later, the row is 'Back' again and pops."""
import json

from textual.widgets import Input
from tui_probe import choose

from motion_pipeline.tui.app import MenuApp, MenuScreen
from motion_pipeline.tui.project_screen import ProjectScreen


def _nav_row(scr):
    menu = scr.query_one('#actions')
    last = menu.get_option_at_index(menu.option_count - 1)
    if last.id == 'next-step':   # 0.10.0 Task 2: the shortcut row sits below the nav row
        last = menu.get_option_at_index(menu.option_count - 2)
    return menu, last


async def test_launch_lands_on_project_screen_not_home(_isolated_config):
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        assert isinstance(app.screen, ProjectScreen), type(app.screen).__name__
        assert len(app.screen_stack) == 2, len(app.screen_stack)  # nothing sits behind the launch screen (QC 2026-11-10)
        menu, last = _nav_row(app.screen)
        assert last.id == 'home' and str(last.prompt) == 'Continue to main menu (type a project name first)', (
            last.id, last.prompt)
        assert not menu.get_option('home').disabled, 'Continue is never a dead end'
        ids = [menu.get_option_at_index(i).id for i in range(menu.option_count)]
        assert ids == ['create', 'sample', 'load', 'format', 'root', '_navgap0', 'home', 'next-step'], ids  # Task 3 actions + Task 4 nav gap + Task 2 shortcut


async def test_nav_row_enables_after_create_and_home_reaches_menu(_isolated_config):
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = app.screen
        assert isinstance(scr, ProjectScreen)
        scr.query_one('#name', Input).value = 'acme'
        scr.query_one('#aspect').value = '9:16'   # format set in the SAME step as create
        await pilot.pause()
        await choose(pilot, scr, 'create')
        pj = json.loads((_isolated_config / 'acme' / 'project.json').read_text())
        assert pj['aspect'] == '9:16' and pj['resolution'] == [1080, 1920]  # same step, on disk
        menu, last = _nav_row(scr)
        assert str(last.prompt) == 'Continue to main menu', last.prompt  # a project exists: plain label
        await choose(pilot, scr, 'home')
        assert isinstance(app.screen, MenuScreen), type(app.screen).__name__


async def test_nav_row_enables_after_load_too(_isolated_config):
    # QC 2026-11-10: the nav row reflects a project after create AND load — only create was
    # covered. Mutation: updating the label inside the create branch only must turn this RED.
    from motion_pipeline import project as project_mod
    pdir = _isolated_config / 'acme'
    pdir.mkdir()
    project_mod.save(str(pdir), project_mod.default_project('acme'))
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = app.screen
        assert isinstance(scr, ProjectScreen)
        scr.query_one('#name', Input).value = 'acme'
        await pilot.pause()
        await choose(pilot, scr, 'load')
        assert app.project_dir == str(pdir), app.project_dir
        menu, last = _nav_row(scr)
        assert last.id == 'home' and str(last.prompt) == 'Continue to main menu', last.prompt


async def test_continue_with_nothing_to_create_explains_and_focuses_name(_isolated_config):
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = app.screen
        await choose(pilot, scr, 'home')
        assert isinstance(app.screen, ProjectScreen)  # stayed
        assert 'project name' in str(scr.query_one('#error').render())
        assert app.focused is scr.query_one('#name', Input)
        assert not any(_isolated_config.iterdir() if _isolated_config.is_dir() else [])  # nothing written


async def test_continue_creates_the_named_project_then_reaches_menu(_isolated_config):
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = app.screen
        scr.query_one('#name', Input).value = 'demo'
        scr.query_one('#aspect').value = '1:1'
        await pilot.pause()
        menu, last = _nav_row(scr)
        assert str(last.prompt) == "Continue to main menu (creates 'demo' first)", last.prompt
        await choose(pilot, scr, 'home')
        assert isinstance(app.screen, MenuScreen), type(app.screen).__name__
    pj = json.loads((_isolated_config / 'demo' / 'project.json').read_text())
    assert pj['aspect'] == '1:1' and pj['resolution'] == [1080, 1080]


async def test_continue_on_an_existing_project_loads_it_instead_of_failing(_isolated_config):
    from motion_pipeline import project as project_mod
    pdir = _isolated_config / 'acme'
    pdir.mkdir()
    project_mod.save(str(pdir), project_mod.default_project('acme', aspect='4:5'))
    before = (pdir / 'project.json').read_bytes()
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = app.screen
        scr.query_one('#name', Input).value = 'acme'
        await pilot.pause()
        await choose(pilot, scr, 'home')
        assert isinstance(app.screen, MenuScreen), type(app.screen).__name__
        assert app.project_dir == str(pdir)
    assert (pdir / 'project.json').read_bytes() == before  # loaded, never overwritten


async def test_from_home_trailing_row_is_back_and_pops(_isolated_config, tmp_path):
    app = MenuApp()
    app.project_dir = str(tmp_path)  # a saved project already exists
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        assert isinstance(app.screen, ProjectScreen)  # launched into step 0
        # QC 2026-11-10: reach Home via the launch screen's own 'Home' row, then re-enter step 0
        # through the HOME MENU's wiring (choose 'project') — not push_screen directly.
        # Mutation: the menu wiring setting root_entry=True on the pushed screen -> RED here.
        await choose(pilot, app.screen, 'home')
        await pilot.pause()
        assert isinstance(app.screen, MenuScreen), type(app.screen).__name__
        await choose(pilot, app.screen, 'project')
        await pilot.pause()
        scr = app.screen
        assert isinstance(scr, ProjectScreen)
        menu, last = _nav_row(scr)
        assert last.id == 'back' and str(last.prompt) == 'Back to main menu', (last.id, last.prompt)
        assert not menu.get_option('back').disabled  # came from home: Back works
        await choose(pilot, scr, 'back')
        assert isinstance(app.screen, MenuScreen), type(app.screen).__name__


async def test_back_key_does_not_pop_the_launch_screen(_isolated_config):
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        assert isinstance(app.screen, ProjectScreen)
        await pilot.press('b')   # nothing behind the launch screen
        await pilot.pause()
        assert isinstance(app.screen, ProjectScreen), type(app.screen).__name__
        # QC 2026-11-10: esc routes through SubmenuScreen.action_back (base.py) — a SEPARATE
        # root_entry guard from the 'b' priority binding. Mutation: dropping that guard in
        # SubmenuScreen.action_back only -> esc pops here, RED.
        await pilot.press('escape')
        await pilot.pause()
        assert isinstance(app.screen, ProjectScreen), type(app.screen).__name__
        assert len(app.screen_stack) == 2, len(app.screen_stack)
