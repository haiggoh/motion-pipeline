"""B2 (0.8.0 plan): jobs.run_command runs on an APP worker (tui/jobs.py:32), so on_finish
outlives the screen. 0.7.1 guarded _on_timing_done; the render callbacks and the fonts scan
callback were still unguarded — NoMatches on the removed screen (same crash class the user
hit via step 6 mid-job). Modelled on tests/test_timing_done_unmounted.py. RED pre-fix."""
import json
import os

import pytest
from textual.widgets import Static

from motion_pipeline.tui.app import MenuApp


@pytest.mark.asyncio
async def test_render_callbacks_on_removed_screen_do_not_crash(tmp_path):
    a = MenuApp()
    a.project_dir = str(tmp_path)
    async with a.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = a.SCREENS['render']()
        a.push_screen(scr)
        await pilot.pause()
        a.pop_screen()
        await pilot.pause()
        await scr.remove()
        await pilot.pause()
        scr._on_setup_done(0)          # NoMatches pre-fix (and B1's NameError)
        scr._on_check_done(0)
        scr.on_render_done(0)


@pytest.mark.asyncio
async def test_bgtest_render_done_on_removed_screen_does_not_crash(tmp_path):
    a = MenuApp()
    a.project_dir = str(tmp_path)
    async with a.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = a.SCREENS['bgtest']()
        a.push_screen(scr)
        await pilot.pause()
        a.pop_screen()
        await pilot.pause()
        await scr.remove()
        await pilot.pause()
        scr.on_render_done(0)          # NoMatches '#image' pre-fix


@pytest.mark.asyncio
async def test_fonts_scan_done_on_removed_screen_does_not_crash(tmp_path):
    a = MenuApp()
    a.project_dir = str(tmp_path)
    async with a.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = a.SCREENS['fonts']()
        a.push_screen(scr)
        await pilot.pause()
        a.pop_screen()
        await pilot.pause()
        await scr.remove()
        await pilot.pause()
        scr._on_scan_done([])          # NoMatches '#font-search' pre-fix (thread callback)


@pytest.mark.asyncio
async def test_fonts_scan_done_mid_teardown_does_not_crash(tmp_path):
    """Gate 0.8.7 (-n 12): the scan finished while the popped screen was half torn down —
    #font-search still there, #fonts already gone -> NoMatches('#fonts'). Reproduced
    deterministically by removing #fonts on a popped-but-not-yet-removed screen."""
    a = MenuApp()
    a.project_dir = str(tmp_path)
    async with a.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = a.SCREENS['fonts']()
        a.push_screen(scr)
        await pilot.pause()
        await scr.query_one('#fonts').remove()   # partial teardown
        a.pop_screen()
        assert scr.query('#font-search')          # the old single-widget guard would pass
        scr._on_scan_done([])


# ---- user report 2026-12-10 (0.10.1): test-frame on_finish after leaving the colours screen ----

DARKISH = {'name': 'acme', 'background_dark': '#0b1a4c', 'background_light': '#1251a6',
           'accent': '#ffb400', 'text': '#f5f7ff'}


def _colours_project(tmp_path):
    """Project + scheme so test-frame is enabled, PLUS the PNG the stubbed job 'wrote' —
    _done's success branch needs rc==0 AND os.path.isfile(png)."""
    from motion_pipeline import project as project_mod
    pd = tmp_path / 'acme'
    project_mod.save(str(pd), project_mod.default_project('acme'))
    with open(pd / 'scheme.json', 'w') as f:
        json.dump(dict(DARKISH), f)
    png = pd / 'scratch' / 'test-render' / 'default' / '_test_frame.png'
    png.parent.mkdir(parents=True, exist_ok=True)
    png.write_text('')
    return str(pd)


def _stub_test_frame(monkeypatch):
    """Stub jobs.run_command (imported lazily inside on_action, so the module attr wins) and
    subprocess.Popen (the Quick Look spawn — recorded, never really opened in tests)."""
    import subprocess

    from motion_pipeline.tui import jobs
    captured, ql = {}, []
    def fake_run(app, cmd, log, on_finish=None):
        captured['on_finish'] = on_finish
        return jobs.Job()
    monkeypatch.setattr(jobs, 'run_command', fake_run)
    monkeypatch.setattr(subprocess, 'Popen', lambda argv, *x, **k: ql.append(argv))
    return captured, ql


@pytest.mark.asyncio
async def test_colours_test_frame_finishes_on_mounted_screen(tmp_path, monkeypatch):
    """Control: the still-frame job finishing while the colours screen is up updates #preview
    and hands the PNG to Quick Look (recorded, not spawned)."""
    a = MenuApp()
    a.project_dir = _colours_project(tmp_path)
    captured, ql = _stub_test_frame(monkeypatch)
    async with a.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = a.SCREENS['colours']()
        a.push_screen(scr)
        await pilot.pause()
        scr.on_action('test-frame')
        await pilot.pause()
        assert captured.get('on_finish') is not None, 'runner stub not wired'
        captured['on_finish'](0)
        await pilot.pause()
        assert 'test frame (frame 120)' in str(scr.query_one('#preview', Static).render())
        assert ql and ql[0][0] == 'qlmanage' and ql[0][2].endswith('_test_frame.png'), ql


@pytest.mark.asyncio
async def test_colours_test_frame_done_on_removed_screen_does_not_crash(tmp_path, monkeypatch):
    """The reported crash (0.10.1): Test frame (frame 120) started, then b/Back (or Continue
    to Font) while the still renders -> on_finish fires on the removed screen -> NoMatches
    '#preview'. rc=0 AND rc!=0 ('#error' branch) must both survive, and Quick Look must not
    open for a screen that is gone."""
    a = MenuApp()
    a.project_dir = _colours_project(tmp_path)
    captured, ql = _stub_test_frame(monkeypatch)
    async with a.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = a.SCREENS['colours']()
        a.push_screen(scr)
        await pilot.pause()
        scr.on_action('test-frame')
        await pilot.pause()
        a.pop_screen(); await pilot.pause()
        await scr.remove(); await pilot.pause()
        captured['on_finish'](0)     # NoMatches '#preview' pre-fix (the user's traceback)
        captured['on_finish'](1)     # NoMatches '#error' pre-fix (the failure branch)
        assert not ql, 'Quick Look must not open for a removed screen'


@pytest.mark.asyncio
async def test_graphics_check_done_on_removed_screen_does_not_crash(tmp_path):
    """Same crash class on the AI graphics screen: check-graphics finishing after the user
    left -> the on_finish lambda queried '#status' (NoMatches pre-fix)."""
    a = MenuApp()
    a.project_dir = str(tmp_path)
    async with a.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = a.SCREENS['graphics']()
        a.push_screen(scr)
        await pilot.pause()
        a.pop_screen(); await pilot.pause()
        await scr.remove(); await pilot.pause()
        scr._check_graphics_done(0)   # NoMatches '#status' pre-fix


# ---- 0.10.2: the whisper-medium download finishing/failing after leaving the inputs screen ----

def _stub_download(monkeypatch, ensure_model):
    """ensure_model blocks until the screen is REALLY removed, so the completion lands on
    the removed screen deterministically (never mid-teardown, never still-mounted)."""
    import threading

    from motion_pipeline import align_whisper
    gone = threading.Event()

    def blocked(*args, **kwargs):
        assert gone.wait(timeout=5), 'screen never removed'
        return ensure_model(*args, **kwargs)
    monkeypatch.setattr(align_whisper, 'ensure_model', blocked)
    return gone


@pytest.mark.asyncio
async def test_whisper_download_done_on_removed_screen_does_not_compute_timings(tmp_path, monkeypatch):
    """Save inputs picks the medium model, the user leaves while the ~1.5 GB download runs;
    when it finishes, the app-level engine state still updates but the timings job must NOT
    start on the removed screen (NoMatches '#timing-log' pre-fix)."""
    from motion_pipeline.tui.app import InputsScreen
    a = MenuApp()
    a.project_dir = str(tmp_path)
    gone = _stub_download(monkeypatch, lambda *args, **kwargs: None)
    started = []
    async with a.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = InputsScreen()
        a.push_screen(scr)
        await pilot.pause()
        scr._download_medium_then_time(str(tmp_path))
        await pilot.pause()
        scr._start_timing = lambda pd: started.append(pd)   # must stay un-called post-removal
        a.pop_screen(); await pilot.pause()
        await scr.remove(); await pilot.pause()
        gone.set()
        import time as _t
        deadline = _t.monotonic() + 5
        while a.model_state != 'ready' and _t.monotonic() < deadline:
            await pilot.pause(0.05)
        assert a.model_state == 'ready', a.model_state      # the app-level handoff still ran
        assert started == [], 'timings must not compute on a removed screen'


@pytest.mark.asyncio
async def test_whisper_download_failure_on_removed_screen_does_not_touch_widgets(tmp_path, monkeypatch):
    """The failure branch evaluated query_one('#error') IN THE WORKER THREAD (pre-fix:
    NoMatches in the worker) — after leaving, the failure may only update the app-level
    engine state."""
    from motion_pipeline.tui.app import InputsScreen
    a = MenuApp()
    a.project_dir = str(tmp_path)

    def boom(*args, **kwargs):
        raise RuntimeError('boom')
    gone = _stub_download(monkeypatch, boom)
    touched = []
    async with a.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        scr = InputsScreen()
        a.push_screen(scr)
        await pilot.pause()
        scr._download_medium_then_time(str(tmp_path))
        await pilot.pause()
        def _q(*args, **kwargs):
            touched.append(args)
            return InputsScreen.query_one(scr, *args, **kwargs)   # would NoMatches now
        scr.query_one = _q                          # record any post-removal query attempt
        a.pop_screen(); await pilot.pause()
        await scr.remove(); await pilot.pause()
        gone.set()
        import time as _t
        deadline = _t.monotonic() + 5
        while not str(a.model_state).startswith('failed') and _t.monotonic() < deadline:
            await pilot.pause(0.05)
        assert str(a.model_state).startswith('failed'), a.model_state
        assert touched == [], '#error must not be queried on a removed screen'
