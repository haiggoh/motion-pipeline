"""0.9.6 Task 3: the fonts list fills while the cold scan runs (streaming on_faces)."""
import os
import threading

import pytest
from textual.widgets import ListView, Static

from motion_pipeline import font_index, project
from motion_pipeline.font_index import BUNDLED_DIR
from motion_pipeline.tui.app import MenuApp
from motion_pipeline.tui.fonts_screen import FontsScreen

HELV = '/System/Library/Fonts/Helvetica.ttc'
_REAL_SCAN = font_index.scan  # captured before any monkeypatch


def test_scan_reports_faces_as_it_goes(tmp_path):
    """Real scan: on_faces receives each file's faces in scan order, bundled first even when
    a client dir is listed first; the stream equals the return value face for face."""
    batches = []
    import glob
    import shutil
    client = tmp_path / 'client'
    client.mkdir()
    bundled_ttf = glob.glob(os.path.join(BUNDLED_DIR, '**', '*.tt*'), recursive=True)[0]
    shutil.copy(bundled_ttf, client / 'ClientX.ttf')   # a client font on EVERY OS (no /System symlink)
    ret = _REAL_SCAN(dirs=[str(client), BUNDLED_DIR], cache_path=str(tmp_path / 'c.json'),
                     on_faces=batches.append)
    assert ret, 'positive control: the scan must find faces'
    assert batches, 'on_faces must be called at least once'
    flat = [f for b in batches for f in b]
    assert flat == ret, 'the on_faces stream must equal the return value, in order'
    assert all(f['bundled'] for f in batches[0]), 'bundled faces must stream first'


def _app(tmp_path):
    project.save(str(tmp_path), project.default_project('demo'))
    app = MenuApp()
    app.project_dir = str(tmp_path)
    return app


async def _wait_rows(pilot, scr, n=1, timeout=10.0):
    for _ in range(int(timeout / 0.05)):
        await pilot.pause(0.05)
        if len(scr.query('#fonts ListItem')) >= n:
            return
    raise AssertionError(f'rows never reached {n}')


async def _wait_scan_done(pilot, scr, timeout=10.0):
    for _ in range(int(timeout / 0.05)):
        await pilot.pause(0.05)
        if not scr.query_one('#scan-status', Static).display:
            return
    raise AssertionError('font scan never finished')


@pytest.mark.asyncio
async def test_fonts_list_has_rows_while_scanning(tmp_path, monkeypatch):
    """Pilot: a fake scan streams 2 bundled faces then blocks — rows exist AND the status
    still says scanning; after release the final list holds every family of the full set."""
    gate = threading.Event()
    full = _REAL_SCAN(dirs=[BUNDLED_DIR], cache_path=str(tmp_path / 'warm.json'))
    first = full[:2]
    assert first, 'positive control: the bundled set is non-empty'

    def fake(dirs=None, cache_path=None, progress=None, on_faces=None):
        if on_faces is not None:
            on_faces(first)
        gate.wait(15)
        return full

    monkeypatch.setattr(font_index, 'scan', fake)
    app = _app(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(FontsScreen())
        await pilot.pause()
        scr = app.screen
        await _wait_rows(pilot, scr, 1)
        assert len(scr.query('#fonts ListItem')) >= 1, 'no rows while the scan is blocked'
        status = str(scr.query_one('#scan-status', Static).render())
        assert 'scanning' in status, status
        gate.set()
        await _wait_scan_done(pilot, scr)
        await pilot.pause(0.2)
        want = len({f['family'] for f in full if not f['family'].startswith('.')})
        got = len(scr.query('#fonts ListItem'))
        assert got == want, (got, want)
        # the final list equals the non-streamed list: same families, same (bundled-first) order
        fams = sorted({f['family'] for f in full if not f['family'].startswith('.')},
                      key=lambda fam: (not any(f['bundled'] for f in full if f['family'] == fam), fam))
        assert [f for f, _ in scr._shown] == fams, (scr._shown, fams)


@pytest.mark.asyncio
async def test_streaming_keeps_the_highlighted_row(tmp_path, monkeypatch):
    """Review Focus 2: select a row mid-scan; streaming more rows and the final rebuild both
    keep the highlight on that family."""
    gate = threading.Event()
    full = _REAL_SCAN(dirs=[BUNDLED_DIR], cache_path=str(tmp_path / 'warm.json'))
    first, rest = full[:2], full[2:]

    def fake(dirs=None, cache_path=None, progress=None, on_faces=None):
        if on_faces is not None:
            on_faces(first)
        gate.wait(15)
        if on_faces is not None and rest:
            on_faces(rest)
        return full

    monkeypatch.setattr(font_index, 'scan', fake)
    app = _app(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(FontsScreen())
        await pilot.pause()
        scr = app.screen
        await _wait_rows(pilot, scr, 1)
        lv = scr.query_one('#fonts', ListView)
        target = scr._shown[0][0]
        lv.index = 0
        scr._selected = target
        await pilot.pause(0.3)
        gate.set()
        await _wait_scan_done(pilot, scr)
        await pilot.pause(0.3)
        assert lv.index is not None, 'highlight lost'
        assert scr._shown[lv.index][0] == target, (lv.index, target, scr._shown)
