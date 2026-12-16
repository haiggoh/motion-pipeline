"""0.12 D4/D6/D7: the colours screen labels its backgrounds "background 1"/"background 2",
offers Solid — background 1/2 (each showing its colour), and its off-centre picker is an
always-visible rough PREVIEW below the swatches: cells painted with the composed background,
"VO text" in the text colour, ◆ in the accent. Every assertion reads what is drawn."""
import json
import math
import shutil
import subprocess

import pytest
from projfix import make_project
from tui_probe import on_screen

from motion_pipeline import background, gradient_preview
from motion_pipeline import scheme as scheme_mod
from motion_pipeline.tui.app import MenuApp
from motion_pipeline.tui.grid_picker import GridPointPicker

SCHEME = {'name': 'demo', 'background_dark': '#0b1a4c', 'background_light': '#1251a6',
          'accent': '#ffd000', 'text': '#f5f7ff'}
SHAPES = ['horizontal', 'vertical', 'diagonal', 'radial', 'radial-offset', 'solid-1', 'solid-2']


async def _open(app, pilot, tmp_path, scheme=SCHEME):
    pd = make_project(tmp_path / 'p')
    scheme_mod.save_scheme(f'{pd}/scheme.json', dict(scheme))
    app.project_dir = pd
    app.push_screen(app.SCREENS['colours']())
    await pilot.pause(0.3)
    return app.screen


def _cells(widget, y):
    """[(char, style)] per drawn cell of one rendered line."""
    out = []
    for seg in widget.render_line(y):
        out.extend((ch, seg.style) for ch in seg.text)
    return out


def _hex(color):
    r, g, b = color.get_truecolor()
    return f'#{r:02x}{g:02x}{b:02x}'


def _de(a, b):
    """OKLab distance x100 (≈ ΔE)."""
    la, lb = (scheme_mod.srgb_to_oklab(scheme_mod._hex_to_srgb(h)) for h in (a, b))
    return 100 * math.dist(la, lb)


def _bg_at(picker, x, y):
    ch, style = _cells(picker, y)[x]
    return _hex(style.bgcolor)


async def _shape(pilot, scr, value):
    scr.query_one('#gradient-shape').value = value
    await pilot.pause()


@pytest.mark.asyncio
async def test_background_rows_are_labelled_1_and_2(tmp_path):
    app = MenuApp()
    async with app.run_test(size=(80, 40)) as pilot:
        scr = await _open(app, pilot, tmp_path)
        labels = [str(w.render()) for w in scr.query('#colour-rows .colour-label')]
        assert labels[:2] == ['background 1', 'background 2'], labels


@pytest.mark.asyncio
async def test_solid_options_show_their_colour_and_follow_an_edit(tmp_path):
    app = MenuApp()
    async with app.run_test(size=(80, 40)) as pilot:
        scr = await _open(app, pilot, tmp_path)
        sel = scr.query_one('#gradient-shape')

        def swatch(value):
            prompt = next(p for p, v in sel._options if v == value)
            assert str(prompt).startswith(f'Solid — background {value[-1]}'), str(prompt)
            styles = [s.style for s in prompt.spans if 'on ' in str(s.style)]
            assert styles, f'{value}: no swatch span'
            return str(styles[0]).split('on ')[-1].strip()

        assert swatch('solid-1') == SCHEME['background_dark']
        assert swatch('solid-2') == SCHEME['background_light']
        await _shape(pilot, scr, 'solid-2')
        scr.query_one('#background_light').value = '2a7fd4'      # edit WHILE solid-2 is chosen
        await pilot.pause()
        assert swatch('solid-2') == '#2a7fd4'
        assert sel.value == 'solid-2', 'the edit dropped the solid choice'
        pk = scr.query_one('#grid-picker', GridPointPicker)
        x, y = pk.point_cell(0, 0)
        assert _de(_bg_at(pk, x, y), '#2a7fd4') < 2, 'preview still shows the old colour'


@pytest.mark.asyncio
async def test_picker_and_colour_rows_visible_for_every_shape(tmp_path):
    app = MenuApp()
    async with app.run_test(size=(80, 40)) as pilot:
        scr = await _open(app, pilot, tmp_path)
        for value in SHAPES:
            await _shape(pilot, scr, value)
            rows, pk = scr.query_one('#colour-rows'), scr.query_one('#grid-picker')
            assert rows.display and on_screen(app, rows), f'{value}: colour rows hidden'
            assert pk.display and on_screen(app, pk), f'{value}: preview hidden'
            assert rows.region.y + rows.region.height <= pk.region.y, f'{value}: preview not below'
            drawn = ''.join(ch for y in range(pk.region.height) for ch, _ in _cells(pk, y))
            assert ('○' in drawn) == (value == 'radial-offset'), f'{value}: grid points'


@pytest.mark.asyncio
async def test_preview_centre_is_stop2_and_a_far_corner_is_nearer_stop1(tmp_path):
    app = MenuApp()
    async with app.run_test(size=(80, 40)) as pilot:
        scr = await _open(app, pilot, tmp_path)
        await _shape(pilot, scr, 'radial-offset')
        pk = scr.query_one('#grid-picker', GridPointPicker)
        pk.focus()
        await pilot.press('right', 'down', 'down', 'enter'); await pilot.pause()   # (1, 2)
        assert (pk.i, pk.j) == (1, 2)
        cx, cy = pk.point_cell(1, 2)
        assert _de(_bg_at(pk, cx, cy), SCHEME['background_light']) < 2
        fx, fy = pk.point_cell(3, 0)                         # the corner farthest from (1, 2)
        far = _bg_at(pk, fx, fy)
        assert _de(far, SCHEME['background_dark']) < _de(far, SCHEME['background_light'])


@pytest.mark.asyncio
async def test_vo_text_and_symbol_carry_text_and_accent_colours(tmp_path):
    app = MenuApp()
    async with app.run_test(size=(80, 40)) as pilot:
        scr = await _open(app, pilot, tmp_path)
        pk = scr.query_one('#grid-picker', GridPointPicker)
        for y in range(pk.region.height):
            cells = _cells(pk, y)
            line = ''.join(ch for ch, _ in cells)
            if 'VO text' in line:
                x = line.index('VO text')
                assert all(_hex(st.color) == SCHEME['text'] for _ch, st in cells[x:x + 7])
                assert '◆' in line[x + 7:], line
                assert _hex(cells[line.index('◆')][1].color) == SCHEME['accent']
                return
        raise AssertionError('no "VO text" sample drawn in the preview')


@pytest.mark.asyncio
async def test_offset_centre_survives_shape_round_trip(tmp_path):
    app = MenuApp()
    async with app.run_test(size=(80, 40)) as pilot:
        scr = await _open(app, pilot, tmp_path)
        await _shape(pilot, scr, 'radial-offset')
        pk = scr.query_one('#grid-picker', GridPointPicker)
        pk.focus()
        await pilot.press('right', 'right', 'down', 'enter'); await pilot.pause()   # (2, 1)
        await _shape(pilot, scr, 'horizontal')
        await _shape(pilot, scr, 'radial-offset')
        assert (pk.i, pk.j) == (2, 1)
        x, y = pk.point_cell(2, 1)
        assert _cells(pk, y)[x][0] == '●', 'the picked point is not drawn after the round trip'


@pytest.mark.asyncio
async def test_saved_offset_centre_and_solid_are_reloaded(tmp_path):
    """Reopening the screen shows what scheme.json holds — a Save right after must not reset it."""
    app = MenuApp()
    async with app.run_test(size=(80, 40)) as pilot:
        scr = await _open(app, pilot, tmp_path,
                          dict(SCHEME, gradient={'shape': 'radial-offset', 'center': [3, 1]}))
        pk = scr.query_one('#grid-picker', GridPointPicker)
        assert scr.query_one('#gradient-shape').value == 'radial-offset'
        assert (pk.i, pk.j) == (3, 1)
        app.pop_screen(); await pilot.pause()
        scheme_mod.save_scheme(f'{app.project_dir}/scheme.json',
                               dict(SCHEME, gradient={'shape': 'solid', 'background': 2}))
        app.push_screen(app.SCREENS['colours']()); await pilot.pause(0.3)
        assert app.screen.query_one('#gradient-shape').value == 'solid-2'


@pytest.mark.asyncio
async def test_save_writes_the_solid_choice(tmp_path):
    from tui_probe import choose
    app = MenuApp()
    async with app.run_test(size=(80, 40)) as pilot:
        scr = await _open(app, pilot, tmp_path)
        await _shape(pilot, scr, 'solid-1')
        await choose(pilot, scr, 'save')
        on_disk = json.load(open(f'{app.project_dir}/scheme.json'))
        assert on_disk['gradient'] == {'shape': 'solid', 'background': 1}, on_disk


POINTS = [(0, 0), (1, 0), (0, 1), (1, 1), (0.5, 0.5), (0.25, 0.75), (0.8, 0.1), (0.33, 0.66), (0.1, 0.9)]


@pytest.mark.skipif(not shutil.which('node'), reason='node not on PATH')
@pytest.mark.parametrize('g', [{'shape': 'horizontal'}, {'shape': 'vertical'}, {'shape': 'diagonal'},
                               {'shape': 'radial'}, {'shape': 'radial-offset', 'center': [1, 2]},
                               {'shape': 'radial-offset', 'center': [3, 0]},
                               {'shape': 'solid', 'background': 2}])
def test_gradient_t_matches_the_emitted_js(g):
    W, H = 1920, 1080
    js = background.gradient_fn_js(g, W, H) + f'\nconsole.log(JSON.stringify({json.dumps(POINTS)}.map(([x,y])=>gradT(x,y))))'
    out = json.loads(subprocess.run(['node', '-e', js], capture_output=True, text=True, check=True).stdout)
    center = tuple(g['center']) if 'center' in g else None
    for (x, y), want in zip(POINTS, out):
        got = gradient_preview.gradient_t(g['shape'], center, x, y, W / H)
        assert abs(got - want) < 1e-5, (g, x, y, got, want)


@pytest.mark.asyncio
@pytest.mark.parametrize('variants_on', [False, True])
async def test_collapsed_gradient_choice_is_readable_and_on_screen(tmp_path, variants_on):
    """The closed dropdown must say WHICH solid background it is, and must stay on-screen with
    the variant fields showing (0.11.x pushed it to x=74..96 at 80 columns)."""
    app = MenuApp()
    async with app.run_test(size=(80, 40)) as pilot:
        scr = await _open(app, pilot, tmp_path)
        if variants_on:
            scr.query_one('#multi').value = True; await pilot.pause()
            scr.query_one('#variant').value = '__new__'; await pilot.pause()
        await _shape(pilot, scr, 'solid-2')
        sel = scr.query_one('#gradient-shape')
        assert on_screen(app, sel), f'gradient choice off-screen: {sel.region}'
        label = sel.query_one('SelectCurrent #label')   # the closed dropdown's drawn text
        shown = ''.join(seg.text for y in range(label.region.height) for seg in label.render_line(y))
        assert 'Solid — background 2' in shown, shown


@pytest.mark.asyncio
async def test_solid_bg1_clears_a_bg2_failure_and_saves(tmp_path):
    """M2 premortem: a 0.11.x project whose text fails only on background 2 picks Solid —
    background 1; the failure must clear on screen and Save must go through."""
    from tui_probe import choose
    sevenone = {'name': 'demo', 'background_dark': '#951e3d', 'background_light': '#ff0230',
                'accent': '#00ffcf', 'text': '#ffffff', 'contrast_override': True}
    app = MenuApp()
    async with app.run_test(size=(80, 40)) as pilot:
        scr = await _open(app, pilot, tmp_path, sevenone)
        assert 'background 2' in str(scr.query_one('#error').render())
        await _shape(pilot, scr, 'solid-1')
        assert 'background 2' not in str(scr.query_one('#error').render())
        assert str(scr.query_one('#flag-background_light').render()) == ''
        await choose(pilot, scr, 'save')
        on_disk = json.load(open(f'{app.project_dir}/scheme.json'))
        assert on_disk['gradient'] == {'shape': 'solid', 'background': 1}, on_disk


@pytest.mark.asyncio
async def test_reloaded_offset_centre_survives_save(tmp_path):
    from tui_probe import choose
    app = MenuApp()
    async with app.run_test(size=(80, 40)) as pilot:
        scr = await _open(app, pilot, tmp_path,
                          dict(SCHEME, gradient={'shape': 'radial-offset', 'center': [3, 1]}))
        await choose(pilot, scr, 'save')
        assert json.load(open(f'{app.project_dir}/scheme.json'))['gradient']['center'] == [3, 1]
