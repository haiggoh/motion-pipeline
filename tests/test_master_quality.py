"""0.8.14 (user 2026-12-02): master encode quality is a render-screen dropdown. 'Balanced' (qpmax
18, ~125 Mbit/s) is the default; labels state the measured bitrate rounded up to the next 0 or 5;
no setting low enough for banding to come back is offered (or accepted from project.json)."""
import json
import os

import pytest
from test_render_gates import ROOT, make_bin, make_project, run_render

from motion_pipeline import exports, render_cli

STRIP = os.path.join(ROOT, 'tests', 'fixtures', 'bg_strip_steep_gradient.png')


def test_quality_choices_are_the_measured_banding_safe_set():
    assert render_cli.MASTER_QUALITY == [(18, 'Balanced · ~125 Mbit/s'),
                                         (16, 'High · ~160 Mbit/s'),
                                         (14, 'Highest · ~200 Mbit/s')]
    assert render_cli.MASTER_QUALITY_DEFAULT == 18


def _with_qpmax(p, q):
    pj = os.path.join(p, 'project.json')
    d = json.load(open(pj))
    d['master_qpmax'] = q
    json.dump(d, open(pj, 'w'))


def test_render_scene_refuses_a_setting_that_brings_banding_back(tmp_path):
    p = make_project(tmp_path / 'q20')
    _with_qpmax(p, 20)
    b, _calls = make_bin(tmp_path)
    r = run_render(p, bin_dir=b)
    assert r.returncode == 2, (r.returncode, r.stderr[-300:])
    assert 'master_qpmax 20' in r.stderr and '18, 16, 14' in r.stderr, r.stderr[-300:]


def test_quality_setting_reaches_the_real_encode(tmp_path):
    """Delivery: x264 writes its own option string into the stream (SEI) — read the qpmax the
    encoder ACTUALLY used, for the default (no key) and for an explicit Highest."""
    for q, want in ((None, 18), (14, 14)):
        p = make_project(tmp_path / f'q{q}', duration=1.0, fps=60)
        if q:
            _with_qpmax(p, q)
        (tmp_path / f'b{q}').mkdir()
        b, _calls = make_bin(tmp_path / f'b{q}')
        r = run_render(p, bin_dir=b, extra_env={'HF_FAKE_STRIP': STRIP})
        assert r.returncode == 0, (q, r.stderr[-300:])
        data = open(os.path.join(p, 'renders', 'default', 'scene_00_s.mov'), 'rb').read()
        assert f' qpmax={want} '.encode() in data, (q, want)


def test_quality_change_is_labelled_for_the_export_dialog():
    assert exports.changes({'project:master_qpmax': 'a'}, {'project:master_qpmax': 'b'}) == ['master quality']


@pytest.mark.asyncio
async def test_render_screen_quality_dropdown_defaults_and_persists(tmp_path):
    from projfix import make_project as mk
    from test_render_screen import choose
    from textual.widgets import Select

    from motion_pipeline.tui.app import MenuApp
    d = mk(tmp_path / 'proj')
    app = MenuApp(full_render_cmd=['bash', '-c', 'exit 0'])
    app.project_dir = d
    async with app.run_test(size=(100, 34)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        sel = app.screen.query_one('#master-quality', Select)
        assert sel.value == 18
        assert sel.region.height > 0 and sel.region.bottom <= app.size.height   # on screen
        sel.value = 16
        await choose(pilot, app.screen, 'run')
        await pilot.pause(0.4)
    assert json.load(open(os.path.join(d, 'project.json')))['master_qpmax'] == 16
