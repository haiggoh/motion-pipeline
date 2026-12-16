"""0.9.0 Task W (user 2026-12-06: "add medium to the dropdown where the speech model can be
selected. it's then only downloaded if chosen by the user"). Measured on projects/test (342
lyric words): base matched 274, medium 290. Pins: the project's choice picks the model BY
NAME (find_engine used to take the newest ggml-*.bin, so one medium download would have moved
every project onto it), medium downloads only when chosen, and it is never a silent fallback."""
import os
import time

import pytest
from textual.widgets import Select

from motion_pipeline import align, align_whisper, project

TR = {'sections': [{'name': 'S'}],
      'words': [{'id': 'w0', 'text': 'hello', 'section': 'S'}, {'id': 'w1', 'text': 'world', 'section': 'S'}]}


def _models(tmp_path, monkeypatch, *names):
    mdir = tmp_path / 'models'
    mdir.mkdir(exist_ok=True)
    for i, n in enumerate(names):   # later names are NEWER on disk
        f = mdir / n
        f.write_bytes(b'x')
        os.utime(f, (time.time() + i * 10, time.time() + i * 10))
    monkeypatch.setenv('MP_MODELS_DIR', str(mdir))
    monkeypatch.delenv('MP_WHISPER_MODEL', raising=False)
    monkeypatch.setattr(align_whisper, 'find_cli', lambda: '/usr/bin/true')
    return mdir


def test_medium_pin_is_the_verified_hf_file():
    assert align_whisper.MEDIUM_NAME == 'ggml-medium.bin'
    assert align_whisper.MEDIUM_URL == 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-medium.bin'
    assert align_whisper.MEDIUM_SHA256 == '6c14d5adee5f86394037b4e4e8b59f1673b6cee10e3cf0b11bbdbee79c156208'
    assert align_whisper.MEDIUM_SIZE == 1533763059


def test_base_project_keeps_base_when_medium_is_newer(tmp_path, monkeypatch):
    mdir = _models(tmp_path, monkeypatch, 'ggml-base.bin', 'ggml-medium.bin')
    assert align_whisper.find_engine()[1] == str(mdir / 'ggml-base.bin')
    assert align_whisper.find_engine('medium')[1] == str(mdir / 'ggml-medium.bin')


def test_medium_is_only_found_by_its_own_name(tmp_path, monkeypatch):
    _models(tmp_path, monkeypatch, 'ggml-base.bin')
    assert align_whisper.find_engine('medium') is None


def test_base_still_finds_a_hand_placed_model_but_never_medium(tmp_path, monkeypatch):
    mdir = _models(tmp_path, monkeypatch, 'ggml-small.bin', 'ggml-medium.bin')
    assert align_whisper.find_engine()[1] == str(mdir / 'ggml-small.bin')
    _models(tmp_path, monkeypatch)            # nothing but medium left
    os.remove(mdir / 'ggml-small.bin')
    assert align_whisper.find_engine() is None


def test_ensure_medium_writes_and_verifies_against_the_medium_pin(tmp_path, monkeypatch):
    import hashlib
    src = tmp_path / 'src.bin'
    src.write_bytes(b'medium-bytes')
    monkeypatch.setattr(align_whisper, 'MEDIUM_SHA256', hashlib.sha256(b'medium-bytes').hexdigest())
    monkeypatch.setattr(align_whisper, 'MEDIUM_SIZE', len(b'medium-bytes'))
    out = align_whisper.ensure_model(str(tmp_path / 'm'), url='file://' + str(src), model='medium')
    assert os.path.basename(out) == 'ggml-medium.bin' and open(out, 'rb').read() == b'medium-bytes'
    assert not os.path.exists(tmp_path / 'm' / 'ggml-base.bin')
    monkeypatch.setattr(align_whisper, 'MEDIUM_SHA256', '0' * 64)
    os.remove(out)
    with pytest.raises(ValueError, match='0' * 64):
        align_whisper.ensure_model(str(tmp_path / 'm'), url='file://' + str(src), model='medium')


def test_medium_choice_is_required_never_a_silent_base_fallback(tmp_path, monkeypatch):
    _models(tmp_path, monkeypatch, 'ggml-base.bin')
    with pytest.raises(align_whisper.Missing, match='medium'):
        align.align_auto('/no/audio.wav', TR, {'aligner': 'whisper-medium'})


def test_medium_choice_transcribes_with_the_medium_model(tmp_path, monkeypatch):
    mdir = _models(tmp_path, monkeypatch, 'ggml-base.bin', 'ggml-medium.bin')
    used = []
    monkeypatch.setattr(align, 'align', lambda a, t: {'words': [{'start': 0.0, 'end': 0.5}, {'start': 0.5, 'end': 1.0}]})
    monkeypatch.setattr(align.subprocess, 'run', lambda *a, **k: type('R', (), {'returncode': 0})())
    monkeypatch.setattr(align_whisper, 'transcribe', lambda cli, model, *a, **k: used.append(model) or [])
    monkeypatch.setattr(align_whisper, 'snap', lambda rec, words, classical, model: classical)
    align.align_auto('/no/audio.wav', TR, {'aligner': 'whisper-medium'})
    assert used and set(used) == {str(mdir / 'ggml-medium.bin')}   # 0.11.7: may re-run unprompted


def test_project_accepts_whisper_medium_and_its_timing_key_differs(tmp_path):
    from projfix import make_project
    d = make_project(str(tmp_path / 'p'))
    p = project.load(d)
    p['aligner'] = 'whisper-medium'
    project.save(d, p)                         # validates
    assert project.load(d)['aligner'] == 'whisper-medium'
    q = dict(p, aligner='whisper')
    assert align.inputs_fingerprint(d, p) != align.inputs_fingerprint(d, q)


async def _save_with(tmp_path, monkeypatch, aligner, have_medium):
    from test_inputs_screen import mk_project, open_inputs, save

    from motion_pipeline.tui.app import MenuApp
    monkeypatch.setattr(align_whisper, 'find_cli', lambda: '/usr/bin/true')
    monkeypatch.setattr(align_whisper, 'find_engine',
                        lambda model='base': ('/usr/bin/true', f'/m/ggml-{model}.bin')
                        if model == 'base' or have_medium else None)
    calls = []
    monkeypatch.setattr(align_whisper, 'ensure_model',
                        lambda mdir, url=None, progress=None, model='base': calls.append(model) or mdir)
    d = mk_project(tmp_path / 'proj')
    app = MenuApp(test_prepare_cmd=['bash', '-c', 'echo TIMING-RAN'])
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await open_inputs(pilot, app, d)
        scr.query_one('#aligner', Select).value = aligner
        await pilot.pause()
        from motion_pipeline.tui.app import MediumModelScreen
        if aligner == 'whisper-medium' and isinstance(app.screen, MediumModelScreen):
            await pilot.click('#btn-install')   # 0.10.0 Task 4.2: dialog confirms the pick
        else:
            await save(pilot, scr)
        for _ in range(50):
            await pilot.pause(0.1)
            if getattr(scr, '_timing_job', None) is not None:
                break
        ran = getattr(scr, '_timing_job', None) is not None
    return calls, ran


@pytest.mark.asyncio
async def test_saving_base_never_downloads_medium(tmp_path, monkeypatch):
    calls, ran = await _save_with(tmp_path, monkeypatch, 'auto', have_medium=False)
    assert 'medium' not in calls and ran


@pytest.mark.asyncio
async def test_saving_medium_downloads_it_once_then_computes_timings(tmp_path, monkeypatch):
    calls, ran = await _save_with(tmp_path, monkeypatch, 'whisper-medium', have_medium=False)
    assert calls.count('medium') == 1 and ran, (calls, ran)


@pytest.mark.asyncio
async def test_saving_medium_when_present_does_not_download_again(tmp_path, monkeypatch):
    calls, ran = await _save_with(tmp_path, monkeypatch, 'whisper-medium', have_medium=True)
    assert 'medium' not in calls and ran


# ---- final-review fixes (GLM 5.3 review of ac675c4..b2689c6) ----

def test_prepare_only_without_medium_exits_3_with_the_named_line(tmp_path, monkeypatch, capsys):
    """Important 1: align_whisper.Missing reached main() as a traceback (exit 1); the designed
    'missing dependency:' line (exit 3) is what the step-5 log names."""
    from projfix import make_project

    from motion_pipeline import render_cli
    d = make_project(str(tmp_path / 'p'))
    os.makedirs(os.path.join(d, 'audio'), exist_ok=True)
    with open(os.path.join(d, 'audio', 'vo.wav'), 'wb') as f:
        f.write(b'RIFF')
    p = project.load(d)
    p.update(vo='audio/vo.wav', aligner='whisper-medium')
    project.save(d, p)
    _models(tmp_path, monkeypatch, 'ggml-base.bin')          # base only: medium never picked here
    rc = render_cli.main(['--project', d, '--prepare-only'])
    err = capsys.readouterr().err
    assert rc == 3, (rc, err[-400:])
    assert 'missing dependency: whisper medium speech model' in err and 'Traceback' not in err, err[-400:]


async def _pilot_medium(tmp_path, monkeypatch, fail_first):
    from test_inputs_screen import mk_project, open_inputs, save
    from tui_probe import choose

    from motion_pipeline.tui.app import MenuApp
    have = {'medium': False}
    monkeypatch.setattr(align_whisper, 'find_cli', lambda: '/usr/bin/true')
    monkeypatch.setattr(align_whisper, 'find_engine',
                        lambda model='base': ('/usr/bin/true', f'/m/ggml-{model}.bin')
                        if model == 'base' or have['medium'] else None)
    calls = []

    def ensure(mdir, url=None, progress=None, model='base'):
        calls.append(model)
        if model == 'medium' and fail_first and calls.count('medium') == 1:
            raise RuntimeError('connection reset')
        have['medium'] = have['medium'] or model == 'medium'
        return mdir
    monkeypatch.setattr(align_whisper, 'ensure_model', ensure)
    d = mk_project(tmp_path / 'proj')
    app = MenuApp(test_prepare_cmd=['bash', '-c', 'true'])
    return app, d, calls, open_inputs, save, choose


async def _until(pilot, cond, tries=50):
    for _ in range(tries):
        await pilot.pause(0.1)
        if cond():
            return True
    return False


async def _pick_medium(pilot, app, scr):
    """0.10.0 Task 4.2: picking whisper-medium with the model absent opens the install
    dialog — Install now saves + downloads; with the model present there is no dialog."""
    from test_inputs_screen import save

    from motion_pipeline.tui.app import MediumModelScreen
    scr.query_one('#aligner', Select).value = 'whisper-medium'
    await pilot.pause()
    if isinstance(app.screen, MediumModelScreen):
        await pilot.click('#btn-install')
    else:
        await save(pilot, scr)


@pytest.mark.asyncio
async def test_failed_medium_download_enables_retry_and_retry_fetches_medium(tmp_path, monkeypatch):
    """Important 2: a failed medium download left the engine line frozen at 'downloading N%', the
    retry row disabled, and retry re-checked BASE. Now: failed state, retry enabled, retry
    re-requests medium and then computes timings."""
    from textual.widgets import Static
    app, d, calls, open_inputs, save, choose = await _pilot_medium(tmp_path, monkeypatch, fail_first=True)
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await open_inputs(pilot, app, d)
        await _pick_medium(pilot, app, scr)
        assert await _until(pilot, lambda: app.model_state.startswith('failed:')), app.model_state
        assert 'medium' in app.model_state
        assert 'failed:' in str(scr.query_one('#engine-status', Static).render())
        assert not scr.query_one('#actions').get_option('retry-model').disabled
        assert getattr(scr, '_timing_job', None) is None, 'no timings after a failed download'
        await choose(pilot, scr, 'retry-model')
        assert await _until(pilot, lambda: getattr(scr, '_timing_job', None) is not None), calls
    assert calls == ['medium', 'medium'], calls


@pytest.mark.asyncio
async def test_engine_line_names_medium_for_a_medium_project(tmp_path, monkeypatch):
    """Minor 3, re-graded Important: the line a user checks after the medium download said
    'ggml-base.bin (found)'."""
    from textual.widgets import Static
    app, d, calls, open_inputs, save, choose = await _pilot_medium(tmp_path, monkeypatch, fail_first=False)
    async with app.run_test(size=(100, 40)) as pilot:
        scr = await open_inputs(pilot, app, d)
        await _pick_medium(pilot, app, scr)
        assert await _until(pilot, lambda: getattr(scr, '_timing_job', None) is not None), calls
        app._set_model_state('ready')
        await pilot.pause()
        line = str(scr.query_one('#engine-status', Static).render())
        assert 'ggml-medium.bin' in line and 'ggml-base.bin' not in line, line
