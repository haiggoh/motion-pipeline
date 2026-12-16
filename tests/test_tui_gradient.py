"""0.10.0 Task 5 UI tests (M2 addendum A1-A5): colours-screen shape Select + grid picker +
test-frame row, all pilot-driven delivered effects."""
import json
import os
import subprocess

import pytest
from textual.widgets import Select
from tui_probe import choose, on_screen

from motion_pipeline import scheme as scheme_mod
from motion_pipeline.tui.app import MenuApp
from motion_pipeline.tui.grid_picker import GridPointPicker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, 'tests', 'fixtures')


def _project(tmp_path, with_scheme=True):
    from test_render_gates import make_project
    p = make_project(tmp_path / 'proj', duration=2.0, fps=60)
    if with_scheme:
        scheme_mod.save_scheme(os.path.join(p, 'scheme.json'),
                               scheme_mod.validate_scheme(_base_scheme()))
    return p


def _base_scheme():
    return {'name': 't', 'background_dark': '#000000', 'background_light': '#202020',   # 0.12: text is checked on both
            'accent': '#ff0000', 'text': '#ffffff', 'gradient_stops': ['#000000', '#ffffff']}


async def _open_colours(pilot, app, p):
    app.project_dir = p
    app.push_screen(app.SCREENS['colours']())
    await pilot.pause()
    return app.screen


@pytest.mark.asyncio
async def test_shape_select_saves_to_scheme(tmp_path):
    p = _project(tmp_path)
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        scr = await _open_colours(pilot, app, p)
        sel = scr.query_one('#gradient-shape', Select)
        sel.value = 'radial-offset'
        await pilot.pause()
        pk = scr.query_one('#grid-picker', GridPointPicker)
        pk.focus()
        await pilot.press('right', 'down')
        await pilot.pause()
        await choose(pilot, scr, 'save')
        await pilot.pause()
        saved = json.load(open(os.path.join(p, 'scheme.json')))
        assert saved.get('gradient') == {'shape': 'radial-offset', 'center': [1, 1]}, saved.get('gradient')
        sel.value = 'horizontal'
        await pilot.pause()
        await choose(pilot, scr, 'save')
        await pilot.pause()
        saved = json.load(open(os.path.join(p, 'scheme.json')))
        assert 'gradient' not in saved, saved.get('gradient')   # absent key = horizontal


@pytest.mark.asyncio
async def test_picker_visible_only_for_offset(tmp_path):
    p = _project(tmp_path)
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        scr = await _open_colours(pilot, app, p)
        sel = scr.query_one('#gradient-shape', Select)
        pk = scr.query_one('#grid-picker', GridPointPicker)
        # 0.12 D7: the picker is an always-visible preview; its grid points show only off-centre
        for shape in ('horizontal', 'vertical', 'diagonal', 'radial'):
            sel.value = shape
            await pilot.pause()
            assert pk.display and '○' not in str(pk.render()), shape
        sel.value = 'radial-offset'
        await pilot.pause()
        assert '○' in str(pk.render())
        from tui_probe import reachable
        assert await reachable(app, pilot, pk), 'picker unreachable at 80x24'


@pytest.mark.asyncio
async def test_picker_draws_16_points_one_filled(tmp_path):
    p = _project(tmp_path)
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        scr = await _open_colours(pilot, app, p)
        sel = scr.query_one('#gradient-shape', Select)
        sel.value = 'radial-offset'
        await pilot.pause()
        pk = scr.query_one('#grid-picker', GridPointPicker)
        pk.focus()
        text = str(pk.render())
        assert text.count('○') + text.count('●') == 16, text
        assert text.count('●') == 1, text
        await pilot.press('right', 'down')
        await pilot.pause()
        assert (pk.i, pk.j) == (1, 1)
        assert str(pk.render()).count('●') == 1
        for _ in range(10):   # over-press clamps at the edge
            await pilot.press('right', 'down')
        await pilot.pause()
        assert (pk.i, pk.j) == (3, 3), (pk.i, pk.j)
        for _ in range(10):
            await pilot.press('left', 'up')
        await pilot.pause()
        assert (pk.i, pk.j) == (0, 0), (pk.i, pk.j)


@pytest.mark.asyncio
async def test_test_frame_row_dim_until_scheme_saved(tmp_path, monkeypatch):
    p = _project(tmp_path)   # scheme present -> row enabled at mount
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        scr = await _open_colours(pilot, app, p)
        menu = scr.query_one('#actions')
        assert not menu.get_option('test-frame').disabled
        os.remove(os.path.join(p, 'scheme.json'))
        app.push_screen(app.SCREENS['fonts']()); await pilot.pause()
        app.pop_screen(); await pilot.pause()          # resume re-checks the file
        assert menu.get_option('test-frame').disabled, 'dim when scheme.json is gone'
        seen = []
        monkeypatch.setattr('motion_pipeline.tui.jobs.run_command',
                            lambda app, cmd, log, on_finish=None: seen.append(list(cmd)) or None)
        await choose(pilot, scr, 'save')               # save via the screen -> row enables
        await pilot.pause()
        assert not menu.get_option('test-frame').disabled
        await choose(pilot, scr, 'test-frame')
        await pilot.pause(0.3)
        assert seen and any('render_cli' in c for c in seen[0]), seen
        assert '--still-frame' in seen[0] and '120' in seen[0], seen[0]


def test_offset_glow_executes():
    """A5: execute the generated page JS (node) for radial-offset center [1,2] — the
    lightest point sits at (1/3, 2/3) of the frame, not the centre."""
    from motion_pipeline import background
    pal = dict(background.__dict__ and {
        'gradient_stops': ['#0b1e3a', '#7fd4ff'], 'particle_colour': '#ffffff',
        'text': '#eaf6ff'}, gradient={'shape': 'radial-offset', 'center': [1, 2]})
    page = background.generate_background_page(pal)
    i = page.index('function gradT')
    fn = page[i:page.index('}', i) + 1]
    pts = [(x / 6, y / 6) for x in range(7) for y in range(7)]
    vals = []
    for x, y in pts:
        out = subprocess.run(['node', '-e', fn + f';console.log(gradT({x},{y}))'],
                             capture_output=True, text=True)
        assert out.returncode == 0, out.stderr
        vals.append((float(out.stdout.strip()), x, y))
    best = max(vals)
    assert abs(best[1] - 1 / 3) < 0.1 and abs(best[2] - 2 / 3) < 0.1, best
    assert best[0] > 0.9, best
