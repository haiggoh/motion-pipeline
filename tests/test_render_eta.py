"""User 2026-11-30 feature request: an ETA for render time. render_scene.sh emits
'progress: frame <done>/<total> scene <i>/<n>' (cumulative over the scenes of this run); the
render screens turn that into 'rendering — scene i/n · frame d/t · ~N min left'."""
import json
import os

import pytest
from textual.widgets import Static
from test_render_gates import make_bin, make_project, run_render

from motion_pipeline import render_cli


def test_parse_frame_progress():
    assert render_cli.parse_frame_progress('progress: frame 340/1500 scene 2/5') == (340, 1500, 2, 5)
    assert render_cli.parse_frame_progress('progress: 3/5 align') is None
    assert render_cli.parse_frame_progress('[render_scene] x') is None


def test_eta_from_frame_rate_with_a_fake_clock():
    t = [100.0]
    eta = render_cli.RenderEta(clock=lambda: t[0])
    assert eta.update(0, 1000) is None            # no rate yet
    t[0] = 110.0
    assert eta.update(100, 1000) is None          # first frames: the clock starts here
    t[0] = 120.0
    assert eta.update(200, 1000) == 80.0          # 100 frames / 10 s -> 800 left -> 80 s
    t[0] = 140.0
    assert eta.update(400, 1000) == 60.0          # 300 frames / 30 s -> 600 left -> 60 s


def test_status_text():
    assert render_cli.render_status(340, 1500, 2, 5, 170.0) == \
        'rendering — scene 2/5 · frame 340/1500 · ~3 min left'
    assert render_cli.render_status(1490, 1500, 5, 5, 20.0) == \
        'rendering — scene 5/5 · frame 1490/1500 · <1 min left'
    assert render_cli.render_status(0, 1500, 1, 5, None) == \
        'rendering — scene 1/5 · frame 0/1500 · estimating…'


def test_render_scene_emits_cumulative_frame_progress(tmp_path):
    p = make_project(tmp_path / 'eta')
    b, _calls = make_bin(tmp_path)
    r = run_render(p, bin_dir=b)
    assert r.returncode == 0, r.stderr[-600:]
    lines = [render_cli.parse_frame_progress(x) for x in r.stdout.splitlines()]
    lines = [x for x in lines if x]
    assert lines, r.stdout[-800:]
    fps = json.load(open(os.path.join(p, 'project.json')))['fps']
    s0 = json.load(open(os.path.join(p, 'src', 'scenes.json')))[0]
    total = round((s0['end'] - s0['start']) * fps)   # test mode renders the first scene only
    assert lines[-1] == (total, total, 1, 1), lines[-3:]
    assert all(d <= t for d, t, _, _ in lines)


@pytest.mark.asyncio
async def test_render_screen_status_shows_the_eta(tmp_path):
    from motion_pipeline.tui.app import MenuApp, _RenderLog
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 40)) as pilot:
        app.push_screen(app.SCREENS['bgtest']())
        await pilot.pause()
        scr = app.screen
        t = [0.0]
        log = _RenderLog(scr.query_one('#log'), scr.query_one('#status', Static),
                         render_cli.RenderEta(clock=lambda: t[0]))
        log.write('progress: frame 10/1000 scene 1/2')
        t[0] = 100.0
        log.write('progress: frame 110/1000 scene 1/2')      # 1 fps -> 890 s left -> ~15 min
        await pilot.pause()
        assert str(scr.query_one('#status', Static).render()) == \
            'rendering — scene 1/2 · frame 110/1000 · ~15 min left'


@pytest.mark.asyncio
async def test_render_screens_hand_the_eta_log_to_the_job(tmp_path, monkeypatch):
    from motion_pipeline.tui import app as app_mod
    seen = []
    monkeypatch.setattr(app_mod, 'run_command', lambda a, cmd, log, on_finish=None: seen.append(log))
    a = app_mod.MenuApp(test_render_cmd=['true'])
    a.project_dir = str(tmp_path)
    async with a.run_test(size=(100, 40)) as pilot:
        a.push_screen(a.SCREENS['bgtest']())
        await pilot.pause()
        a.screen.on_action('run')
        await pilot.pause()
    assert seen and isinstance(seen[0], app_mod._RenderLog), seen
