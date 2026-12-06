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
    assert used == [str(mdir / 'ggml-medium.bin')]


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
