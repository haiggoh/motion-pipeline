"""0.10.0 Task 4.1 (spec G / L16): picking 'Whisper medium' in Inputs then pressing Save must
use medium everywhere it is delivered — project.json, the prepare-only job argv, and the
on-screen engine line — with no stale base model lingering until the screen is left and
re-entered. Pilot test on the real screen; the model layer is mocked (no downloads)."""
import json
import os

import pytest
from textual.widgets import Select, Static
from tui_probe import choose

import motion_pipeline.tui.app as app_mod
from motion_pipeline import align_whisper, project
from motion_pipeline.tui.app import MenuApp


def mk_project(d, **over):
    d = str(d)
    p = project.default_project('demo')
    p.update(over)
    project.save(d, p)
    with open(os.path.join(d, 'transcript.txt'), 'w') as f:
        f.write('# A\nhello world\n')
    return d


def project_json(d):
    with open(os.path.join(d, 'project.json')) as f:
        return json.load(f)


@pytest.mark.asyncio
async def test_medium_pick_then_save_uses_medium(tmp_path, monkeypatch):
    """Pick whisper-medium, press Save with the medium engine already present (mocked):
    the saved project, the job argv, and the engine line must all reflect medium right
    after Save — not only after leaving and returning to the screen."""
    d = mk_project(tmp_path / 'proj', aligner='auto')
    monkeypatch.setattr(align_whisper, 'find_engine',
                        lambda model='base': ('/bin/whisper-cli', f'/models/ggml-{model}.bin'))
    dl_calls = []
    monkeypatch.setattr(align_whisper, 'ensure_model',
                        lambda *a, **kw: dl_calls.append(a))
    seen_argv = []
    monkeypatch.setattr(app_mod, 'run_command',
                        lambda app, cmd, *a, **kw: seen_argv.append(list(cmd)) or None)
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        app.project_dir = d
        app.push_screen(app.SCREENS['inputs']())
        await pilot.pause()
        scr = app.screen
        assert scr.query_one('#aligner', Select).value == 'auto'
        scr.query_one('#aligner', Select).value = 'whisper-medium'
        await pilot.pause()
        await choose(pilot, scr, 'save')
        await pilot.pause(0.3)
        # (1) the saved project names medium
        assert project_json(d)['aligner'] == 'whisper-medium', project_json(d)
        # (2) the timing job got the real prepare-only argv (no download, engine present)
        assert not dl_calls, dl_calls
        assert seen_argv and seen_argv[-1][-1] == '--prepare-only', seen_argv
        # (3) the engine line names medium immediately after Save
        line = str(scr.query_one('#engine-status', Static).render())
        assert 'medium' in line, line


# ---- 0.10.0 Task 4.2: medium install dialog, hidden retry row, text-style, render-now ----


def _mock_models(monkeypatch, have_medium=False):
    """Model layer mocked (no downloads, nothing written): base engine present, medium only
    when have['medium']; ensure_model just records the requested model."""
    have = {'medium': have_medium}
    calls = []
    monkeypatch.setattr(align_whisper, 'find_cli', lambda: '/usr/bin/true')
    monkeypatch.setattr(align_whisper, 'find_engine',
                        lambda model='base': ('/usr/bin/true', f'/m/ggml-{model}.bin')
                        if model == 'base' or have['medium'] else None)
    monkeypatch.setattr(align_whisper, 'ensure_model',
                        lambda mdir, url=None, progress=None, model='base':
                        calls.append(model) or mdir)
    return have, calls


def _menu_ids(scr):
    return [o.id for o in scr.query_one('#actions').options]


async def _open(pilot, app, d):
    from test_inputs_screen import open_inputs
    return await open_inputs(pilot, app, d)


@pytest.mark.asyncio
async def test_first_medium_pick_opens_install_dialog(tmp_path, monkeypatch):
    """Picking 'Whisper medium' while the model is absent opens the install dialog naming the
    ~1.5 GB download, with Install now / Not now drawn on screen."""
    from textual.widgets import Button
    from tui_probe import on_screen

    from motion_pipeline.tui.app import MediumModelScreen
    _mock_models(monkeypatch, have_medium=False)
    monkeypatch.setenv('MP_MODELS_DIR', str(tmp_path / 'models'))
    d = mk_project(tmp_path / 'proj', aligner='auto')
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await _open(pilot, app, d)
        scr.query_one('#aligner', Select).value = 'whisper-medium'
        await pilot.pause()
        assert isinstance(app.screen, MediumModelScreen), type(app.screen)
        text = str(app.screen.query_one('#overlay-text', Static).render())
        assert '1.5 GB' in text, text
        for bid in ('#btn-install', '#btn-not-now'):
            assert on_screen(app, app.screen.query_one(bid, Button)), bid


@pytest.mark.asyncio
async def test_not_now_reverts_aligner_and_downloads_nothing(tmp_path, monkeypatch):
    """'Not now' puts the aligner Select back to its previous value and downloads nothing."""
    _have, calls = _mock_models(monkeypatch, have_medium=False)
    monkeypatch.setenv('MP_MODELS_DIR', str(tmp_path / 'models'))
    d = mk_project(tmp_path / 'proj', aligner='auto')
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await _open(pilot, app, d)
        scr.query_one('#aligner', Select).value = 'whisper-medium'
        await pilot.pause()
        await pilot.click('#btn-not-now')
        await pilot.pause()
        assert app.screen is scr, type(app.screen)
        assert scr.query_one('#aligner', Select).value == 'auto'
        assert not calls, calls
        assert project_json(d)['aligner'] == 'auto'


@pytest.mark.asyncio
async def test_install_now_downloads_medium_without_pressing_save(tmp_path, monkeypatch):
    """'Install now' starts exactly one medium download (mocked ensure_model, model='medium')
    without the Save row being pressed; the project is saved with the medium aligner."""
    _have, calls = _mock_models(monkeypatch, have_medium=False)
    monkeypatch.setenv('MP_MODELS_DIR', str(tmp_path / 'models'))
    monkeypatch.setattr(app_mod, 'run_command', lambda app, cmd, *a, **kw: object())
    d = mk_project(tmp_path / 'proj', aligner='auto')
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await _open(pilot, app, d)
        scr.query_one('#aligner', Select).value = 'whisper-medium'
        await pilot.pause()
        await pilot.click('#btn-install')
        for _ in range(50):
            await pilot.pause(0.1)
            if calls:
                break
        assert calls == ['medium'], calls
        assert project_json(d)['aligner'] == 'whisper-medium'
        mdir = tmp_path / 'models'
        assert not mdir.exists() or not list(mdir.iterdir()), 'test wrote into MP_MODELS_DIR'


@pytest.mark.asyncio
async def test_medium_present_opens_no_dialog(tmp_path, monkeypatch):
    """When the medium model is already downloaded, picking it opens no dialog."""
    _have, calls = _mock_models(monkeypatch, have_medium=True)
    monkeypatch.setenv('MP_MODELS_DIR', str(tmp_path / 'models'))
    d = mk_project(tmp_path / 'proj', aligner='auto')
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await _open(pilot, app, d)
        scr.query_one('#aligner', Select).value = 'whisper-medium'
        await pilot.pause()
        assert app.screen is scr, type(app.screen)
        assert not calls, calls


@pytest.mark.asyncio
async def test_save_during_medium_download_queues_timing(tmp_path, monkeypatch):
    """Review Focus 5: Install now, then Save MID-download — exactly one download, then the
    timing job runs with the saved medium aligner (never base)."""
    import threading

    have, calls = _mock_models(monkeypatch, have_medium=False)
    release = threading.Event()

    def blocking_ensure(mdir, url=None, progress=None, model='base'):
        calls.append(model)
        if model == 'medium':
            release.wait(10)          # the 1.5 GB download is "in progress" until released
            have['medium'] = True
        return mdir
    monkeypatch.setattr(align_whisper, 'ensure_model', blocking_ensure)
    monkeypatch.setenv('MP_MODELS_DIR', str(tmp_path / 'models'))
    seen_argv = []
    monkeypatch.setattr(app_mod, 'run_command',
                        lambda app, cmd, *a, **kw: seen_argv.append(list(cmd)) or object())
    d = mk_project(tmp_path / 'proj', aligner='auto')
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await _open(pilot, app, d)
        scr.query_one('#aligner', Select).value = 'whisper-medium'
        await pilot.pause()
        await pilot.click('#btn-install')
        for _ in range(50):
            await pilot.pause(0.1)
            if calls:
                break
        assert calls == ['medium'], calls
        await choose(pilot, scr, 'save')          # Save while the download is blocked
        await pilot.pause(0.3)
        assert calls == ['medium'], f'Save started a second download: {calls}'
        assert not seen_argv, 'timings must wait for the download to finish'
        assert project_json(d)['aligner'] == 'whisper-medium'
        release.set()
        for _ in range(50):
            await pilot.pause(0.1)
            if seen_argv:
                break
        assert seen_argv and seen_argv[-1][-1] == '--prepare-only', seen_argv
        assert calls == ['medium'], calls


@pytest.mark.asyncio
async def test_retry_row_hidden_until_failure_and_rechecked_on_resume(tmp_path, monkeypatch):
    """'Retry speech model download' is hidden (not dimmed) unless model_state is failed:,
    and the check re-runs when the screen is resumed."""
    _mock_models(monkeypatch, have_medium=True)
    d = mk_project(tmp_path / 'proj')
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await _open(pilot, app, d)
        assert 'retry-model' not in _menu_ids(scr), _menu_ids(scr)
        app._set_model_state('failed: boom')
        await pilot.pause()
        menu = scr.query_one('#actions')
        assert 'retry-model' in _menu_ids(scr) and not menu.get_option('retry-model').disabled
        app.push_screen(app.SCREENS['colours']())
        await pilot.pause()
        app.pop_screen()
        await pilot.pause()                      # resume re-checks the failure state
        assert 'retry-model' in _menu_ids(scr), 'failure state lost on screen resume'
        app._set_model_state('ready')
        await pilot.pause()
        assert 'retry-model' not in _menu_ids(scr)


@pytest.mark.asyncio
async def test_text_style_prefilled_and_saved_with_inputs(tmp_path, monkeypatch):
    """The text-style Select prefills from project.json and Save persists the choice."""
    _mock_models(monkeypatch, have_medium=True)
    monkeypatch.setattr(app_mod, 'run_command', lambda app, cmd, *a, **kw: object())
    d = mk_project(tmp_path / 'proj', text_style='slide-up')
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await _open(pilot, app, d)
        sel = scr.query_one('#text-style', Select)
        assert sel.value == 'slide-up', sel.value
        sel.value = 'typewriter'
        await pilot.pause()
        await choose(pilot, scr, 'save')
        await pilot.pause(0.3)
        assert project_json(d)['text_style'] == 'typewriter', project_json(d)


@pytest.mark.asyncio
async def test_render_text_row_dim_until_timings_fresh(tmp_path, monkeypatch):
    """'Render now — text animations only' is enabled only while timing.json is fresh."""
    from test_timing_gate import mk

    _mock_models(monkeypatch, have_medium=True)
    monkeypatch.setattr(app_mod, 'run_command', lambda app, cmd, *a, **kw: object())
    d0 = mk_project(tmp_path / 'plain')           # no timing.json at all
    d, _p = mk(tmp_path / 'fresh')                # fresh timing.json
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr0 = await _open(pilot, app, d0)
        assert scr0.query_one('#actions').get_option('render-text').disabled
        app.pop_screen()
        await pilot.pause()
        scr = await _open(pilot, app, d)
        assert not scr.query_one('#actions').get_option('render-text').disabled
        p2 = dict(project.load(d), wpm=200)       # stale the saved timings on disk
        project.save(d, p2)
        app.push_screen(app.SCREENS['colours']())
        await pilot.pause()
        app.pop_screen()
        await pilot.pause()                       # resume re-checks freshness
        assert scr.query_one('#actions').get_option('render-text').disabled


@pytest.mark.asyncio
async def test_render_text_row_saves_style_and_opens_render_screen(tmp_path, monkeypatch):
    """With fresh timings, choosing the render-now row saves text_style, then goes to render."""
    from test_timing_gate import mk

    from motion_pipeline.tui.app import RenderScreen

    _mock_models(monkeypatch, have_medium=True)
    monkeypatch.setattr(app_mod, 'run_command', lambda app, cmd, *a, **kw: object())
    d, _p = mk(tmp_path / 'fresh')
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await _open(pilot, app, d)
        scr.query_one('#text-style', Select).value = 'words-appear'
        await pilot.pause()
        await choose(pilot, scr, 'render-text')
        await pilot.pause(0.3)
        assert isinstance(app.screen, RenderScreen), type(app.screen)
        assert project_json(d)['text_style'] == 'words-appear', project_json(d)


@pytest.mark.asyncio
async def test_escape_on_install_dialog_behaves_like_not_now(tmp_path, monkeypatch):
    """QC M1 row G: Escape on the medium-install dialog dismisses it as 'Not now' — the
    aligner Select reverts and nothing is downloaded or saved."""
    from motion_pipeline.tui.app import MediumModelScreen

    _have, calls = _mock_models(monkeypatch, have_medium=False)
    monkeypatch.setenv('MP_MODELS_DIR', str(tmp_path / 'models'))
    d = mk_project(tmp_path / 'proj', aligner='auto')
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await _open(pilot, app, d)
        scr.query_one('#aligner', Select).value = 'whisper-medium'
        await pilot.pause()
        assert isinstance(app.screen, MediumModelScreen), type(app.screen)
        await pilot.press('escape')
        await pilot.pause()
        assert app.screen is scr, type(app.screen)
        assert scr.query_one('#aligner', Select).value == 'auto'
        assert not calls, calls
        assert project_json(d)['aligner'] == 'auto'
