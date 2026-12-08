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
