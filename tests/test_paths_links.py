"""Feature tests 2026-11-09: custom in/out paths, clickable output link, inline test image."""
import json
import os
import subprocess

import pytest
from textual.widgets import Input, Static

from motion_pipeline.tui.app import MenuApp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_render_scene_accepts_custom_out():
    r = subprocess.run(['bash', os.path.join(ROOT, 'tools', 'render_scene.sh'), '--help'],
                       capture_output=True, text=True)
    assert '--out DIR' in r.stdout
    # dry-run with a custom --out names it in the plan
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, 'p')
        os.makedirs(os.path.join(p, 'src'))
        open(os.path.join(p, 'project.json'), 'w').write(json.dumps(
            {'name': 'p', 'aspect': '16:9', 'resolution': [1920, 1080], 'fps': 60,
             'variants': ['default'], 'zones': [], 'fonts': {}, 'transcript': 't', 'vo': None}))
        open(os.path.join(p, 'src', 'scene_A.html'), 'w').write('<html></html>')
        # Task 12: render_scene reads the scene list from src/scenes.json
        open(os.path.join(p, 'src', 'scenes.json'), 'w').write(json.dumps(
            [{'index': 0, 'name': 'A', 'slug': 'a', 'start': 0.0, 'end': 1.0, 'file': 'scene_A.html'}]))
        out = os.path.join(td, 'custom-out')
        r = subprocess.run(['bash', os.path.join(ROOT, 'tools', 'render_scene.sh'),
                            '--project', p, '--variant', 'default', '--mode', 'test',
                            '--out', out, '--dry-run'], capture_output=True, text=True)
        assert r.returncode == 0 and out in r.stdout, r.stdout + r.stderr


@pytest.mark.asyncio
async def test_render_screen_has_outdir_link_and_open_button(tmp_path, monkeypatch):
    app = MenuApp()
    async with app.run_test() as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        screen = app.screen
        outdir = screen.query_one('#outdir', Input)
        assert outdir.placeholder  # custom output path field present
        assert screen.query_one('#actions').get_option('open').disabled  # enabled after a render
        assert screen.query_one('#link', Static)
        # simulate a finished render into a custom dir
        custom = tmp_path / 'my-renders'
        custom.mkdir()
        outdir.value = str(custom)
        screen.on_render_done(0)
        await pilot.pause()
        assert str(custom) in str(screen.query_one('#link', Static).content)  # path visible
        assert screen.link_url == f'file://{custom}'  # OSC-8 hyperlink target
        assert not screen.query_one('#actions').get_option('open').disabled


@pytest.mark.asyncio
async def test_bgtest_finished_render_shows_link_and_reveals_in_finder(tmp_path, monkeypatch):
    """0.9.1 Task 11 changed the finished-test-render surface: the output link stays, the master
    is revealed in Finder, and the inline #image preview stays empty (the frame file on disk is
    kept for the zones overlay)."""
    import motion_pipeline.tui.app as app_mod
    revealed = []
    monkeypatch.setattr(app_mod, '_reveal_in_finder', lambda p: revealed.append(p), raising=False)
    app = MenuApp()
    async with app.run_test() as pilot:
        app.push_screen(app.SCREENS['bgtest']())
        await pilot.pause()
        screen = app.screen
        assert screen.query_one('#outdir', Input)
        assert screen.query_one('#image', Static)
        # fixture: a tiny master + let on_render_done extract its last frame
        out = tmp_path / 'out'
        out.mkdir()
        screen.query_one('#outdir', Input).value = str(out)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
                        'color=c=blue:s=320x180:d=1:r=30', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                        str(out / 'scene_Test.mp4')], check=True)
        screen.on_render_done(0)
        await pilot.pause()
        img = str(screen.query_one('#image', Static).render())
        link = str(screen.query_one('#link', Static).content)
        url = screen.link_url
    assert img == '', 'inline image preview must stay empty (0.9.1 Task 11)'
    assert revealed == [str(out / 'scene_Test.mp4')], revealed
    assert os.path.isfile(out / '_test_frame.png'), 'zones overlay still needs the frame file'
    assert str(out) in link
    assert url == f'file://{out}'


def test_jobs_on_finish_fires(tmp_path):
    import asyncio

    from textual.widgets import RichLog

    from motion_pipeline.tui.app import MenuApp
    from motion_pipeline.tui.jobs import run_command

    async def go():
        app = MenuApp()
        async with app.run_test() as pilot:
            app.push_screen(app.SCREENS['render']())
            await pilot.pause()
            log = app.screen.query_one('#log', RichLog)
            got = []
            run_command(app, ['bash', '-c', 'echo hi; exit 3'], log,
                        on_finish=lambda rc: got.append(rc))
            await pilot.pause()
            for _ in range(100):
                await pilot.pause(0.05)  # real time for the worker thread to finish
                if got:
                    break
            assert got == [3], got
    asyncio.run(go())


@pytest.mark.asyncio
async def test_bgtest_preview_shows_the_last_frame_not_frame_0(tmp_path, monkeypatch):
    """0.8.14 (user: 'all background test renders only ever showed me a single black frame'):
    the preview took frame 0, which is empty before the text/card fade in. It must show the
    test clip's LAST frame. Fixture: black for 0.5 s, then white."""
    from PIL import Image

    import motion_pipeline.tui.app as app_mod
    # 0.9.3: a finished test render reveals the master in Finder — never a real window from a test
    monkeypatch.setattr(app_mod, '_reveal_in_finder', lambda p: None)
    app = MenuApp()
    async with app.run_test() as pilot:
        app.push_screen(app.SCREENS['bgtest']())
        await pilot.pause()
        screen = app.screen
        out = tmp_path / 'out'
        out.mkdir()
        screen.query_one('#outdir', Input).value = str(out)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=black:s=320x180:d=0.5:r=30',
                        '-f', 'lavfi', '-i', 'color=c=white:s=320x180:d=0.5:r=30',
                        '-filter_complex', '[0][1]concat=n=2:v=1', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                        str(out / 'scene_Test.mp4')], check=True)
        screen.on_render_done(0)
        await pilot.pause()
    px = Image.open(out / '_test_frame.png').convert('L').getpixel((160, 90))
    assert px > 200, px          # white = the last frame; frame 0 would be ~16


@pytest.mark.asyncio
async def test_bgtest_reveals_master_in_finder_not_inline_image(tmp_path, monkeypatch):
    """0.9.1 Task 11 (user: the inline preview is too blurry to judge the background): on a
    successful test render the master is revealed in Finder (open -R) and #image stays empty.
    The extracted _test_frame.png still lands on disk — the zones-screen overlay globs for it."""
    import motion_pipeline.tui.app as app_mod
    calls = []
    # raising=False: on the old code the helper does not exist and is never called -> calls stays
    # empty, which is exactly the RED this test needs
    monkeypatch.setattr(app_mod, '_reveal_in_finder', lambda p: calls.append(p), raising=False)
    app = MenuApp()
    async with app.run_test() as pilot:
        app.push_screen(app.SCREENS['bgtest']())
        await pilot.pause()
        screen = app.screen
        out = tmp_path / 'out'
        out.mkdir()
        screen.query_one('#outdir', Input).value = str(out)
        (out / 'scene_00_test.mov').write_bytes(b'fake')
        screen.on_render_done(0)
        await pilot.pause(0.3)
        img_text = str(screen.query_one('#image', Static).render())
    assert calls == [str(out / 'scene_00_test.mov')], calls
    assert img_text == '', 'inline preview must stay empty'


@pytest.mark.asyncio
async def test_bgtest_reveal_failure_does_not_crash_the_screen(tmp_path, monkeypatch):
    """M2 QC finding: _reveal_in_finder must not let a missing 'open' (non-macOS/headless)
    crash the Textual event loop; the finished render is still reported."""
    real_popen = subprocess.Popen

    def boom(cmd, **kw):
        if cmd and cmd[0] == 'open':      # only the Finder reveal fails; ffmpeg etc. still run
            raise FileNotFoundError(2, 'No such file or directory', 'open')
        return real_popen(cmd, **kw)

    monkeypatch.setattr(subprocess, 'Popen', boom)
    app = MenuApp()
    async with app.run_test() as pilot:
        app.push_screen(app.SCREENS['bgtest']())
        await pilot.pause()
        screen = app.screen
        out = tmp_path / 'out'
        out.mkdir()
        screen.query_one('#outdir', Input).value = str(out)
        (out / 'scene_00_test.mov').write_bytes(b'fake')
        screen.on_render_done(0)          # must not raise
        await pilot.pause(0.3)
        status = str(screen.query_one('#status', Static).render())
    assert 'done (exit 0)' in status, status
