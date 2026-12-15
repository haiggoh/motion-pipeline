"""2026-12-14: a long CheckRow label must WRAP at the screen edge, never clip.
Textual's Button declares `width: auto` and sizes to its longest line, so an 80-column
label in an 80-column terminal overflows its container and the tail is cut off — the
render screen's two rows were unreadable. CheckRow is a full-width row: it must wrap."""
import pytest
from textual.widgets import Label

from motion_pipeline import project
from motion_pipeline.tui.app import MenuApp
from motion_pipeline.tui.fonts_screen import CheckRow


def mk(d):
    d = str(d)
    p = project.default_project('demo')
    project.save(d, p)
    return d


@pytest.mark.asyncio
@pytest.mark.parametrize('row_id', ['full-master', 'text-only'])
async def test_render_checkrows_wrap_at_80_columns(tmp_path, row_id):
    app = MenuApp()
    app.project_dir = mk(tmp_path / 'proj')
    async with app.run_test(size=(80, 24)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        scr = app.screen
        row = scr.query_one(f'#{row_id}', CheckRow)
        assert row.region.width <= scr.region.width, (
            f'#{row_id} is {row.region.width} wide on an {scr.region.width}-column '
            'screen — the label clips instead of wrapping')
        assert row.region.width <= row.parent.region.width, f'#{row_id} overflows its container'
        assert row.region.height > 1, f'#{row_id} stays one line — long labels must wrap'


@pytest.mark.asyncio
async def test_colours_checkrow_wraps_at_80_columns(tmp_path):
    app = MenuApp()
    app.project_dir = mk(tmp_path / 'proj')
    async with app.run_test(size=(80, 24)) as pilot:
        app.push_screen(app.SCREENS['colours']())
        await pilot.pause()
        scr = app.screen
        row = scr.query_one('#multi', CheckRow)
        assert row.region.width <= scr.region.width
        assert row.region.width <= row.parent.region.width


@pytest.mark.asyncio
async def test_no_label_clips_at_80_columns(tmp_path):
    """The same clipping shape exists for any auto-width Label: none may be wider
    than the screen on any submenu screen."""
    app = MenuApp()
    app.project_dir = mk(tmp_path / 'proj')
    clipped = []
    async with app.run_test(size=(80, 24)) as pilot:
        for key in ('project', 'inputs', 'design', 'graphics', 'fonts', 'zones', 'render', 'colours'):
            app.push_screen(app.SCREENS[key]())
            await pilot.pause()
            for w in app.screen.query(Label):
                if w.region.width > app.screen.region.width:
                    clipped.append(f'{key}:{w.id or "?"} {w.region.width}>{app.screen.region.width}')
    assert not clipped, 'labels wider than the screen (clipped): ' + '; '.join(clipped)