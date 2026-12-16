"""UX requests 2026-11-09: csl-style terminal-native theme + back-without-saving on every submenu."""
import os

import pytest
from textual.widgets import Input
from tui_probe import bg_is_default, choose, on_screen, reachable

from motion_pipeline.tui.app import STEPS, MenuApp, MenuScreen
from motion_pipeline.tui.base import SubmenuScreen


async def test_csl_style_no_painted_background_and_round_text_fields(tmp_path):
    """Delivered, not declared: the live screen and an Input compute to the terminal's own
    background, and text fields carry ONE round frame (dropdowns: test_select_rounded.py)."""
    app = MenuApp()
    assert app.ansi_color is True
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        assert bg_is_default(app.screen.rich_style)
        app.push_screen(app.SCREENS['project']()); await pilot.pause()
        inp = app.screen.query_one('#name', Input)
        assert inp.styles.border_top[0] == 'round' and bg_is_default(inp.rich_style)
        panel = app.screen.query_one('.panel')
        assert panel.styles.border_top[0] in ('', 'none')  # the window itself is not framed


@pytest.mark.asyncio
async def test_every_submenu_back_is_last_row_and_pops_without_saving(tmp_path, monkeypatch):
    app = MenuApp()
    app.project_dir = str(tmp_path / 'proj')
    async with app.run_test(size=(80, 40)) as pilot:
        await pilot.pause()
        for key, _ in STEPS:
            app.push_screen(app.SCREENS[key]())
            await pilot.pause()
            scr = app.screen
            assert isinstance(scr, SubmenuScreen), key
            menu = scr.query_one('#actions')
            last = menu.get_option_at_index(menu.option_count - 1)
            if last.id == 'next-step':   # 0.10.0 Task 2: a shortcut row may sit below Back
                last = menu.get_option_at_index(menu.option_count - 2)
            assert last.id == 'back' and str(last.prompt) == 'Back to main menu', (key, last.prompt)
            assert on_screen(app, menu), f'{key}: action rows not fully on-screen at 80x40'
            assert menu.max_scroll_y == 0, f'{key}: action rows scroll, Back hidden'
            assert on_screen(app, scr.query_one('.hint')), f'{key}: key hint pushed off-screen at 80x40'
            if key == 'colours':
                scr.query_one('#accent', Input).value = '#123456'   # typed, not saved
            await choose(pilot, scr, 'back')
            assert app.screen is not scr, key  # Back popped the submenu (the launch screen may itself be a SubmenuScreen)
        assert not (tmp_path / 'proj').exists()  # Back wrote nothing


@pytest.mark.asyncio
@pytest.mark.parametrize('with_project', [False, True])
async def test_every_submenu_action_reachable_at_80x24(tmp_path, with_project, monkeypatch):
    """0.12 D2: Terminal.app's factory 80x24 window may scroll a screen, but every action row,
    Back included, must be reachable — scrolled into view and painted there, all rows shown.
    With an open project the graphics step is 35 rows tall: 0.11.x clipped its Back row."""
    from projfix import make_project

    from motion_pipeline import free_agents
    monkeypatch.setattr(free_agents, 'detect', lambda *a, **k: None)   # hermetic (M1 S7)
    app = MenuApp()
    app.project_dir = make_project(tmp_path / 'proj') if with_project else str(tmp_path / 'proj')
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        for key, _ in STEPS:
            app.push_screen(app.SCREENS[key]())
            await pilot.pause()
            scr = app.screen
            menu = scr.query_one('#actions')
            assert await reachable(app, pilot, menu), f'{key}: action rows unreachable at 80x24'
            assert menu.max_scroll_y == 0, f'{key}: action list clips its own rows at 80x24'
            assert 'back' in [menu.get_option_at_index(i).id for i in range(menu.option_count)], key
            await choose(pilot, scr, 'back')
            assert app.screen is not scr, f'{key}: Back did not pop at 80x24'


@pytest.mark.asyncio
async def test_main_menu_is_csl_style_quit_last_no_back():
    app = MenuApp()
    async with app.run_test(size=(80, 40)) as pilot:
        await pilot.pause()
        app.push_screen(MenuScreen())  # the app launches in step 0 now; Home is reached from there
        await pilot.pause()
        scr = app.screen
        assert isinstance(scr, MenuScreen) and not isinstance(scr, SubmenuScreen)
        menu = scr.query_one('#actions')
        ids = [menu.get_option_at_index(i).id for i in range(menu.option_count)]
        assert 'back' not in ids
        last = menu.get_option_at_index(menu.option_count - 1)
        assert last.id == 'quit' and str(last.prompt) == 'Quit'
        prompts = [str(menu.get_option_at_index(i).prompt) for i in range(menu.option_count)]
        assert prompts[0] == '0) New / load project' and '6) Render' in prompts  # 0.10.0 Task 3: 0-6
        # Task 5: while disabled (no fresh timings) the label carries the reason — match the prefix
        assert any(p.startswith('5) Add motion graphics') for p in prompts)  # graphics step after design
        # a blank row between EVERY pair of real rows
        for i in range(1, menu.option_count, 2):
            assert prompts[i].strip() == '' and menu.get_option_at_index(i).disabled, prompts
        assert on_screen(app, menu)
        assert menu.max_scroll_y == 0, 'main menu scrolls: the last rows (Quit) are hidden'
        # `b` on the main menu must not pop it (v0.4.x left an empty screen)
        await pilot.press('b'); await pilot.pause()
        assert isinstance(app.screen, MenuScreen)
        # digit selects a step; Back returns
        await pilot.press('2'); await pilot.pause(0.3)
        assert type(app.screen).__name__ == 'FontsScreen'
        await pilot.press('escape'); await pilot.pause()
        assert isinstance(app.screen, MenuScreen)


@pytest.mark.asyncio
async def test_digit_types_into_a_focused_field_and_is_not_an_action_key_in_submenus(tmp_path):
    """0.10.0: submenu rows are unnumbered, so a digit never runs an action there — Enter/click does."""
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        app.push_screen(app.SCREENS['project']()); await pilot.pause()
        scr = app.screen
        name = scr.query_one('#name', Input)
        scr.query_one('#dir', Input).value = str(tmp_path / 'p1')  # never the cwd
        name.focus(); await pilot.press('1'); await pilot.pause()
        assert name.value == '1' and isinstance(app.screen, type(scr))   # typed, not an action
        scr.query_one('#actions').focus(); await pilot.pause()
        await pilot.press('1'); await pilot.pause()
        assert app.screen is scr and not (tmp_path / 'p1').exists()      # digit did nothing (0.10.0)
        await pilot.press('enter'); await pilot.pause()                   # Enter runs the highlighted row
        assert 'created' in str(scr.query_one('#status').render())
        assert (tmp_path / 'p1' / 'project.json').is_file()


@pytest.mark.asyncio
async def test_colours_swatches_and_hsl_fields_are_on_screen(tmp_path):
    """Visual regression guard: at a normal terminal size (100x30) every swatch, hex and
    H/S/L field must be inside the visible region — the v0.4.0 bug had them at x>100."""
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['colours']())
        await pilot.pause()
        scr = app.screen
        from motion_pipeline import scheme as scheme_mod
        for key in scheme_mod.INPUT_KEYS[1:]:
            for wid in (f'#swatch-{key}', f'#{key}', f'#h-{key}', f'#s-{key}', f'#l-{key}'):
                w = scr.query_one(wid)
                r = w.region
                assert r.x + r.width <= scr.size.width and r.x >= 0, \
                    f'{wid} off-screen: region={r} screen={scr.size}'
        # and the swatch actually gets the colour on typing
        from textual.widgets import Input, Static
        scr.query_one('#background_dark', Input).value = '#ff0000'
        await pilot.pause()
        assert '255, 0, 0' in str(scr.query_one('#swatch-background_dark', Static).styles.background)


@pytest.mark.slow
@pytest.mark.flaky  # hangs under gate load (font scan + venv) — run in the flaky shard
@pytest.mark.asyncio
async def test_brew_launcher_runs_menu_and_fonts_without_crash(tmp_path):
    """Simulate the Homebrew launcher: PYTHONPATH=libexec + a venv holding ONLY the
    pyproject deps (the v0.4.0 font-menu crash was PIL missing from that venv)."""
    import subprocess
    import sys
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    venv = tmp_path / 'venv'
    # --system-site-packages: the venv sees the suite's installed deps, so the pip call
    # below is an instant no-op — no network, no 300s timeout flake under gate load
    # (2026-11-21: three ship gates died on this download). The REAL regression guard is
    # the static pyproject-deps check below, which needs no venv at all.
    subprocess.run([sys.executable, '-m', 'venv', '--system-site-packages', str(venv)], check=True)
    # Pin to the versions THIS suite runs against (importlib.metadata of the current
    # interpreter): an unpinned venv installs whatever textual is latest the day the gate
    # runs, and a newer major silently empties the fonts list (2026-11-19: FONTS_OK False
    # with a fresh textual on the SAME machine where the dev venv lists 626 families).
    from importlib.metadata import version as _pkg_version

    # No network in tests (user rule 2026-11-21): fake the pip shim like
    # test_brew_launcher.py does — the venv exists for the launcher's dep-stamp logic,
    # not for downloading (pip timed out under gate load 3x). The menu run below gets
    # the suite venv's site-packages via PYTHONPATH, so imports resolve offline.
    fake_pip = venv / 'bin' / 'pip'
    fake_pip.write_text('#!/bin/bash\necho "pip $*" >> "$FAKE_PIP_LOG"\n')
    fake_pip.chmod(0o755)
    pip_log = tmp_path / 'pip.log'
    import sysconfig as _sc
    env = dict(os.environ, PYTHONPATH=root + os.pathsep + _sc.get_path('purelib'),
               FAKE_PIP_LOG=str(pip_log))
    subprocess.run([str(fake_pip), 'install', '--quiet',
                    *[f'{m}=={_pkg_version(m)}' for m in ('textual', 'numpy', 'pillow')]],
                   check=True, timeout=30, env=env)
    assert pip_log.read_text().startswith('pip install')
    # the v0.4.0 bug was pyproject listing pillow but the launcher installing a subset —
    # guard it statically: every package the menu imports must be in pyproject dependencies
    import tomllib
    from importlib.metadata import packages_distributions

    deps = tomllib.load(open(os.path.join(root, 'pyproject.toml'), 'rb'))['project']['dependencies']
    dists = {d.split('=')[0].split('>')[0].split('<')[0].strip().lower() for d in deps}
    imported = {'textual', 'numpy', 'PIL'}
    imported_dists = {(packages_distributions().get(m) or [m.lower()])[0] for m in imported}
    assert imported_dists <= dists, f'menu imports {imported_dists - dists} not in pyproject dependencies {sorted(dists)}'
    code = (
        "import asyncio, os\n"
        "import motion_pipeline.font_index as fi\n"
        "fi.default_dirs = lambda: [os.environ['MP_FONT_DIRS']]  # hermetic: ONLY the fixture fonts\n"
        "from motion_pipeline.tui.app import MenuApp\n"
        "async def go():\n"
        "    app = MenuApp()\n"
        "    async with app.run_test() as pilot:\n"
        "        await pilot.pause()\n"
        "        app.push_screen(app.SCREENS['fonts']())\n"
        "        await pilot.pause()\n"
        "        lv = app.screen.query_one('#fonts')\n"
        "        for _ in range(150):\n"  # scan is a background worker — poll the condition
        "            if len(lv.children) > 0:\n"   # (one bare pause() measures mid-scan)
        "                break\n"
        "            await pilot.pause(0.1)\n"
        "        print('FONTS_OK', len(lv.children) > 0)  # pinned mini cache: list populated = pass; the >20 count was machine-dependent\n"
        "asyncio.run(go())\n"
    )
    # Hardened fixture (0.8.2): the old tracked mini cache pointed at fake /Library/Fonts
    # paths that never validate, so the "pinned" cache always missed and the live scan ran
    # anyway. Build the cache at runtime from REAL bundled font files in a tmp dir, so the
    # entries validate (path+mtime+size hit) — and nothing under tests/fixtures is written
    # (the B3 regression is guarded at the source by test_font_cache.py).
    import json as _json
    import shutil

    from motion_pipeline import font_index as _fi
    fdir = tmp_path / 'fonts'
    fdir.mkdir()
    src_dir = os.path.join(os.path.dirname(_fi.__file__), 'fonts')
    mont = os.path.join(src_dir, 'Montserrat')
    bundled = [os.path.join(mont, n) for n in sorted(os.listdir(mont)) if n.endswith('.ttf')][:2]
    cache = {}
    for src in bundled:
        dst = fdir / os.path.basename(src)
        shutil.copy(src, dst)
        st = os.stat(dst)
        cache[str(dst)] = {'mtime_ns': st.st_mtime_ns, 'size': st.st_size,
                           'faces': [dict(f) for f in _fi._scan_file(str(dst), True)]}
    cache_copy = tmp_path / 'font-index.json'
    cache_copy.write_text(_json.dumps(cache))
    env = dict(env, MP_FONT_CACHE=str(cache_copy), MP_FONT_DIRS=str(fdir))
    r = subprocess.run([str(venv / 'bin' / 'python'), '-c', code],
                       capture_output=True, text=True, timeout=120, env=env)
    assert r.returncode == 0, r.stderr[-800:]  # the hard guard: menu runs without crash
    # 2026-12-02: this used to SKIP every run — MP_FONT_DIRS ADDS to the system dirs, so the
    # child scanned ~1500 real fonts and the list was still empty at the poll limit. The child
    # now scans ONLY the fixture dir (above), so an empty list is a real failure, never a skip.
    assert 'FONTS_OK True' in r.stdout, r.stdout[-800:] + r.stderr[-800:]


@pytest.mark.asyncio
async def test_step_zero_is_project_create_or_load():
    app = MenuApp()
    async with app.run_test() as pilot:
        assert STEPS[0][0] == 'project', STEPS[0]
        app.push_screen(app.SCREENS['project']())
        await pilot.pause()
        scr = app.screen
        assert scr.query_one('#name', Input) and scr.query_one('#dir', Input)
        menu = scr.query_one('#actions')
        assert [menu.get_option_at_index(i).id for i in range(menu.option_count)] == ['create', 'sample', 'load', 'format', 'root', '_navgap0', 'back', 'next-step']  # Task 3 actions + Task 4 nav gap + Task 2 shortcut
