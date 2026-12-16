"""0.11.5 (user): the render screen's 'Text only' row —
- arriving via the design/inputs 'Render now — text animations only' route ticks it,
- with no motion graphics in the project it is ALWAYS ON, and unticking is not a silent
  no-op: the row goes back on and a dialogue offers the motion-graphics step,
- with graphics present it toggles freely."""
import json
import os

import pytest

from motion_pipeline import project
from motion_pipeline.tui.app import MenuApp, RenderScreen
from motion_pipeline.tui.fonts_screen import CheckRow


def mk(d, with_graphics=False):
    pd = str(d)
    p = project.default_project('demo')
    project.save(pd, p)
    if with_graphics:
        os.makedirs(os.path.join(pd, 'ai_graphics'), exist_ok=True)
        json.dump({'graphics': [{'id': 'g1', 'file': 'g.js',
                                 'anchor': {'section': 'default'}}]},
                  open(os.path.join(pd, 'ai_graphics', 'manifest.json'), 'w'))
        open(os.path.join(pd, 'ai_graphics', 'g.js'), 'w').write('// noop\n')
    return pd


async def _open_render(app, pd):
    async with app.run_test(size=(100, 30)) as pilot:
        app.project_dir = pd
        app.push_screen(RenderScreen())
        await pilot.pause()
        await asyncio_sleep()
        return app.screen


def _render_of(app):
    return next(s for s in app.screen_stack if isinstance(s, RenderScreen))


def _modal_open(app, name):
    return any(type(s).__name__ == name for s in app.screen_stack)


async def asyncio_sleep():
    import asyncio
    await asyncio.sleep(0.6)


@pytest.mark.asyncio
async def test_text_only_forced_on_without_graphics_and_dialogue(tmp_path):
    pd = mk(tmp_path / 'p')
    app = MenuApp()
    async with app.run_test(size=(100, 30)) as pilot:
        app.project_dir = pd
        app.push_screen(RenderScreen())
        await pilot.pause()
        await asyncio_sleep()
        render = _render_of(app)
        row = render.query_one('#text-only', CheckRow)
        assert row.value, 'without graphics the row must start ON'
        row.value = False                      # the user tries to remove the tick
        await pilot.pause()
        assert render.query_one('#text-only', CheckRow).value, 'the tick must come back'
        assert _modal_open(app, 'NoGraphicsScreen'), \
            'unticking without graphics must open the dialogue'
        # 'Add motion graphics' leads to the graphics step
        await pilot.click('#btn-graphics')
        await pilot.pause()
        assert not _modal_open(app, 'NoGraphicsScreen')


@pytest.mark.asyncio
async def test_text_only_free_toggle_with_graphics(tmp_path):
    pd = mk(tmp_path / 'p', with_graphics=True)
    app = MenuApp()
    async with app.run_test(size=(100, 30)) as pilot:
        app.project_dir = pd
        app.push_screen(RenderScreen())
        await pilot.pause()
        await asyncio_sleep()
        render = _render_of(app)
        row = render.query_one('#text-only', CheckRow)
        assert not row.value, 'with graphics the row starts OFF (the user decides)'
        row.value = True
        await asyncio_sleep()
        assert render.query_one('#text-only', CheckRow).value
        row.value = False
        await asyncio_sleep()
        assert not render.query_one('#text-only', CheckRow).value, 'with graphics it must stay off'
        assert not _modal_open(app, 'NoGraphicsScreen')


async def pilot_pause(app):
    import asyncio
    await asyncio.sleep(0.3)


@pytest.mark.asyncio
async def test_render_text_route_ticks_text_only(tmp_path):
    """The design screen's 'Render now — text animations only' leaves the render screen with
    'Text only' ticked (0.11.5: the route IS the text-only render)."""
    pd = mk(tmp_path / 'p', with_graphics=True)
    app = MenuApp()
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        app.project_dir = pd
        app.goto_step('render', text_only=True)   # the design/inputs text-only route
        await pilot.pause()
        await asyncio_sleep()
        render = _render_of(app)
        assert render.query_one('#text-only', CheckRow).value, 'the route must arrive ticked'