"""Task 2 (plan 2026-11-16): InputsScreen prefill + wpm/language/aligner fields; saving the
transcript must not clear the saved voiceover (the data-loss bug). Pilot tests, real screen."""
import json
import os

import pytest
from textual.widgets import Input, Select, Static
from tui_probe import choose

from motion_pipeline import align, project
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


async def open_inputs(pilot, app, d):
    app.project_dir = d
    app.push_screen(app.SCREENS['inputs']())
    await pilot.pause()
    return app.screen


async def save(pilot, scr):
    await choose(pilot, scr, 'save')
    await pilot.pause()


@pytest.mark.asyncio
async def test_inputs_prefilled_from_project(tmp_path):
    d = mk_project(tmp_path / 'proj', vo='audio/vo.wav', wpm=180, language='en', aligner='classical')
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await open_inputs(pilot, app, d)
        assert scr.query_one('#transcript', Input).value == 'transcript.txt'
        assert scr.query_one('#vo', Input).value == 'audio/vo.wav'
        # B4: with a VO set the wpm Input is replaced by the measured indicator
        assert not scr.query('#wpm') and scr.query('#wpm-indicator') is not None
        assert scr.query_one('#language', Select).value == 'en'
        assert scr.query_one('#aligner', Select).value == 'classical'


@pytest.mark.asyncio
async def test_saving_transcript_keeps_vo(tmp_path):
    d = mk_project(tmp_path / 'proj', vo='audio/vo.wav')
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await open_inputs(pilot, app, d)
        scr.query_one('#transcript', Input).value = 'transcript.txt'  # touch transcript only
        await save(pilot, scr)
        assert project_json(d)['vo'] == 'audio/vo.wav'


@pytest.mark.asyncio
async def test_wpm_out_of_range_refused(tmp_path):
    d = mk_project(tmp_path / 'proj')
    before = open(os.path.join(d, 'project.json')).read()
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await open_inputs(pilot, app, d)
        scr.query_one('#wpm', Input).value = '20'
        await save(pilot, scr)
        err = str(scr.query_one('#error', Static).render())
        assert 'wpm' in err, err
        assert open(os.path.join(d, 'project.json')).read() == before  # nothing written


@pytest.mark.asyncio
async def test_language_and_aligner_saved(tmp_path):
    d = mk_project(tmp_path / 'proj')
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await open_inputs(pilot, app, d)
        scr.query_one('#language', Select).value = 'en'
        scr.query_one('#aligner', Select).value = 'whisper'
        await save(pilot, scr)
        pj = project_json(d)
        assert pj['language'] == 'en' and pj['aligner'] == 'whisper' and pj['wpm'] == 140


@pytest.mark.asyncio
async def test_aligner_option_names_the_model_it_uses(tmp_path):
    """0.12.1 (user 2026-12-16): the option printed only 'Whisper (required)' — 'required' is a
    placeholder, not a model name; the user assumed it meant base without being told. The
    option names its model (the app's default engine, ggml-base.bin) and says what happens
    when it is missing. RED on the old label before the fix."""
    d = mk_project(tmp_path / 'proj')
    app = MenuApp()
    async with app.run_test(size=(80, 24)) as pilot:
        scr = await open_inputs(pilot, app, d)
        row = scr.query_one('#aligner')
        prompts = {v: str(p) for p, v in row._options}   # Select._options = (prompt, value)
        assert 'base' in prompts['whisper'], prompts['whisper']
        assert 'fallback' in prompts['whisper'], prompts['whisper']
        r = row.region
        assert r.y + r.height <= 24, (r, scr.size)     # the row stays fully on-screen at 80x24


async def _wait_for(predicate, pilot, tries=60):
    for _ in range(tries):
        await pilot.pause(0.1)
        if predicate():
            return True
    return False


@pytest.mark.asyncio
async def test_save_reports_prepare_failure_with_named_error(tmp_path):
    """Task 5 (A5a/b): a failing prepare-only job must surface its named error line and must
    not leave the status stuck on 'computing timings…'."""
    d = mk_project(tmp_path / 'proj')
    cmd = ['bash', '-c', 'echo "missing dependency: transcript /x — set it in step 5 (Transcript + voiceover)" >&2; exit 3']
    app = MenuApp(test_prepare_cmd=cmd)
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await open_inputs(pilot, app, d)
        await save(pilot, scr)
        ok = await _wait_for(
            lambda: 'missing dependency' in str(scr.query_one('#error', Static).render()), pilot)
        err = str(scr.query_one('#error', Static).render())
        status = str(scr.query_one('#status', Static).render())
        assert ok, f'error line never appeared: error={err!r} status={status!r}'
        assert 'missing dependency: transcript /x' in err, err
        assert 'computing timings' not in status, status


@pytest.mark.asyncio
async def test_save_success_reports_timing_counts(tmp_path):
    """Task 5 (A5a): a successful prepare-only job reports the saved counts."""
    d = mk_project(tmp_path / 'proj')
    helper = tmp_path / 'fake_prepare.sh'
    helper.write_text(
        '#!/bin/bash\n'
        f'printf \'{{"method": "estimated", "inputs": "x"}}\' > "{d}/timing.json"\n'
        f'printf \'{{"words": [{{"id": "w1"}}, {{"id": "w2"}}], "sections": [{{"name": "A"}}]}}\' '
        f'> "{d}/transcript_model.json"\n'
        'exit 0\n')
    app = MenuApp(test_prepare_cmd=['bash', str(helper)])
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await open_inputs(pilot, app, d)
        await save(pilot, scr)
        ok = await _wait_for(
            lambda: 'timings saved' in str(scr.query_one('#status', Static).render()), pilot)
        status = str(scr.query_one('#status', Static).render())
        assert ok, f'status never updated: {status!r}'
        assert 'timings saved — 2 words, 1 chapter, engine estimated' in status, status


@pytest.mark.asyncio
async def test_save_with_docx_transcript_reports_sections_and_words(tmp_path):
    """Task 15 (B4) delivery level: a .docx transcript set in the field saves through the REAL
    prepare-only job and the status reports 'N sections, M words'."""
    import shutil

    from projfix import DARK

    from motion_pipeline.scheme import save_scheme
    d = mk_project(tmp_path / 'proj', fonts={'family': 'Montserrat'})
    save_scheme(os.path.join(d, 'scheme.json'), DARK)
    docx = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        'fixtures', 'transcripts', 'sample.docx')
    shutil.copy(docx, os.path.join(d, 'transcript.docx'))
    app = MenuApp()          # real prepare-only command
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await open_inputs(pilot, app, d)
        scr.query_one('#transcript', Input).value = 'transcript.docx'
        await save(pilot, scr)
        ok = await _wait_for(
            lambda: 'timings saved' in str(scr.query_one('#status', Static).render()), pilot,
            tries=150)   # real prepare-only can take >10 s under load
        status = str(scr.query_one('#status', Static).render())
        assert ok, f'status: {status!r}'
        # docx: Intro chapter + 7 words; after generate: 1 chapter · 1 pages (source heading)
        assert '1 chapter · 1 pages (source heading)' in status and '7 words' in status, status


# ---- Task 16 (B4): auto language default + measured wpm when a VO is set ----

@pytest.mark.asyncio
async def test_vo_set_replaces_wpm_field_with_measured_indicator(tmp_path):
    d = mk_project(tmp_path / 'proj', vo='audio/vo.wav')
    # a saved whisper timing so the indicator can show a number
    timing = {'source': 'whisper', 'method': 'whisper', 'sections': {},
              'words': [{'id': 'w0', 'word': 'hello', 'start': 0.0, 'end': 0.4, 'confidence': 0.9},
                        {'id': 'w1', 'word': 'world', 'start': 0.4, 'end': 0.8, 'confidence': 0.9},
                        {'id': 'w2', 'word': 'again', 'start': 0.8, 'end': 1.2, 'confidence': 0.9},
                        {'id': 'w3', 'word': 'now', 'start': 1.2, 'end': 1.6, 'confidence': 0.9}]}
    align.save_timing(os.path.join(d, 'timing.json'), timing)
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await open_inputs(pilot, app, d)
        assert not scr.query('#wpm'), 'the wpm Input is replaced when a VO is set'
        ind = str(scr.query_one('#wpm-indicator', Static).render())
        assert '150 wpm' in ind, ind     # 4 words over 1.6 s
        await save(pilot, scr)           # Save must not read the wpm field
        await pilot.pause(0.3)
        pj = project_json(d)
        assert pj['wpm'] == 140 and pj['vo'] == 'audio/vo.wav', pj


@pytest.mark.asyncio
async def test_no_vo_keeps_editable_wpm_and_staleness(tmp_path):
    from test_timing_gate import mk
    d, _p = mk(tmp_path / 'p')            # no VO
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await open_inputs(pilot, app, d)
        assert scr.query('#wpm') is not None and not scr.query('#wpm-indicator')
        assert scr.query_one('#wpm', Input).value == '140'
        scr.query_one('#wpm', Input).value = '180'
        await pilot.pause(0.3)
        p = project.load(d)
        p['wpm'] = 180
        project.save(d, p)               # the change the Save action would persist
        assert not align.timing_is_fresh(d, project.load(d)), 'wpm change must stale the timings without a VO'
        assert scr.query_one('#language', Select).value == 'auto'   # new default


@pytest.mark.asyncio
async def test_clearing_vo_restores_editable_wpm_and_save_survives_empty(tmp_path):
    """Review finding: clearing the VO swaps the indicator back to an editable wpm Input;
    saving with the field emptied must not crash (int('')) nor wipe the saved wpm."""
    d = mk_project(tmp_path / 'proj', vo='audio/vo.wav', wpm=180)
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await open_inputs(pilot, app, d)
        assert not scr.query('#wpm')          # VO set -> indicator instead
        scr.query_one('#vo', Input).value = ''
        await pilot.pause(0.3)
        wpm = scr.query_one('#wpm', Input)
        assert wpm is not None and wpm.value == '180', wpm.value   # previous wpm preserved
        wpm.value = ''                        # user clears it
        await pilot.pause(0.3)
        await save(pilot, scr)
        await pilot.pause(0.3)
        pj = project_json(d)
        assert pj['vo'] is None and pj['wpm'] == 180, pj   # no crash, wpm kept
        err = str(scr.query_one('#error', Static).render())
        assert 'invalid literal' not in err, err


# ---- Task 18 (spec B4): the speech model installs itself on first launch ----

@pytest.mark.asyncio
async def test_engine_line_shows_model_states_and_retry_only_on_failure(tmp_path, monkeypatch):
    """The engine line shows the live model_state; the retry row appears only on failure;
    the old 'Install speech model' action is gone."""
    from motion_pipeline import align_whisper
    # pretend the CLI exists but no model -> downloading
    monkeypatch.setattr(align_whisper, 'find_cli', lambda: '/opt/homebrew/bin/whisper-cli')
    monkeypatch.setattr(align_whisper, 'find_engine', lambda: None)
    monkeypatch.setattr(align_whisper, 'ensure_model', lambda *a, **kw: (_ for _ in ()).throw(RuntimeError('boom')))
    d = mk_project(tmp_path / 'proj')
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await open_inputs(pilot, app, d)
        menu = scr.query_one('#actions')
        assert not any(o.id == 'model' for o in menu.options), 'old Install-model action must be gone'
        app._set_model_state('downloading 42%')
        await pilot.pause()
        assert 'downloading 42%' in str(scr.query_one('#engine-status', Static).render())
        # 0.10.0 Task 4.2: the retry row is HIDDEN (not dimmed) until the state is failed:
        assert 'retry-model' not in [o.id for o in menu.options], 'retry row hidden until failure'
        app._set_model_state('failed: boom')
        await pilot.pause()
        err_line = str(scr.query_one('#engine-status', Static).render())
        assert 'failed: boom' in err_line, err_line
        assert not menu.get_option('retry-model').disabled, 'retry row appears only on failure'
        app._set_model_state('no whisper-cli')
        await pilot.pause()
        assert 'brew install whisper-cpp' in str(scr.query_one('#engine-status', Static).render())


# ---- Task 17 (spec B4): spinner + progress bar while computing timings ----

@pytest.mark.asyncio
async def test_timings_job_shows_spinner_and_bar_then_hides_them(tmp_path):
    """While the prepare-only job runs, a LoadingIndicator + ProgressBar sit in the log area
    and advance on 'progress:' lines; on finish they hide and the log/status show the result."""
    from textual.widgets import LoadingIndicator, ProgressBar, RichLog
    d = mk_project(tmp_path / 'proj', fonts={'family': 'Montserrat'})
    from projfix import DARK

    from motion_pipeline.scheme import save_scheme
    save_scheme(os.path.join(d, 'scheme.json'), DARK)
    helper = tmp_path / 'fake_prepare.sh'
    helper.write_text(
        '#!/bin/bash\n'
        'echo "progress: 1/4 transcript"\n'
        'sleep 0.4\n'
        'echo "progress: 2/4 decode"\n'
        'sleep 0.4\n'
        'echo "progress: 3/4 align"\n'
        'sleep 0.4\n'
        f'printf \'{{"method": "estimated", "inputs": "x"}}\' > "{d}/timing.json"\n'
        f'printf \'{{"words": [{{"id": "w1"}}], "sections": [{{"name": "A"}}]}}\' > "{d}/transcript_model.json"\n'
        'echo "progress: 4/4 generate"\n'
        'exit 0\n')
    app = MenuApp(test_prepare_cmd=['bash', str(helper)])
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await open_inputs(pilot, app, d)
        await save(pilot, scr)
        bar = scr.query_one('#timing-progress', ProgressBar)
        spinner = scr.query_one('#timing-spinner', LoadingIndicator)
        saw_bar_move = False
        saw_spinner = False
        for _ in range(80):
            await pilot.pause(0.1)
            if spinner.display:
                saw_spinner = True
            if bar.display and bar.progress > 0:
                saw_bar_move = True
            if not spinner.display and saw_spinner:
                break
        assert saw_bar_move, 'progress bar never advanced while the job ran'
        assert saw_spinner, 'spinner must be visible while the job runs'
        for _ in range(40):
            await pilot.pause(0.1)
            if not spinner.display:
                break
        assert not spinner.display and not bar.display, 'spinner/bar must hide when the job ends'
        assert scr.query_one('#timing-log', RichLog).display, 'log shows the result on finish'
        status = str(scr.query_one('#status', Static).render())
        assert 'timings saved' in status, status


@pytest.mark.asyncio
@pytest.mark.parametrize('corrupt', ['{', 'foreign-key'])
async def test_corrupt_project_json_is_named_and_save_refuses(tmp_path, corrupt):
    """Task 6 (X2): a corrupt or invalid project.json must be NAMED in #error on the inputs
    screen — never shown as silent defaults — and Save must refuse (file bytes unchanged)."""
    d = mk_project(tmp_path / 'proj')
    pj = os.path.join(d, 'project.json')
    if corrupt == '{':
        open(pj, 'w').write('{')
    else:
        p = project_json(d)
        p['ai_extra'] = 1                      # a key the menu does not own
        json.dump(p, open(pj, 'w'))
    original = open(pj, 'rb').read()
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await open_inputs(pilot, app, d)
        err = str(scr.query_one('#error', Static).render())
        assert 'project.json' in err, f'error does not name project.json: {err!r}'
        await save(pilot, scr)
        await pilot.pause(0.3)
        assert open(pj, 'rb').read() == original, 'Save rewrote a corrupt project.json'


# ---- 0.9.1: found dogfooding 0.9.0 in a real tmux pty. With a voiceover set, the measured-wpm
# Static filled the whole path-row and pushed #language/#aligner off-screen at EVERY width
# (80x24: aligner x=122; 120x45: x=162) — the 0.9.0 "Whisper medium" choice was unreachable.
# Every earlier test set Select.value directly, so none looked at where the dropdowns are drawn.

@pytest.mark.asyncio
@pytest.mark.parametrize('size', [(80, 24), (120, 45)])
@pytest.mark.parametrize('vo', ['audio/vo.wav', ''])
async def test_language_and_aligner_dropdowns_are_drawn_on_screen(tmp_path, size, vo):
    d = mk_project(tmp_path / 'proj', vo=vo or None)
    app = MenuApp()
    async with app.run_test(size=size) as pilot:
        scr = await open_inputs(pilot, app, d)
        await pilot.pause(0.3)
        assert bool(scr.query('#wpm-indicator')) == bool(vo)   # the VO case really has the indicator
        for sid in ('language', 'aligner'):
            r = scr.query_one(f'#{sid}', Select).region
            assert r.width > 0 and r.x >= 0 and r.right <= size[0], (sid, tuple(r), size, vo)
            assert r.height > 0 and r.y >= 0 and r.bottom <= size[1], (sid, tuple(r), size, vo)
