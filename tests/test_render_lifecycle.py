"""0.8.10 UX (user reports 2026-11-30): a render keeps a pinned bottom progress bar
visible on EVERY screen while it runs (no silent background render), quitting mid-render
asks first, and the two remaining Textual-default checkboxes use the [ ] CheckRow design.
Also 2026-12-01 user report: DuplicateIds crash in the project picker on re-refresh, and
the exit-4 stale-resume refusal offered no way forward in the TUI."""
import os

from test_tui_colours import text_of

from motion_pipeline import scheme as scheme_mod
from motion_pipeline.tui import app as app_mod
from motion_pipeline.tui.app import MenuApp
from motion_pipeline.tui.base import QuitConfirmScreen
from motion_pipeline.tui.fonts_screen import CheckRow


class FakeJob:
    """Stands in for jobs.Job: records cancel(), never runs a subprocess."""
    def __init__(self):
        self.cancelled = False
        self.proc = None
        self.worker = None

    def cancel(self):
        self.cancelled = True


def _install_fake_run_command(monkeypatch):
    """Patch tui.app.run_command; return a dict capturing the job, the log sink, on_finish."""
    captured = {}

    def fake_run_command(app, cmd, log, on_finish=None):
        job = FakeJob()
        captured.update(job=job, cmd=cmd, log=log, on_finish=on_finish)
        return job

    monkeypatch.setattr(app_mod, 'run_command', fake_run_command)
    return captured


async def test_render_pin_follows_the_job_across_screens(tmp_path, monkeypatch):
    cap = _install_fake_run_command(monkeypatch)
    scheme_mod.save_scheme(str(tmp_path / 'scheme.json'),
                           {'name': 't', 'background_dark': '#0b1a4c',
                            'background_light': '#1251a6', 'accent': '#ffb400', 'text': '#f5f7ff'})
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        scr = app.screen
        assert not scr.query_one('#render-pin').has_class('-on'), 'pin visible before any run'
        scr.run_action('run')
        await pilot.pause()
        pin = scr.query_one('#render-pin')
        assert pin.has_class('-on'), 'pin not shown when the render starts'
        assert app.render_job is cap['job']
        cap['log'].write('progress: frame 10/100 scene 1/2')
        await pilot.pause()
        assert '10/100' in text_of(pin), f'pin lacks frame progress: {text_of(pin)!r}'
        # leaving the render screen must NOT hide the progress — pinned bar stays on the menu
        app.pop_screen()
        await pilot.pause()
        menu_pin = app.screen.query_one('#render-pin')
        assert menu_pin.has_class('-on'), 'pin vanished when leaving the render screen'
        assert '10/100' in text_of(menu_pin)
        # a screen PUSHED mid-render (never resumed) must also show the pin within the sync tick
        app.push_screen(app.SCREENS['colours']())
        for _ in range(30):
            await pilot.pause(0.05)
            if app.screen.query_one('#render-pin').has_class('-on'):
                break
        new_pin = app.screen.query_one('#render-pin')
        assert new_pin.has_class('-on'), 'screen pushed mid-render never shows the pin'
        assert '10/100' in text_of(new_pin)
        # job finishes -> pin hidden again, app state cleared
        cap['on_finish'](0)
        await pilot.pause()
        assert app.render_job is None
        assert not app.screen.query_one('#render-pin').has_class('-on')


async def test_non_progress_lines_also_reach_the_pin(tmp_path, monkeypatch):
    """The generate phase emits no frame lines — its output must still show in the pin."""
    cap = _install_fake_run_command(monkeypatch)
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        app.screen.run_action('run')
        await pilot.pause()
        cap['log'].write('[render_cli] generate variant default')
        await pilot.pause()
        assert 'generate variant default' in text_of(app.screen.query_one('#render-pin'))


async def test_quit_mid_render_asks_first(tmp_path, monkeypatch):
    cap = _install_fake_run_command(monkeypatch)
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        app.screen.run_action('run')
        await pilot.pause()
        app.action_quit_app()   # 'q' with a running render must NOT exit silently
        await pilot.pause()
        assert isinstance(app.screen, QuitConfirmScreen), \
            f'quit with a running render exited straight to {type(app.screen).__name__}'
        app.screen.run_action('stay')
        await pilot.pause()
        assert not isinstance(app.screen, QuitConfirmScreen), 'stay did not dismiss the dialog'
        assert not cap['job'].cancelled and app.render_job is cap['job']
        # quit again, this time cancelling the render on the way out
        app.action_quit_app()
        await pilot.pause()
        app.screen.run_action('cancel-quit')
        await pilot.pause()
        assert cap['job'].cancelled, 'cancel-quit did not cancel the render job'
    assert app.render_job is None


async def test_checkboxes_use_the_square_bracket_design(tmp_path, monkeypatch):
    sm = scheme_mod
    sm.save_scheme(str(tmp_path / 'scheme.json'),
                   {'name': 't', 'background_dark': '#0b1a4c', 'background_light': '#1251a6',
                    'accent': '#ffb400', 'text': '#f5f7ff'})
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        row = app.screen.query_one('#full-master')
        assert isinstance(row, CheckRow), f'full-master is still {type(row).__name__}'
        assert str(row.label).startswith('[ ]')
        await pilot.click(row)
        await pilot.pause()
        assert row.value is True and str(row.label).startswith('[x]')
        app.pop_screen()
        app.push_screen(app.SCREENS['colours']())
        await pilot.pause()
        multi = app.screen.query_one('#multi')
        assert isinstance(multi, CheckRow), f'#multi is still {type(multi).__name__}'
        await pilot.click(multi)
        await pilot.pause()
        assert multi.value is True and str(multi.label).startswith('[x]')


async def test_refresh_picker_twice_does_not_raise_duplicate_ids(tmp_path):
    """User crash 2026-12-01: refresh_picker appended proj-0 while lv.clear()'s removal was
    still pending -> DuplicateIds. Refreshing twice must leave exactly one row per project."""
    from projfix import make_project

    from motion_pipeline import config
    root = tmp_path / 'projects'
    make_project(root / 'alpha', 'alpha')
    make_project(root / 'beta', 'beta')
    config.set_projects_root(str(root))   # isolated config dir via the autouse fixture
    app = MenuApp()
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['project']())
        await pilot.pause()
        scr = app.screen
        scr.refresh_picker()
        await pilot.pause()
        scr.refresh_picker()
        await pilot.pause()
        await pilot.pause()   # let the post-refresh fill land
        lv = scr.query_one('#projects')
        assert [c.id for c in lv.children] == ['proj-0', 'proj-1'], \
            f'picker rows after double refresh: {[c.id for c in lv.children]}'


async def test_exit4_offers_start_fresh_and_moves_renders_aside(tmp_path, monkeypatch):
    """User report 2026-12-01: a render refused with exit 4 (stale resume) must offer a
    'Start fresh' action that moves renders/ aside (never deletes) and re-runs."""
    from projfix import make_project
    cap = _install_fake_run_command(monkeypatch)
    pd = tmp_path / 'p'
    make_project(pd, 'p')
    out = pd / 'renders' / 'default'
    out.mkdir(parents=True)
    (out / 'scene_00_default-1.mov').write_bytes(b'x')
    app = MenuApp()
    app.project_dir = str(pd)
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['render']())
        await pilot.pause()
        scr = app.screen
        menu = scr.query_one('#actions')
        assert menu.get_option('fresh').disabled, 'fresh enabled before any failure'
        scr.run_action('run')
        await pilot.pause()
        first_cmd = cap['cmd']
        cap['on_finish'](4)   # stale-resume refusal
        await pilot.pause()
        assert not menu.get_option('fresh').disabled, 'exit 4 must offer Start fresh'
        scr.run_action('fresh')
        await pilot.pause()
        assert not (pd / 'renders').exists(), 'renders/ must be moved aside'
        aside = [d for d in os.listdir(pd) if d.startswith('renders.old-')]
        assert len(aside) == 1 and (pd / aside[0] / 'default' / 'scene_00_default-1.mov').is_file(), \
            f'old masters must survive in the aside folder, got: {aside}'
        assert cap['cmd'] == first_cmd, 'fresh re-runs the same command'
