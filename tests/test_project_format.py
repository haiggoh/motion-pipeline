"""0.5.0 Task 4e: the project screen sets the video format — aspect, fps, resolution — for NEW
projects (step 0 create) and for the CURRENT project (Save format), fills the fields on
load, offers only the sizes of the chosen aspect, warns about pixel-coordinate keep-out zones, and Back
writes nothing. Asserts what lands ON DISK and what the user SEES, never source text."""
import json

from textual.widgets import Input, Select
from tui_probe import choose, on_screen

from motion_pipeline import project as project_mod
from motion_pipeline.tui.app import MenuApp


async def _open_project_screen(pilot, app):
    app.push_screen(app.SCREENS['project']())
    await pilot.pause()
    return app.screen


async def test_create_uses_aspect_fps_and_resolution_fields(_isolated_config):
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = await _open_project_screen(pilot, app)
        # defaults, per the README's format list
        assert scr.query_one('#aspect', Select).value == '16:9'
        assert scr.query_one('#fps', Select).value == 60
        assert scr.query_one('#resolution', Select).value == (1920, 1080)
        scr.query_one('#name', Input).value = 'vertical'
        scr.query_one('#aspect', Select).value = '9:16'
        scr.query_one('#fps', Select).value = 25
        await pilot.pause()
        await choose(pilot, scr, 'create')
        pj = json.loads((_isolated_config / 'vertical' / 'project.json').read_text())
        assert pj['aspect'] == '9:16'
        assert pj['resolution'] == [1080, 1920]
        assert pj['fps'] == 25


async def test_create_16_9_with_4k_writes_4k_resolution(_isolated_config):
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = await _open_project_screen(pilot, app)
        scr.query_one('#name', Input).value = 'big'
        scr.query_one('#resolution', Select).value = (3840, 2160)
        await pilot.pause()
        await choose(pilot, scr, 'create')
        pj = json.loads((_isolated_config / 'big' / 'project.json').read_text())
        assert pj['aspect'] == '16:9' and pj['resolution'] == [3840, 2160]


async def test_aspect_change_relists_resolutions_for_that_aspect(_isolated_config):
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = await _open_project_screen(pilot, app)
        scr.query_one('#resolution', Select).value = (3840, 2160)
        scr.query_one('#aspect', Select).value = '1:1'
        await pilot.pause()
        res = scr.query_one('#resolution', Select)
        assert res.value == (1080, 1080)  # 16:9 4K is not a 1:1 size -> back to the default
        offered = {v for _, v in res._options if v is not Select.BLANK}
        assert offered == set(project_mod.RESOLUTIONS['1:1'])
        scr.query_one('#name', Input).value = 'square'
        res.value = (2160, 2160)
        await pilot.pause()
        await choose(pilot, scr, 'create')
        pj = json.loads((_isolated_config / 'square' / 'project.json').read_text())
        assert pj['aspect'] == '1:1' and pj['resolution'] == [2160, 2160]


async def test_load_fills_aspect_fps_resolution_from_project_json(_isolated_config):
    proj = _isolated_config / 'legacy'
    project_mod.save(str(proj), project_mod.default_project('legacy', aspect='4:5', fps=30,
                                                              resolution=(2160, 2700)))
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = await _open_project_screen(pilot, app)
        scr.query_one('#dir', Input).value = str(proj)
        await pilot.pause()
        await choose(pilot, scr, 'load')
        assert scr.query_one('#aspect', Select).value == '4:5'
        assert scr.query_one('#fps', Select).value == 30
        await pilot.pause()  # the aspect Changed event lands after the fill — must not reset the size
        assert scr.query_one('#resolution', Select).value == (2160, 2700)


async def test_back_writes_nothing_after_editing_format_fields(_isolated_config):
    proj = _isolated_config / 'keep'
    project_mod.save(str(proj), project_mod.default_project('keep'))
    before = (proj / 'project.json').read_bytes()
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = await _open_project_screen(pilot, app)
        scr.query_one('#dir', Input).value = str(proj)
        await choose(pilot, scr, 'load')
        scr.query_one('#aspect', Select).value = '9:16'
        scr.query_one('#fps', Select).value = 25
        await pilot.pause()  # the size list refills for 9:16
        scr.query_one('#resolution', Select).value = (2160, 3840)
        await pilot.pause()
        await choose(pilot, scr, 'back')
    assert (proj / 'project.json').read_bytes() == before


async def test_every_format_field_on_screen_at_80x24():
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = await _open_project_screen(pilot, app)
        for wid in ('#aspect', '#fps', '#resolution'):
            assert on_screen(app, scr.query_one(wid)), f'{wid} off-screen at 80x24'
        for w in scr.query(Input):
            assert on_screen(app, w), f'{w!r} off-screen at 80x24'
        assert on_screen(app, scr.query_one('#actions'))
        assert on_screen(app, scr.query_one('.hint'))
