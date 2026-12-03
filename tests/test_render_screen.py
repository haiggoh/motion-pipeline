"""Task 5 (plan 2026-11-16): render screens — one job at a time, honest status, wrapped log,
right open-target. Uses MenuApp(test_render_cmd=[...]) fakes; no real render runs."""
import os

import pytest
from textual.widgets import RichLog, Static
from tui_probe import choose

from motion_pipeline import project
from motion_pipeline.tui.app import MenuApp


def mk(d, variants=('default',)):
    d = str(d)
    p = project.default_project('demo')
    p['variants'] = list(variants)
    project.save(d, p)
    return d


def log_text(log):
    """RichLog.lines holds rich Strip objects — get their plain text."""
    return [x.text if hasattr(x, 'text') else str(x) for x in log.lines]


@pytest.mark.asyncio
async def test_run_disabled_while_running(tmp_path):
    d = mk(tmp_path / 'proj')
    app = MenuApp(test_render_cmd=['bash', '-c', 'sleep 5'])
    app.project_dir = d
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['bgtest']())
        await pilot.pause()
        scr = app.screen
        menu = scr.query_one('#actions')
        assert not menu.get_option('run').disabled
        assert menu.get_option('cancel').disabled
        await choose(pilot, scr, 'run')
        await pilot.pause(0.3)
        assert menu.get_option('run').disabled and not menu.get_option('cancel').disabled
        w1 = scr.worker
        menu.focus()
        await pilot.press('1')  # second Run press while running: must start nothing
        await pilot.pause(0.3)
        assert scr.worker is w1, 'a second run replaced the running job'
        await choose(pilot, scr, 'cancel')
        await pilot.pause(0.5)
        assert not menu.get_option('run').disabled and menu.get_option('cancel').disabled


@pytest.mark.asyncio
async def test_failed_job_says_failed(tmp_path):
    d = mk(tmp_path / 'proj')
    app = MenuApp(test_render_cmd=['bash', '-c', 'echo boom; exit 3'])
    app.project_dir = d
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['bgtest']())
        await pilot.pause()
        scr = app.screen
        await choose(pilot, scr, 'run')
        lines = []
        for _ in range(100):  # poll with real time — under -n auto the worker thread may be slow
            await pilot.pause(0.05)
            lines = log_text(scr.query_one('#log', RichLog))
            if lines and 'exit' in lines[-1]:
                break
        assert lines and lines[-1] == 'failed (exit 3)', lines[-3:]
        # the log line and the status update are two separate UI callbacks (log write, then
        # on_finish): under load (0.8.15 ship gate, load average ~10) the status still said
        # 'running…' a moment after the log line — wait for the status itself
        status = ''
        for _ in range(100):
            status = str(scr.query_one('#status', Static).render())
            if 'failed (exit 3)' in status:
                break
            await pilot.pause(0.05)
        assert 'failed (exit 3)' in status, status
        assert not scr.query_one('#actions').get_option('run').disabled


@pytest.mark.asyncio
async def test_long_log_line_wraps(tmp_path):
    d = mk(tmp_path / 'proj')
    line = 'x' * 200
    app = MenuApp(test_render_cmd=['bash', '-c', f'echo {line}; exit 0'])
    app.project_dir = d
    async with app.run_test(size=(80, 30)) as pilot:
        app.push_screen(app.SCREENS['bgtest']())
        await pilot.pause()
        scr = app.screen
        await choose(pilot, scr, 'run')
        log = scr.query_one('#log', RichLog)
        for _ in range(100):
            await pilot.pause(0.05)
            if line in ''.join(log_text(log)):
                break
        assert log.wrap is True and log.markup is False
        assert log.max_scroll_x == 0, 'wrapped log must not scroll horizontally'
        content = ''.join(log_text(log))
        assert line in content  # all 200 chars present, wrapped not clipped


@pytest.mark.asyncio
async def test_setup_row_appears_on_missing_hyperframes(tmp_path):
    """A render log ending in 'missing dependency: hyperframes …' enables the setup row."""
    d = mk(tmp_path / 'proj')
    app = MenuApp(test_render_cmd=['bash', '-c',
                                   'echo "missing dependency: hyperframes — run: motion-pipeline --setup-render" >&2; exit 3'])
    app.project_dir = d
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['bgtest']())
        await pilot.pause()
        scr = app.screen
        menu = scr.query_one('#actions')
        assert menu.get_option('setup').disabled  # nothing logged yet
        await choose(pilot, scr, 'run')
        for _ in range(100):
            await pilot.pause(0.05)
            if not menu.get_option('setup').disabled:
                break
        assert not menu.get_option('setup').disabled, 'setup row must enable on missing hyperframes'
        # the setup row is enabled by a 0.5 s log-watching timer, the status by on_finish — two
        # independent callbacks (same race as test_failed_job_says_failed): wait for the status
        status = ''
        for _ in range(100):
            status = str(scr.query_one('#status', Static).render())
            if 'failed (exit 3)' in status:
                break
            await pilot.pause(0.05)
        assert 'failed (exit 3)' in status, status


class _DummyPopen:
    pass


async def _wait_job_done(pilot, scr, timeout=20.0):
    """Wait for the job's own 'done/failed (exit N)' status — a fixed pause(1.5) raced the
    job under -n 12 gate load (2026-12-02: the Reveal-XML action still disabled)."""
    for _ in range(int(timeout / 0.05)):
        if '(exit ' in str(scr.query_one('#status').render()):
            await pilot.pause()            # let the done-handler's menu updates land
            return
        await pilot.pause(0.05)
    raise AssertionError(f'job never finished: {scr.query_one("#status").render()}')


def _patch_open_only(monkeypatch, opened):
    """Record `open <dir>` calls; delegate everything else (the render job's Popen) to the real one."""
    import subprocess
    real_popen = subprocess.Popen

    def fake(*a, **k):
        if a and a[0] and a[0][0] == 'open':
            opened.append(a[0])
            return _DummyPopen()
        return real_popen(*a, **k)

    monkeypatch.setattr('subprocess.Popen', fake)


@pytest.mark.asyncio
async def test_full_render_open_targets_renders_root_or_variant(tmp_path, monkeypatch):
    opened = []
    _patch_open_only(monkeypatch, opened)
    # multiple variants -> the renders ROOT
    d = mk(tmp_path / 'proj', variants=('a', 'b'))
    app = MenuApp(full_render_cmd=['bash', '-c', 'exit 0'])
    app.project_dir = d
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        scr = app.screen
        await choose(pilot, scr, 'run')
        await _wait_job_done(pilot, scr)
        await choose(pilot, scr, 'open')
        await pilot.pause()
        assert opened and opened[0] == ['open', os.path.join(d, 'renders')], opened
    # single variant -> renders/<variant>
    opened.clear()
    d2 = mk(tmp_path / 'proj2', variants=('solo',))
    app2 = MenuApp(full_render_cmd=['bash', '-c', 'exit 0'])
    app2.project_dir = d2
    async with app2.run_test(size=(100, 30)) as pilot:
        app2.push_screen(app2.SCREENS['render']())
        await pilot.pause()
        scr = app2.screen
        await choose(pilot, scr, 'run')
        await _wait_job_done(pilot, scr)
        await choose(pilot, scr, 'open')
        await pilot.pause()
        assert opened and opened[0] == ['open', os.path.join(d2, 'renders', 'solo')], opened


# ---- 0.8.13: export-choice overlay + delete-test-renders prompt (plan …-export-versioning.md) ----

def _legacy_masters(d, variant='default', fingerprint=None):
    import json
    out = os.path.join(d, 'renders', variant)
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, 'scene_00_a.mov'), 'wb').write(b'x')
    info = {'rev': variant}
    if fingerprint is not None:
        info['fingerprint'] = fingerprint
    with open(os.path.join(out, 'render_info.json'), 'w') as f:
        json.dump(info, f)
    return out


def _overlay_text(screen):
    return ' '.join(str(s.render()) for s in screen.query(Static))


def _capture_starts(monkeypatch):
    import motion_pipeline.tui.app as appmod
    started = []
    real = appmod.run_command

    def fake(app, cmd, log, on_finish=None, **kw):
        started.append(list(cmd))
        return real(app, cmd, log, on_finish=on_finish, **kw)

    monkeypatch.setattr(appmod, 'run_command', fake)
    return started


@pytest.mark.asyncio
async def test_changed_export_opens_overlay_with_labels(tmp_path):
    from motion_pipeline.tui.app import ExportChoiceScreen
    d = mk(tmp_path / 'proj')
    _legacy_masters(d)
    app = MenuApp(full_render_cmd=['bash', '-c', 'exit 0'])
    app.project_dir = d
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        await choose(pilot, app.screen, 'run')
        await pilot.pause(0.4)
        assert isinstance(app.screen, ExportChoiceScreen), type(app.screen)
        text = _overlay_text(app.screen)
        assert 'rendered before 0.8.13' in text and 'default_v1' in text, text
        assert 're-link it in Premiere' in text, text   # the broken-NLE-links warning is shown


@pytest.mark.asyncio
async def test_overlay_dims_screen_behind(tmp_path):
    from motion_pipeline.tui.app import ExportChoiceScreen
    d = mk(tmp_path / 'proj')
    _legacy_masters(d)
    app = MenuApp(full_render_cmd=['bash', '-c', 'exit 0'])
    app.project_dir = d
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        scr = app.screen
        undimmed = scr.query_one('.title').styles.color
        await choose(pilot, scr, 'run')
        await pilot.pause(0.4)
        assert isinstance(app.screen, ExportChoiceScreen)
        assert scr.has_class('dimmed')
        assert scr.query_one('.title').styles.color != undimmed   # computed style changed


@pytest.mark.asyncio
async def test_keep_both_runs_with_flag(tmp_path, monkeypatch):
    from motion_pipeline.tui.app import ExportChoiceScreen
    d = mk(tmp_path / 'proj')
    _legacy_masters(d)
    started = _capture_starts(monkeypatch)
    app = MenuApp(full_render_cmd=['bash', '-c', 'exit 0'])
    app.project_dir = d
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        await choose(pilot, app.screen, 'run')
        await pilot.pause(0.4)
        modal = app.screen
        assert isinstance(modal, ExportChoiceScreen) and not started
        keep = next(b for b in modal.query('Button') if 'Keep both' in str(b.label))
        keep.press()
        await pilot.pause(0.4)
        assert started and started[0][-1] == '--keep-both', started


@pytest.mark.asyncio
async def test_cancel_starts_nothing(tmp_path, monkeypatch):
    from motion_pipeline.tui.app import ExportChoiceScreen, RenderScreen
    d = mk(tmp_path / 'proj')
    _legacy_masters(d)
    started = _capture_starts(monkeypatch)
    app = MenuApp(full_render_cmd=['bash', '-c', 'exit 0'])
    app.project_dir = d
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        await choose(pilot, app.screen, 'run')
        await pilot.pause(0.4)
        modal = app.screen
        assert isinstance(modal, ExportChoiceScreen)
        cancel = next(b for b in modal.query('Button') if str(b.label) == 'Cancel')
        cancel.press()
        await pilot.pause(0.4)
        assert not started
        assert isinstance(app.screen, RenderScreen)


@pytest.mark.asyncio
async def test_unchanged_export_no_overlay(tmp_path, monkeypatch):
    from motion_pipeline import exports
    from motion_pipeline.tui.app import ExportChoiceScreen
    d = mk(tmp_path / 'proj')
    _legacy_masters(d, fingerprint=exports.fingerprint(d))
    started = _capture_starts(monkeypatch)
    app = MenuApp(full_render_cmd=['bash', '-c', 'exit 0'])
    app.project_dir = d
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        await choose(pilot, app.screen, 'run')
        await pilot.pause(0.4)
        assert not isinstance(app.screen, ExportChoiceScreen)
        assert started and '--keep-both' not in started[0] and '--overwrite' not in started[0]


def test_no_start_fresh_action():
    from motion_pipeline.tui.app import RenderScreen
    assert all(a != 'fresh' for a, _ in RenderScreen.ACTIONS)


async def _wait_delete_prompt(pilot, app):
    """Wait until the delete prompt is MOUNTED (buttons present, focus applied) — `app.screen`
    is already a TestRendersScreen right after push_screen, before its compose has run; the
    old isinstance-only wait raced that (flaky on main too, 1 in 4 serial runs, 2026-12-02)."""
    from motion_pipeline.tui.app import TestRendersScreen
    for _ in range(100):
        await pilot.pause(0.05)
        if isinstance(app.screen, TestRendersScreen) and app.screen.query('Button') and app.focused:
            return


async def _button(pilot, screen, label, timeout=10.0):
    """0.8.15: wait for the modal's button to MOUNT — under load (load average ~10) the screen is
    already pushed while its buttons are not composed yet, and next(...) raised StopIteration."""
    for _ in range(int(timeout / 0.05)):
        hit = [b for b in screen.query('Button') if str(b.label) == label]
        if hit:
            return hit[0]
        await pilot.pause(0.05)
    raise AssertionError(f'no {label!r} button on {type(screen).__name__} after {timeout}s')


@pytest.mark.asyncio
async def test_delete_prompt_after_test_render(tmp_path):
    from motion_pipeline.tui.app import TestRendersScreen
    d = mk(tmp_path / 'proj')
    tr = os.path.join(d, 'scratch', 'test-render', 'default')
    os.makedirs(tr)
    open(os.path.join(tr, 'a.mov'), 'wb').write(b'x' * 100)
    app = MenuApp(test_render_cmd=['bash', '-c', 'exit 0'])
    app.project_dir = d
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['bgtest']())
        await pilot.pause()
        await choose(pilot, app.screen, 'run')
        await _wait_delete_prompt(pilot, app)
        assert isinstance(app.screen, TestRendersScreen), type(app.screen)
        text = _overlay_text(app.screen)
        assert '100' in text, text   # the size is shown
        delete = await _button(pilot, app.screen, 'Delete')
        delete.press()
        await pilot.pause(0.4)
        assert not os.path.exists(tr), 'Delete removes the listed test-render dirs'


@pytest.mark.asyncio
async def test_keep_leaves_test_renders(tmp_path):
    from motion_pipeline.tui.app import TestRendersScreen
    d = mk(tmp_path / 'proj')
    tr = os.path.join(d, 'scratch', 'test-render', 'default')
    os.makedirs(tr)
    open(os.path.join(tr, 'a.mov'), 'wb').write(b'x')
    app = MenuApp(test_render_cmd=['bash', '-c', 'exit 0'])
    app.project_dir = d
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['bgtest']())
        await pilot.pause()
        await choose(pilot, app.screen, 'run')
        await _wait_delete_prompt(pilot, app)
        assert isinstance(app.screen, TestRendersScreen)
        keep = await _button(pilot, app.screen, 'Keep')
        keep.press()
        await pilot.pause(0.4)
        assert os.path.isdir(tr), 'Keep leaves the test renders in place'


@pytest.mark.asyncio
async def test_keep_both_label_names_the_real_new_folder(tmp_path):
    """0.8.14: an unversioned legacy export is renamed to _v1, so the NEW export is _v2 —
    the button said '→ default_v1' while exports.keep_both returned '_v2'."""
    from textual.widgets import Button
    from motion_pipeline import exports
    from motion_pipeline.tui.app import ExportChoiceScreen
    d = mk(tmp_path / 'proj')
    _legacy_masters(d)
    app = MenuApp(full_render_cmd=['bash', '-c', 'exit 0'])
    app.project_dir = d
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        await choose(pilot, app.screen, 'run')
        await pilot.pause(0.4)
        assert isinstance(app.screen, ExportChoiceScreen)
        label = str(app.screen.query_one('#btn-keep', Button).label)
    _new_dir, suffix = exports.keep_both(d, 'default')
    assert label.endswith(f'default{suffix})'), (label, suffix)
    assert suffix == '_v2'


@pytest.mark.asyncio
async def test_dimmed_screen_dims_highlighted_row_and_bold(tmp_path):
    """0.8.14 (user: 'dim the text menu behind it even more'): with the overlay up, the
    highlighted menu row and bold title of the screen BELOW lose their colour and weight."""
    from motion_pipeline.tui.app import ExportChoiceScreen
    from motion_pipeline.tui.base import ActionMenu
    d = mk(tmp_path / 'proj')
    _legacy_masters(d)
    app = MenuApp(full_render_cmd=['bash', '-c', 'exit 0'])
    app.project_dir = d
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        scr = app.screen
        menu = scr.query_one('#actions', ActionMenu)
        hl_before = menu.get_component_rich_style('option-list--option-highlighted')
        await choose(pilot, scr, 'run')
        await pilot.pause(0.4)
        assert isinstance(app.screen, ExportChoiceScreen)
        hl = menu.get_component_rich_style('option-list--option-highlighted')
        title = scr.query_one('.title').rich_style
        plain = scr.query_one('#log').rich_style if scr.query('#log') else title
    assert hl.color != hl_before.color, (hl, hl_before)      # no longer the bright-blue highlight
    assert hl.color == plain.color, (hl, plain)              # same grey as the rest of the screen
    assert not hl.bold and not title.bold, (hl, title)
    assert hl.dim and title.dim


# ---- 0.8.16: keyboard in the overlays + Reveal Premiere XML (user 2026-12-02) ----

@pytest.mark.asyncio
async def test_export_choice_focuses_keep_both_and_arrows_move(tmp_path, monkeypatch):
    """User: 'couldn't switch between dialog options via keyboard arrows, only mouse' and
    'keep both should be default': Keep both has focus on open, ←/→ move, Enter picks."""
    from motion_pipeline.tui.app import ExportChoiceScreen
    d = mk(tmp_path / 'proj')
    _legacy_masters(d)
    started = _capture_starts(monkeypatch)
    app = MenuApp(full_render_cmd=['bash', '-c', 'exit 0'])
    app.project_dir = d
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        await choose(pilot, app.screen, 'run')
        await pilot.pause(0.4)
        assert isinstance(app.screen, ExportChoiceScreen)
        assert app.focused is not None and app.focused.id == 'btn-keep', app.focused
        await pilot.press('left')
        assert app.focused.id == 'btn-overwrite'
        await pilot.press('right', 'right')
        assert app.focused.id == 'btn-cancel'
        await pilot.press('left')
        assert app.focused.id == 'btn-keep'
        assert not started
        await pilot.press('enter')
        await pilot.pause(0.4)
        assert started and started[0][-1] == '--keep-both', started


@pytest.mark.asyncio
async def test_delete_prompt_defaults_to_keep_and_arrows_move(tmp_path):
    from motion_pipeline.tui.app import TestRendersScreen
    d = mk(tmp_path / 'proj')
    tr = os.path.join(d, 'scratch', 'test-render', 'default')
    os.makedirs(tr)
    open(os.path.join(tr, 'a.mov'), 'wb').write(b'x')
    app = MenuApp(test_render_cmd=['bash', '-c', 'exit 0'])
    app.project_dir = d
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['bgtest']())
        await pilot.pause()
        await choose(pilot, app.screen, 'run')
        await _wait_delete_prompt(pilot, app)
        assert isinstance(app.screen, TestRendersScreen)
        assert app.focused is not None and app.focused.id == 'btn-keep', app.focused
        await pilot.press('left')
        assert app.focused.id == 'btn-delete'
        await pilot.press('right')
        assert app.focused.id == 'btn-keep'
        await pilot.press('enter')
        await pilot.pause(0.4)
        assert os.path.isdir(tr), 'Enter on the default (Keep) deletes nothing'


def _fake_render_writing(*xmls):
    return ['bash', '-c', ' && '.join(f'mkdir -p "{os.path.dirname(x)}" && touch "{x}"' for x in xmls)]


@pytest.mark.asyncio
async def test_reveal_premiere_xml_after_render(tmp_path, monkeypatch):
    """User: 'there should be a menu option that reveals the premiere xml in finder after
    rendering' — disabled until a render finished, then `open -R` selects the XML."""
    opened = []
    _patch_open_only(monkeypatch, opened)
    d = mk(tmp_path / 'proj')
    xml = os.path.join(d, 'renders', 'default', 'default_sequence.xml')
    app = MenuApp(full_render_cmd=_fake_render_writing(xml))
    app.project_dir = d
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        scr = app.screen
        menu = scr.query_one('#actions')
        assert menu.get_option('xml').disabled, 'nothing to reveal before a render'
        await choose(pilot, scr, 'run')
        await _wait_job_done(pilot, scr)
        assert not menu.get_option('xml').disabled
        await choose(pilot, scr, 'xml')
        await pilot.pause()
    assert opened == [['open', '-R', xml]], opened


@pytest.mark.asyncio
async def test_reveal_premiere_xml_selects_every_variant_latest(tmp_path, monkeypatch):
    opened = []
    _patch_open_only(monkeypatch, opened)
    d = mk(tmp_path / 'proj', variants=('a', 'b'))
    old = os.path.join(d, 'renders', 'a', 'a_sequence.xml')            # superseded by a_v2
    xa = os.path.join(d, 'renders', 'a_v2', 'a_v2_sequence.xml')
    xb = os.path.join(d, 'renders', 'b', 'b_sequence.xml')
    app = MenuApp(full_render_cmd=_fake_render_writing(old, xa, xb))
    app.project_dir = d
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        scr = app.screen
        await choose(pilot, scr, 'run')
        await _wait_job_done(pilot, scr)
        await choose(pilot, scr, 'xml')
        await pilot.pause()
    assert opened == [['open', '-R', xa, xb]], opened
