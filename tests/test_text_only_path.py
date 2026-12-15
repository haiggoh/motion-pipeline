"""0.10.0 Task 8: the text-only path — a render with NO `decisions` key and NO ai_graphics/,
driven through the app's real menus, with the REAL render_cli as the job argv (a fake
hyperframes writes PNG frames; ffmpeg/ffprobe run for real)."""
import json
import os
import stat
import subprocess
import sys
import time

import pytest
from projfix import make_project
from test_render_gates import FAKE_HYPERFRAMES
from tui_probe import choose

from motion_pipeline import align, project as project_mod
from motion_pipeline.tui.app import MenuApp, RenderScreen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENV_BIN = os.path.join(ROOT, '.venv', 'bin')


def _fake_toolchain_env(monkeypatch, tmp_path):
    """The shared fake hyperframes (HF_FAKE_STRIP branch: 60 frames with a smooth background
    strip, so the chroma gate has something to measure). HF_PY is the venv python — render_cli's
    preflight puts /opt/homebrew/bin before the venv, so the fake must not call bare python3."""
    b = tmp_path / 'bin'
    b.mkdir()
    calls = tmp_path / 'hf-calls.log'
    hf = b / 'hyperframes'
    hf.write_text(FAKE_HYPERFRAMES.replace('$HF_CALLS', str(calls)).replace('python3 -', '"$HF_PY" -'))
    hf.chmod(hf.stat().st_mode | stat.S_IEXEC)
    open(calls, 'w').close()
    strip = tmp_path / 'strip.png'
    subprocess.run([sys.executable, '-c',
                    'from PIL import Image\n'
                    'img = Image.new("RGB", (1920, 80))\n'
                    'px = img.load()\n'
                    'for x in range(1920):\n'
                    '    for y in range(80):\n'
                    '        px[x, y] = (x // 8, y // 8, 128)\n'   # smooth: the chroma gate rejects steps
                    f'img.save({str(strip)!r})'], check=True)
    monkeypatch.setenv('HF_PY', sys.executable)
    monkeypatch.setenv('HF_FAKE_STRIP', str(strip))
    monkeypatch.setenv('PATH', str(b) + os.pathsep + VENV_BIN + os.pathsep + os.environ['PATH'])
    monkeypatch.setenv('MP_HYPERFRAMES', str(hf))
    monkeypatch.setenv('MP_NODE_MODULES', os.path.join(ROOT, 'node_modules'))
    return str(calls)


def _text_only_project(tmp_path):
    """Sample project with fresh timings, NO decisions key, NO ai_graphics/."""
    d = make_project(str(tmp_path / 'p'))
    tp = os.path.join(d, 'timing.json')
    doc = json.load(open(tp))
    doc['inputs'] = align.inputs_fingerprint(d, project_mod.load(d))
    json.dump(doc, open(tp, 'w'))
    p = project_mod.load(d)
    assert 'decisions' not in p and not os.path.isdir(os.path.join(d, 'ai_graphics'))
    return d


async def _wait_job(scr, pilot, timeout=180):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        await pilot.pause(0.2)
        if not getattr(scr, '_job_running', False):
            break
    status = str(scr.query_one('#status').render())
    assert 'failed' not in status.lower(), status
    assert 'exit 0' in status, status
    return status


def _masters(d):
    rd = os.path.join(d, 'renders', 'default')
    return sorted(f for f in os.listdir(rd) if f.endswith('.mov')) if os.path.isdir(rd) else []


@pytest.mark.asyncio
async def test_text_only_render_from_inputs(tmp_path, monkeypatch):
    """Inputs step's 'Render now — text animations only' -> Render -> Run: the job argv is the
    real render_cli (no injection), rc == 0, masters exist, hyperframes was called."""
    calls = _fake_toolchain_env(monkeypatch, tmp_path)
    d = _text_only_project(tmp_path)
    app = MenuApp()          # no test_render_cmd/full_render_cmd injected
    async with app.run_test(size=(100, 40)) as pilot:
        app.project_dir = d
        app.push_screen(app.SCREENS['inputs']())
        await pilot.pause()
        menu = app.screen.query_one('#actions')
        assert not menu.get_option('render-text').disabled, 'render-text needs fresh timings'
        await choose(pilot, app.screen, 'render-text')
        await pilot.pause()
        assert isinstance(app.screen, RenderScreen), type(app.screen)
        await choose(pilot, app.screen, 'run')
        await _wait_job(app.screen, pilot)
    assert _masters(d), 'text-only render produced no masters'
    assert open(calls).read().strip(), 'hyperframes never called'
    assert 'decisions' not in project_mod.load(d), 'text-only path must not need decisions'


@pytest.mark.asyncio
async def test_text_only_row_reaches_the_job_argv(tmp_path, monkeypatch):
    """2026-12-14 (0.11.3): the render screen's 'Text only' row reaches the job argv — the run
    action appends --text-only (seam test on the real run action; two-sided: unchecked adds none).
    A delivery-level render of a project WITH ai_graphics under the row is covered by
    test_stage_only_with_text_only_strips_ai_graphics + this wiring's real-render sibling below."""
    from projfix import make_project
    argv = tmp_path / 'job-argv.txt'
    monkeypatch.setenv('MP_JOB_ARGV', str(argv))
    # note: bash -c script NAME args… — the dummy '_' is $0, so appended flags land in "$@"
    cmd = ['bash', '-c', 'printf "%s\\n" "$@" > "$MP_JOB_ARGV"; exit 0', '_']
    d = make_project(str(tmp_path / 'p'))
    app = MenuApp(full_render_cmd=cmd)
    app.project_dir = d
    async with app.run_test(size=(100, 40)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        from motion_pipeline.tui.fonts_screen import CheckRow
        row = app.screen.query_one('#text-only', CheckRow)
        assert row.value, 'without graphics text-only must default to on (0.11.4)'
        row.value = True
        await choose(pilot, app.screen, 'run')
        for _ in range(40):
            await pilot.pause(0.05)
            if not getattr(app.screen, '_job_running', False):
                break
        status = str(app.screen.query_one('#status').render())
        assert 'exit 0' in status, status
    assert '--text-only' in argv.read_text(), argv.read_text()
    argv.write_text('')
    # 0.11.4: the untick half needs a project WITH graphics — without them the row is forced
    # ON (and unticking opens the no-graphics dialogue), which is the row's job, not this test's
    os.makedirs(os.path.join(d, 'ai_graphics'), exist_ok=True)
    json.dump({'graphics': [{'id': 'g', 'file': 'g.js', 'anchor': {'section': 'default'}}]},
              open(os.path.join(d, 'ai_graphics', 'manifest.json'), 'w'))
    open(os.path.join(d, 'ai_graphics', 'g.js'), 'w').write('// noop\n')
    app2 = MenuApp(full_render_cmd=cmd)
    app2.project_dir = d
    async with app2.run_test(size=(100, 40)) as pilot:
        app2.push_screen(app2.SCREENS['render']())
        await pilot.pause()
        await choose(pilot, app2.screen, 'run')
        for _ in range(40):
            await pilot.pause(0.05)
            if not getattr(app2.screen, '_job_running', False):
                break
    assert '--text-only' not in argv.read_text(), argv.read_text()


@pytest.mark.asyncio
async def test_text_only_render_from_design_all_skipped(tmp_path, monkeypatch):
    """Twin through the wizard: Skip every question, then the wizard's own 'Render now' row."""
    calls = _fake_toolchain_env(monkeypatch, tmp_path)
    d = _text_only_project(tmp_path)
    app = MenuApp()
    async with app.run_test(size=(100, 40)) as pilot:
        app.project_dir = d
        app.push_screen(app.SCREENS['design']())
        await pilot.pause()
        from motion_pipeline import decisions
        for _q in decisions.questions():                   # Skip on every page advances
            prev_title = str(app.screen.query_one('#page-title').render())
            await pilot.click('#opt-skip')
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:             # wait for the title to change
                await pilot.pause(0.05)
                if str(app.screen.query_one('#page-title').render()) != prev_title:
                    break
        title = str(app.screen.query_one('#page-title').render())
        assert title == 'Design decisions — summary', title
        await choose(pilot, app.screen, 'render-text')     # saves (all skipped) -> render step
        await pilot.pause()
        assert isinstance(app.screen, RenderScreen), type(app.screen)
        await choose(pilot, app.screen, 'run')
        await _wait_job(app.screen, pilot)
    assert _masters(d), 'text-only render from the wizard produced no masters'
    assert open(calls).read().strip(), 'hyperframes never called'
    assert project_mod.load(d).get('decisions') == {}, 'everything skipped saves an empty decisions key'


@pytest.mark.slow
@pytest.mark.real_render
def test_text_only_real_render_dogfood(tmp_path):
    """8.3: the same flow by CLI on a scratch copy of the shipped sample, with the REAL pinned
    toolchain; ffprobe the master and look at one extracted frame."""
    import shutil

    from render_env import render_env_or_skip, require_disk_or_skip
    env = render_env_or_skip()
    require_disk_or_skip()
    env['MP_PYTHON'] = sys.executable
    d = str(tmp_path / 'globe')
    shutil.copytree(os.path.join(ROOT, 'samples', 'globe'), d)
    from motion_pipeline import generate, render_cli
    assert render_cli.main(['--project', d, '--prepare-only']) == 0   # generates src/, timings
    pj = json.load(open(os.path.join(d, 'project.json')))
    pj['graphics'] = []          # the globe's script throws under the real renderer; the sample's
    json.dump(pj, open(os.path.join(d, 'project.json'), 'w'))   # own test render drops it too
    generate.generate(d)
    r = subprocess.run([sys.executable, '-m', 'motion_pipeline.render_cli', '--project', d,
                        '--mode', 'full'], capture_output=True, text=True, cwd=ROOT, env=env)
    assert r.returncode == 0, r.stderr[-800:]
    masters = _masters(d)
    assert masters, 'no masters from the real text-only render'
    master = os.path.join(d, 'renders', 'default', masters[0])
    info = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                           '-of', 'csv=p=0', master], capture_output=True, text=True)
    assert info.returncode == 0 and float(info.stdout.strip()) > 0, info.stdout
    frame = str(tmp_path / 'frame.png')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', master, '-frames:v', '1', frame], check=True)
    from PIL import Image
    assert Image.open(frame).size == (1920, 1080), Image.open(frame).size
    print(f'DOGFOOD master={master} duration={info.stdout.strip()} frame={frame}')
