"""MenuApp — the no-code project menu shell (Task 5, design §2 steps 1-4).

Screens: menu (step list), colours (Task 2), fonts (Task 3), zones (§8a), background test,
inputs (transcript/VO), render. Long jobs run via jobs.run_command as workers with progress
in a Log — the menu stays responsive and jobs can be cancelled (G2).
"""
import os
from typing import ClassVar

from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen, Screen
from textual.widgets import Button, Label, Static

from ..util import load_json
from .base import ActionMenu, MenuAppBase, SubmenuScreen
from .jobs import run_command
from .paths import TRANSCRIPT_EXTS, VO_EXTS, PathInput

STEPS = [
    ('project', 'New / load project'),
    ('colours', 'CI colours'),
    ('fonts', 'Font'),
    ('inputs', 'Transcript + voiceover'),
    ('design', 'Design decisions'),         # part 2 Part B: the nine-question wizard (was 'Text animation')
    ('graphics', 'Add motion graphics'),   # Task 23 / M5 — gated on fresh saved timings
    ('render', 'Render'),
]

# 0.8.13 overlays (modelled on get-haiggoh's RunReportScreen): the screen below dims itself
# while a ModalScreen is up (its ansi background is transparent); the box floats near the top.
OVERLAY_CSS = """
Screen.dimmed, Screen.dimmed * { color: ansi_bright_black; text-style: dim; }
/* 0.8.14 (user: 'dim the text menu behind it even more'): component rows, focus/hover and
   bold rules out-rank the * rule above, so they are dimmed by name (as in get-haiggoh) */
Screen.dimmed OptionList > .option-list--option-highlighted,
Screen.dimmed OptionList:focus > .option-list--option-highlighted,
Screen.dimmed OptionList > .option-list--option-hover,
Screen.dimmed ListView > ListItem.-highlight, Screen.dimmed ListView > ListItem.-hovered,
Screen.dimmed Button:focus, Screen.dimmed Button:hover,
Screen.dimmed .title, Screen.dimmed .subtitle { color: ansi_bright_black; text-style: dim; }
Screen.dimmed Input { border: tall ansi_bright_black; }
ExportChoiceScreen, TestRendersScreen, UpgradeNoticeScreen { background: transparent; align: center top; }
#overlay-box { width: auto; max-width: 60; height: auto; border: heavy ansi_bright_white;
               background: ansi_default; padding: 0 1; margin-top: 8; }
#overlay-title { text-style: bold; color: ansi_bright_white; }
#overlay-buttons { height: auto; }
#overlay-box Button { padding: 0; min-width: 0; }
"""


class MenuScreen(Screen):
    """Home menu, csl layout: bold title, cyan subheadline, `N) step` rows with a blank line
    between every row (user 2026-11-09), plain `Quit` last (no Back here), key hint, version."""

    def compose(self):
        from .. import __version__
        with Vertical(classes='panel'):
            yield Static('motion-pipeline — Project Menu', classes='title')
            yield Static(self.subtitle(), classes='subtitle', id='subtitle')
            yield Static('', id='update-note', classes='update-note')   # 0.8.11: update notice
            menu = ActionMenu(STEPS + [('quit', 'Quit')], spaced=True, first_number=0, nav_gap=0, id='actions')  # Quit is not a nav row
            yield menu
            with Vertical(classes='footer'):
                yield Static('↑↓ move · Enter/click select · 0-6 step · q quit', classes='hint')
                yield Static(f'motion-pipeline v{__version__}', classes='version')
        yield Static('', id='render-pin', classes='render-pin')

    def subtitle(self):
        from .. import config
        pd = getattr(self.app, 'project_dir', None)
        root = config.projects_root() or '(not chosen)'
        home = os.path.expanduser('~')
        if root.startswith(home):
            root = '~' + root[len(home):]
        name = os.path.basename(pd) if pd else '(none — pick one in step 0)'
        return f'project: {name} · projects folder: {root}'

    GRAPHICS_LABEL = 'Add motion graphics'
    GRAPHICS_LABEL_GATED = 'Add motion graphics — needs saved timings (step 3)'

    def on_mount(self):
        self.refresh_gates()
        self._start_update_check()

    def _start_update_check(self):
        # 0.8.12: also on resume — an app left open overnight re-checks when the menu is
        # shown again (the 1 h cache makes the no-op case a plain file read, no network).
        # One fetch in flight at a time: Mount+Resume both fire on first show, and rapid
        # menu toggles must not stack workers (review finding 2026-12-01).
        if getattr(self, '_update_check_running', False):
            return
        self._update_check_running = True
        self.run_worker(self._fetch_update(), thread=True, name='update-check', exclusive=False)

    async def _fetch_update(self):
        """0.8.11: check GitHub's latest release (cached) off the UI thread; show the
        approved notice when it is newer than the running version."""
        import asyncio

        from .. import __version__, update_check
        try:
            tag = await asyncio.to_thread(update_check.latest_release)
        finally:
            self._update_check_running = False
        if tag and update_check.is_newer(tag, __version__):
            self._show_update_note(tag)   # async worker: already on the app's event loop

    def _show_update_note(self, tag):
        note = self.query_one('#update-note', Static)
        note.update(f'motion-pipeline {str(tag).lstrip("v")} is available — '
                    'run: brew update && brew upgrade motion-pipeline')
        note.display = True

    def on_screen_resume(self):
        self.query_one('#subtitle', Static).update(self.subtitle())
        self.refresh_gates()   # Task 5 (A5c): re-evaluate when returning from a submenu
        self.app._sync_pin()
        self._start_update_check()   # 0.8.12: re-check on resume (cached -> no network)

    def refresh_gates(self):
        """Enable/disable the graphics step and swap its label to say WHY when disabled."""
        menu = self.query_one('#actions', ActionMenu)
        ok = self.app.graphics_step_enabled()
        menu.set_enabled('graphics', ok)
        num = next((k for k, v in menu.numbers.items() if v == 'graphics'), '?')
        menu.replace_option_prompt(
            'graphics', f'{num}) {self.GRAPHICS_LABEL if ok else self.GRAPHICS_LABEL_GATED}')

    def on_action_menu_chosen(self, event):
        if event.action_id == 'quit':
            self.app.action_quit_app()   # 0.8.10: asks first when a render is running
        else:
            self.app.push_screen(self.app.SCREENS[event.action_id]())

    def on_key(self, event):
        menu = self.query_one('#actions', ActionMenu)
        if event.key in menu.numbers:
            aid = menu.numbers[event.key]
            if not menu.get_option(aid).disabled:
                self.app.push_screen(self.app.SCREENS[aid]())
            event.stop()


def _reveal_in_finder(path):
    """0.9.1 Task 11: reveal a rendered file in Finder, selected (open -R) — mirrors the
    text-style preview route. Module-level so tests can capture the call. A missing 'open'
    (non-macOS/headless) must not crash the event loop — the link row still names the output."""
    import subprocess
    try:
        subprocess.Popen(['open', '-R', path])
    except OSError:
        pass


class _RenderScreenBase(SubmenuScreen):
    """Shared by the background test and the full render: output dir field, actions
    (run / cancel / open in Finder), then — BELOW the actions — the log, status, link, image."""

    ACTIONS: ClassVar[list] = [('run', 'Run'), ('cancel', 'Cancel'), ('open', 'Open output in Finder'),
               ('setup', 'Install render toolchain')]
    OUT_PLACEHOLDER = '<project>/renders/default'

    def compose_body(self):
        from .fonts_screen import CheckRow
        yield Label('Output directory (drop a folder from Finder to paste its path)')
        yield PathInput(id='outdir', placeholder=self.OUT_PLACEHOLDER, accepts_dirs=True)
        yield CheckRow('Also write one joined full-length master (doubles the disk space of the masters)',
                       value=False, id='full-master')  # D2: opt-in, persisted per project
        yield CheckRow('Text only — skip AI graphics (renders fine even when the project has them)',
                       value=False, id='text-only')  # 2026-12-14: per-render, not persisted; 0.11.5:
        # forced ON (and explain-and-offer on untick) while the project has no motion graphics
        from textual.widgets import Select

        from .. import render_cli
        yield Label('Master quality')
        yield Select([(label, q) for q, label in render_cli.MASTER_QUALITY], id='master-quality',
                     value=render_cli.MASTER_QUALITY_DEFAULT, allow_blank=False)   # 0.8.14, per project

    def compose_after_actions(self):
        from textual.widgets import ProgressBar, RichLog
        yield Static('', id='status', classes='feedback')
        bar = ProgressBar(id='render-progress', total=100, show_eta=False)
        bar.display = False                     # 0.8.14: real frame progress, shown while rendering
        yield bar
        yield Static('', id='link')
        yield Static('', id='image')
        yield RichLog(id='log', wrap=True, markup=False, classes='joblog', min_width=0)

    def on_mount(self):
        menu = self.query_one('#actions', ActionMenu)
        menu.set_enabled('open', False)
        menu.set_enabled('cancel', False)
        menu.set_enabled('setup', False)  # enabled when the log reports a missing toolchain
        if any(o.id == 'fresh' for o in menu.options):
            menu.set_enabled('fresh', False)  # enabled after an exit-4 stale-resume refusal
        if any(o.id == 'xml' for o in menu.options):
            menu.set_enabled('xml', False)    # 0.8.16: enabled once a render has finished
        self.worker = None
        self._job_running = False
        self.set_interval(0.5, self._update_setup_row)  # Task 14: watch the streaming log
        self._sync_text_only()

    def _graphics_exist(self):
        """Does this project have motion graphics? (ai_graphics/manifest.json with a
        non-empty graphics list.) No ai_graphics/ -> a render can only be text-only."""
        from ..util import load_json
        pd = getattr(self.app, 'project_dir', None)
        if not pd:
            return False
        mf = os.path.join(pd, 'ai_graphics', 'manifest.json')
        if not os.path.isfile(mf):
            return False
        try:
            m = load_json(mf)
        except (OSError, ValueError):
            return False
        return bool(isinstance(m, dict) and m.get('graphics'))

    def _sync_text_only(self):
        """0.11.5: 'Text only' is ticked when the route that opened this screen was the
        text-only render action, and it is FORCED ON while the project has no motion
        graphics (there is nothing to skip otherwise)."""
        from .fonts_screen import CheckRow
        row = self.query_one('#text-only', CheckRow)
        want = bool(getattr(self.app, '_pending_text_only', False))
        if not self._graphics_exist():
            want = True                      # no graphics: text-only is the only honest render
        if row.value != want:
            row.value = want
        self.app._pending_text_only = False   # consumed — a later visit starts from the row's state

    def on_check_row_toggled(self, event):
        if event.row.id != 'text-only' or event.row.value:
            return                           # ticking (or another row) is always the user's call
        if not self._graphics_exist():
            event.row.value = True           # back on — and explain instead of a silent no-op
            self.app.push_screen(NoGraphicsScreen())
        # Task 15: prefill the joined-master opt-in from the project
        pd = getattr(self.app, 'project_dir', None)
        if pd:
            try:
                from .. import project as project_mod
                from .fonts_screen import CheckRow
                self.query_one('#full-master', CheckRow).value = \
                    bool(project_mod.load(pd).get('full_master', False))
                from textual.widgets import Select

                from .. import render_cli
                q = project_mod.load(pd).get('master_qpmax', render_cli.MASTER_QUALITY_DEFAULT)
                if q in dict(render_cli.MASTER_QUALITY):
                    self.query_one('#master-quality', Select).value = q
            except Exception:  # noqa: S110 — deliberate: an unreadable project.json falls back to defaults here
                pass
        self._update_remux_row()   # 0.10.0: dim until masters exist where remux reads them

    def outdir(self):
        from textual.widgets import Input
        v = self.query_one('#outdir', Input).value.strip()
        return v or None

    def command(self):
        raise NotImplementedError

    def open_target(self):
        return self.outdir() or self.app.default_out()

    def on_screen_suspend(self):
        # a modal (export choice / delete prompt) owns the attention — dim this screen behind it
        self.set_class(True, 'dimmed')

    def on_screen_resume(self):
        self.set_class(False, 'dimmed')
        self._update_remux_row()   # 0.10.0: masters may have appeared while another screen was up

    def _update_remux_row(self):
        """0.10.0 Task 1.3: 'Re-mux audio' reads the masters of the LATEST default export
        (render_cli --mode remux gets no --out), so it is dim until scene masters exist there."""
        import glob
        menus = self.query('#actions')
        if not menus or not any(o.id == 'remux' for o in menus.first().options):
            return
        out = self.app.default_out() if getattr(self.app, 'project_dir', None) else None
        has = bool(out) and bool(glob.glob(os.path.join(out, 'scene_*.mov')))
        menus.first().set_enabled('remux', has)

    def _check_export_choice(self, cmd) -> bool:
        """Hook: return False when a modal was pushed and will start the job on dismiss."""
        return True

    def _start_job(self, cmd):
        from textual.widgets import ProgressBar, RichLog
        menu = self.query_one('#actions', ActionMenu)
        self._job_running = True
        menu.set_enabled('run', False)
        menu.set_enabled('cancel', True)
        bar = self.query_one('#render-progress', ProgressBar)
        bar.update(total=100, progress=0)
        bar.display = False                     # shown by the first progress line
        self.worker = run_command(self.app, cmd,
                                  _RenderLog(self.query_one('#log', RichLog),
                                             self.query_one('#status', Static), bar=bar),
                                  on_finish=self.on_render_done)
        self.query_one('#status', Static).update('running…')
        self.app.pin_render(self.worker, 'render running…')

    def on_action(self, action_id):
        from textual.widgets import RichLog
        menu = self.query_one('#actions', ActionMenu)
        if action_id == 'run':
            if self._job_running:
                return  # one job at a time
            from .. import project as project_mod
            from .fonts_screen import CheckRow
            pd = self.require_project()
            if os.path.isfile(os.path.join(pd, 'project.json')):
                p = project_mod.load(pd)
                p['full_master'] = bool(self.query_one('#full-master', CheckRow).value)  # D2 persist
                from textual.widgets import Select
                q = self.query_one('#master-quality', Select).value                     # 0.8.14 persist
                from .. import render_cli
                if q != render_cli.MASTER_QUALITY_DEFAULT or 'master_qpmax' in p:   # an untouched
                    p['master_qpmax'] = q   # default must not change the fingerprint ('made differently')
                project_mod.save(pd, p)
            cmd = self.command()
            if self.outdir():
                cmd += ['--out', self.outdir()]
            if self.query_one('#text-only', CheckRow).value:
                cmd += ['--text-only']   # 2026-12-14: text-only render (stage without ai_graphics)
            if not self._check_export_choice(cmd):
                return
            self._start_job(cmd)
        elif action_id == 'cancel':
            if self._job_running and getattr(self, 'worker', None):
                self.worker.cancel()
                self._job_running = False
                menu.set_enabled('run', True)
                menu.set_enabled('cancel', False)
                self.query_one('#status', Static).update('cancelled')
                self.app.pin_hide()
        elif action_id == 'open':
            import subprocess
            subprocess.Popen(['open', self.open_target()])
        elif action_id == 'xml':
            import subprocess
            xmls = self.xml_targets()
            if xmls:
                subprocess.Popen(['open', '-R', *xmls])   # Finder window with the XML(s) selected
            else:
                self.query_one('#status', Static).update('no Premiere XML in the latest export')
        elif action_id == 'remux':
            if self._job_running:
                return
            import sys
            pd = self.require_project()
            self._job_running = True
            menu.set_enabled('run', False)
            menu.set_enabled('cancel', True)
            self.worker = run_command(self.app, [sys.executable, '-P', '-m',
                                                 'motion_pipeline.render_cli', '--project', pd,
                                                 '--mode', 'remux'],
                                      self.query_one('#log', RichLog), on_finish=self.on_render_done)
            self.query_one('#status', Static).update('re-muxing audio…')
        elif action_id == 'setup':
            if self._job_running:
                return
            import sys
            self._job_running = True
            menu.set_enabled('run', False)
            menu.set_enabled('cancel', True)
            self.worker = run_command(self.app, [sys.executable, '-P', '-m',
                                                 'motion_pipeline.render_cli', '--setup'],
                                      self.query_one('#log', RichLog),
                                      on_finish=self._on_setup_done)
            self.query_one('#status', Static).update('installing render toolchain…')

    def _update_setup_row(self):
        """Enable 'Install render toolchain' when the last log line reports a missing dep."""
        from textual.widgets import RichLog
        if not self.query('#actions'):
            return
        log = self.query_one('#log', RichLog)
        lines = [x.text if hasattr(x, 'text') else str(x) for x in log.lines]
        # the newest 'missing dependency:' line decides (the final 'failed (exit N)' follows it)
        missing = any(line.startswith(('missing dependency: hyperframes', 'missing dependency: node'))
                      for line in reversed(lines))
        self.query_one('#actions', ActionMenu).set_enabled('setup', missing)

    def _on_setup_done(self, rc):
        if not self.query('#actions'):
            return                     # job-done on a removed screen (B2)
        from textual.widgets import (
            RichLog,  # B1: was used unimported in this method (ruff F821)
        )
        self._job_running = False
        menu = self.query_one('#actions', ActionMenu)
        menu.set_enabled('run', True)
        menu.set_enabled('cancel', False)
        if rc != 0:
            self.query_one('#status', Static).update(f'setup failed (exit {rc}) — see the log below')
            return
        import sys
        self.worker = run_command(self.app, [sys.executable, '-P', '-m',
                                             'motion_pipeline.render_cli', '--check'],
                                  self.query_one('#log', RichLog),
                                  on_finish=self._on_check_done)

    def _on_check_done(self, rc):
        if not self.query('#actions'):
            return                     # job-done on a removed screen (B2)
        self._job_running = False
        menu = self.query_one('#actions', ActionMenu)
        menu.set_enabled('cancel', False)
        if rc == 0:
            self.query_one('#status', Static).update('toolchain ready — run the test render again')
        else:
            self.query_one('#status', Static).update(f'check still failing (exit {rc}) — see the log below')
        self._update_setup_row()

    def on_render_done(self, rc):
        from textual.widgets import RichLog
        if self.app.render_job is getattr(self, 'worker', None):
            self.app.pin_hide()    # 0.8.10: clear the pinned bar even on a popped screen
        if not self.query('#actions'):
            return                     # job-done on a removed screen (B2)
        self._job_running = False
        menu = self.query_one('#actions', ActionMenu)
        menu.set_enabled('run', True)
        menu.set_enabled('cancel', False)
        out = self.open_target()
        if rc != 0:
            # name WHY, from the log (render_cli prints 'missing dependency: …' / 'error: …')
            log = self.query_one('#log', RichLog)
            lines = getattr(log, 'source_lines', None)            # unwrapped (jobs.run_command)
            if lines is None:
                lines = [x.text if hasattr(x, 'text') else str(x) for x in log.lines]
            why = next((x for x in reversed(lines)
                        if x.startswith(('missing dependency', 'error', 'disk guard', 'no ',
                                         'frame gate', 'zone gate'))), '')
            self.query_one('#status', Static).update(
                f'failed (exit {rc})' + (f' — {why}' if why else '') + ' — see the log below')
            return
        self.query_one('#status', Static).update(f'done (exit {rc})')
        menu = self.query_one('#actions', ActionMenu)
        menu.set_enabled('open', True)
        if any(o.id == 'xml' for o in menu.options):
            menu.set_enabled('xml', True)
        self._update_remux_row()
        from rich.text import Text
        self.link_url = f'file://{out}'
        self.query_one('#link', Static).update(Text(f'output: {out}', style=f'link {self.link_url}'))


class BgTestScreen(_RenderScreenBase):
    """Background test — runs the SAME render path as the full render (anti-goal)."""

    TITLE = 'Background test render (same code path as the full render)'
    ACTIONS: ClassVar[list] = [('run', 'Run test render'), ('cancel', 'Cancel'), ('open', 'Open output in Finder'),
               ('setup', 'Install render toolchain')]

    def command(self):
        return self.app.test_render_cmd()

    def test_out(self):
        """0.8.13 Task 2b: test renders live under scratch/, never in renders/."""
        return os.path.join(self.app.project_dir or '.', 'scratch', 'test-render', 'default')

    def open_target(self):
        return self.outdir() or self.test_out()

    def _maybe_prompt_delete(self):
        """Offer to delete scratch test renders after a test render and when leaving the screen."""
        if getattr(self, '_delete_prompt_shown', False):
            return
        from .. import exports
        pd = self.app.project_dir
        if not pd or not exports.test_render_dirs(pd):
            return
        self._delete_prompt_shown = True
        self.app.push_screen(TestRendersScreen(pd),
                             callback=lambda _r: setattr(self, '_delete_prompt_shown', False))

    def on_screen_suspend(self):
        super().on_screen_suspend()
        self._maybe_prompt_delete()

    def on_render_done(self, rc):
        import glob
        import subprocess
        if not self.query('#image'):
            return                     # job-done on a removed screen (B2)
        super().on_render_done(rc)
        out = self.outdir() or self.test_out()
        # Task 15: masters are .mov — the old .mp4-only glob went stale; fixtures may use .mp4
        masters = sorted(glob.glob(os.path.join(out, 'scene_*.mov'))
                         + glob.glob(os.path.join(out, 'scene_*.mp4')))
        if masters:
            # the extracted frame still lands on disk — the zones screen's overlay globs for it
            png = os.path.join(out, '_test_frame.png')
            # 0.8.14: the LAST frame — frame 0 is empty before the text/card fade in
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-sseof', '-0.25', '-i', masters[0],
                            '-update', '1', png], check=False)
            if rc == 0:
                # 0.9.1 Task 11: reveal the master in Finder — the inline ANSI preview is too
                # blurry to judge the background, so #image is no longer filled
                _reveal_in_finder(masters[0])
        if rc == 0:
            self._maybe_prompt_delete()


class _ChoiceModal(ModalScreen):
    """0.8.16 (user): an overlay's buttons are reachable by ←/→, and the SAFE button
    (#btn-keep — Keep both / Keep) has focus on open, so a reflex Enter never destroys."""
    AUTO_FOCUS = '#btn-keep'
    BINDINGS: ClassVar[list] = [Binding('left', 'app.focus_previous', show=False),
                                Binding('right', 'app.focus_next', show=False)]


class NoGraphicsScreen(_ChoiceModal):
    """0.11.5: 'Text only' was unticked while the project has no motion graphics yet — text-only
    is the only honest render then, so say so and offer the way out (the graphics step)."""
    BINDINGS: ClassVar[list] = [Binding('escape', 'cancel', 'Cancel', show=False)]

    def compose(self):
        with Vertical(id='overlay-box'):
            yield Static('No motion graphics exist yet', id='overlay-title')
            yield Static('This project has no ai_graphics/ — a render can only show the text.\n'
                         'Add motion graphics first, or keep the text-only render.', id='overlay-text')
            with Horizontal(id='overlay-buttons'):
                yield Button('Add motion graphics', id='btn-graphics')
                yield Button('Keep text-only render', id='btn-keep')

    def on_button_pressed(self, event):
        if event.button.id == 'btn-graphics':
            self.dismiss(None)
            self.app.goto_step('graphics')
        else:
            self.dismiss('kept')

    def action_cancel(self):
        self.dismiss('kept')


class ExportChoiceScreen(_ChoiceModal):
    """0.8.13: the export dir holds masters made differently — Overwrite / Keep both / Cancel.
    Dismisses with 'overwrite' | 'keep-both' | None (escape = Cancel)."""
    BINDINGS: ClassVar[list] = [Binding('escape', 'cancel', 'Cancel', show=False)]

    def __init__(self, variant, version, labels):
        super().__init__()
        self.variant = variant
        self.version = version
        self.labels = list(labels)

    def compose(self):
        next_n = (self.version or 1) + 1   # unversioned → old becomes _v1, new is _v2 (= exports.keep_both)
        with Vertical(id='overlay-box'):
            yield Static('Export already exists — made differently', id='overlay-title')
            lines = '\n'.join(f'• {l}' for l in self.labels)
            if self.version is None:
                lines += (f'\nKeep both renames the old export to {self.variant}_v1 '
                          '(re-link it in Premiere if already imported)')
            yield Static(lines, id='overlay-text')
            with Horizontal(id='overlay-buttons'):
                yield Button('Overwrite', id='btn-overwrite')
                yield Button(f'Keep both (→ {self.variant}_v{next_n})', id='btn-keep')
                yield Button('Cancel', id='btn-cancel')

    def on_button_pressed(self, event):
        self.dismiss({'btn-overwrite': 'overwrite', 'btn-keep': 'keep-both'}.get(event.button.id))

    def action_cancel(self):
        self.dismiss(None)


class TestRendersScreen(_ChoiceModal):
    """0.8.13 Task 2b: after a test render, offer to delete the scratch test renders."""
    BINDINGS: ClassVar[list] = [Binding('escape', 'cancel', 'Keep', show=False)]

    def __init__(self, project_dir):
        super().__init__()
        self.project_dir = project_dir

    def compose(self):
        from .. import exports
        dirs = exports.test_render_dirs(self.project_dir)
        total = sum(s for _, s in dirs)
        with Vertical(id='overlay-box'):
            yield Static(f'Delete test renders ({total} bytes)?', id='overlay-title')
            yield Static('\n'.join(d for d, _ in dirs), id='overlay-text')
            with Horizontal(id='overlay-buttons'):
                yield Button('Delete', id='btn-delete')
                yield Button('Keep', id='btn-keep')

    def on_button_pressed(self, event):
        if event.button.id == 'btn-delete':
            from .. import exports
            exports.delete_test_renders(self.project_dir)
            self.dismiss('deleted')
        else:
            self.dismiss('kept')

    def action_cancel(self):
        self.dismiss('kept')


class MediumModelScreen(_ChoiceModal):
    """0.10.0 Task 4.2: picking 'Whisper medium' while ggml-medium.bin is absent asks
    Install now / Not now; the text names the ~1.5 GB download. Dismisses 'install' |
    'not-now' | None (escape = Not now)."""
    AUTO_FOCUS = '#btn-not-now'   # the safe choice has focus on open (see _ChoiceModal)
    BINDINGS: ClassVar[list] = [Binding('escape', 'cancel', 'Not now', show=False)]

    def compose(self):
        with Vertical(id='overlay-box'):
            yield Static('Download the whisper medium speech model?', id='overlay-title')
            yield Static('ggml-medium.bin — about 1.5 GB, downloaded once and kept in the '
                         'models folder. Timings then use medium (best for songs).',
                         id='overlay-text')
            with Horizontal(id='overlay-buttons'):
                yield Button('Install now', id='btn-install')
                yield Button('Not now', id='btn-not-now')

    def on_button_pressed(self, event):
        self.dismiss('install' if event.button.id == 'btn-install' else 'not-now')

    def action_cancel(self):
        self.dismiss(None)


class _RenderLog:
    """Wraps a render screen's RichLog: every line is logged AND 'progress: frame d/t scene i/n'
    lines (render_scene.sh) update the status line with an ETA (user 2026-11-30). run_command
    calls write() on the UI thread, so updating widgets here is safe."""

    def __init__(self, log, status, eta=None, bar=None):
        from .. import render_cli
        self._log, self._status, self._bar = log, status, bar
        self._eta = eta or render_cli.RenderEta()
        self._last = None

    # run_command keeps the UNWRAPPED lines on log.source_lines and on_render_done reads them
    # from the RichLog (0.8.3 whole-error-line fix) — store them THERE, not on this wrapper
    @property
    def source_lines(self):
        return self._log.source_lines

    @source_lines.setter
    def source_lines(self, value):
        self._log.source_lines = value

    def write(self, line):
        from .. import render_cli
        parsed = render_cli.parse_frame_progress(line)
        # 0.8.14 (user: 'duplicate lines should be skipped and actual progress needs to be
        # visible'): progress moves the bar + status line and never lands in the log; any other
        # line is skipped when it repeats the previous one
        if not parsed and line != self._last:
            self._log.write(line)
            self._last = line
        app = getattr(self._log, 'app', None)   # pin the progress on every screen (0.8.10)
        pinned = app is not None and getattr(app, 'render_job', None)
        if parsed:
            done, total, scene, scenes = parsed
            text = render_cli.render_status(done, total, scene, scenes,
                                            self._eta.update(done, total))
            self._status.update(text)
            if self._bar is not None:
                self._bar.display = True
                self._bar.update(total=max(1, total), progress=done)
            if pinned:
                app.pin_update(text)
        elif pinned:
            app.pin_update(line.rstrip()[:90])   # generate phase etc. — no frame lines yet


class _ProgressLog:
    """Wraps the timings RichLog for jobs.run_command: every line is logged AND parsed for
    'progress: <done>/<total> <stage>' (Task 17), advancing the ProgressBar and stage label.
    run_command calls write() via call_from_thread, so this runs on the UI thread — safe."""

    def __init__(self, log, bar, stage_label):
        self._log = log
        self._bar = bar
        self._stage = stage_label
        self.last_named = None      # last 'missing dependency:'/'error:' line seen

    def write(self, line):
        self._log.write(line)
        from .. import render_cli
        if line.startswith(('missing dependency:', 'error:')):
            self.last_named = line
        parsed = render_cli.parse_progress(line)
        if parsed:
            done, total, stage = parsed
            if total:
                self._bar.update(total=100, progress=round(done / total * 100))
            self._stage.update(stage)


class InputsScreen(SubmenuScreen):
    TITLE = 'Transcript + voiceover'
    ACTIONS: ClassVar[list] = [('save', 'Save inputs + compute timings'),
               ('render-text', 'Render now — text animations only'),   # 0.10.0 Task 4.2: gated on fresh timings
               ('retry-model', 'Retry speech model download')]   # Task 18 (B4): model installs itself; hidden until failed:
    CSS = '#actions { margin: 0; }'  # fit 80x24 with the engine-status line (Task 17)
    # the transcript hint is a long block line: constrain it so it wraps instead of
    # overflowing an 80-column terminal (Label's own default is width: auto)
    CSS += '#transcript-hint { width: 1fr; }'
    CSS += '#timing-log { display: none; height: 3; min-height: 1; }'  # shown when a timings job starts; 80x24 layout test decides
    CSS += '#timing-spinner, #timing-progress, #timing-stage { display: none; }'  # shown only while the job runs

    def compose_body(self):
        from textual.containers import Horizontal
        from textual.widgets import Input, Select

        from .. import text_styles
        # one line at 80 cols: the wrapped version pushed the action rows off-screen (Task 17 fit)
        yield Label('Transcript — .txt/.md/.rtf/.doc/.docx/.pdf (drag from Finder)',
                    id='transcript-hint')
        yield PathInput(id='transcript', value='transcript.txt', accepts=TRANSCRIPT_EXTS)
        yield Label('voiceover — ' + ' '.join(VO_EXTS))
        yield PathInput(id='vo', placeholder='audio/vo.wav', accepts=VO_EXTS)
        with Horizontal(classes='path-row'):
            yield Label('wpm')
            yield Input(id='wpm', placeholder='140')
            yield Label('language')
            yield Select([('Deutsch', 'de'), ('English', 'en'), ('Auto-detect', 'auto')],
                         id='language', allow_blank=False, classes='variant-select')
            yield Label('aligner')
            yield Select([('Whisper base (falls back to estimate when not installed)', 'auto'),
                         ('Estimate only (no speech model)', 'classical'),
                         ('Whisper base — required, no estimate fallback', 'whisper'),
                         ('Whisper medium — best for songs; 1.5 GB download when first chosen', 'whisper-medium')],
                         id='aligner', allow_blank=False, classes='variant-select')
        with Horizontal(classes='path-row'):
            yield Label('text animation')
            yield Select([(s.label, name) for name, s in text_styles.STYLES.items()],
                         id='text-style', allow_blank=False, classes='variant-select')
        yield Static('', id='status', classes='feedback')
        yield Static('', id='error', classes='feedback-error')
        yield Static('', id='engine-status', classes='muted')  # Task 17: speech-model engine line
        from textual.widgets import LoadingIndicator, ProgressBar, RichLog
        # Task 17 (B4): while the timings job runs, spinner + progress bar sit WHERE the log
        # will appear (never a bottom row); the log itself shows the result on finish
        yield LoadingIndicator(id='timing-spinner')
        yield ProgressBar(id='timing-progress', total=100)
        yield Static('', id='timing-stage', classes='muted')
        yield RichLog(id='timing-log', wrap=True, markup=False, classes='joblog', max_lines=200)

    def on_mount(self):
        import json

        from textual.widgets import Input, Select

        from .. import project as project_mod
        from .. import text_styles
        self._update_engine_status()
        self._sync_render_text()
        self._load_error = None
        self._aligner_last = 'auto'
        pd = getattr(self.app, 'project_dir', None)
        if not pd:
            return
        pj = os.path.join(pd, 'project.json')
        if not os.path.isfile(pj):
            return   # no project yet — not an error (keeps the 80x24 layout intact)
        try:
            p = project_mod.load(pd)
        except (ValueError, OSError, json.JSONDecodeError) as e:
            # Task 6 (X2): name the corrupt project.json — never show defaults as real state
            self._load_error = f'project.json: {e}'
            self.query_one('#error', Static).update(f'error: {self._load_error}')
            return
        # prefill EVERY field from the saved project — an empty vo field here is what cleared
        # the saved voiceover on a transcript-only save (data-loss bug)
        self.query_one('#transcript', Input).value = p.get('transcript') or 'transcript.txt'
        self.query_one('#vo', Input).value = p.get('vo') or ''
        self.query_one('#wpm', Input).value = str(p.get('wpm', 140))
        self.query_one('#language', Select).value = p.get('language', 'auto')   # B4: auto default
        self._check_language_against_transcript(pd, p)
        self.query_one('#aligner', Select).value = p.get('aligner', 'auto')
        self._aligner_last = p.get('aligner', 'auto')
        self.query_one('#text-style', Select).value = p.get('text_style', text_styles.DEFAULT)
        self._sync_wpm_field()
        self._update_wpm_indicator()

    LANG_NAMES: ClassVar[dict] = {'de': 'Deutsch', 'en': 'English'}

    def _check_language_against_transcript(self, pd, p):
        """0.8.3 (D-LANG): a saved 'de'/'en' the loaded transcript clearly contradicts — an old
        default looks exactly like a choice — shows Auto-detect plus a note. Nothing is written:
        project.json changes only when the user saves (no hidden change)."""
        import xml.etree.ElementTree as ET
        import zipfile

        from textual.widgets import Select

        from .. import language_detect, transcript_formats
        saved = p.get('language', 'auto')
        if saved not in self.LANG_NAMES:
            return
        path = p.get('transcript') or 'transcript.txt'
        path = path if os.path.isabs(path) else os.path.join(pd, path)
        try:
            detected = language_detect.detect(transcript_formats.to_markup(path))
        except (OSError, ValueError, UnicodeDecodeError, zipfile.BadZipFile, KeyError,
                ET.ParseError):
            # unreadable/corrupt transcript (a .docx that is not a zip, lacks
            # word/document.xml or has broken XML included): keep the saved choice, say nothing
            return
        if detected is None or detected == saved:
            return
        self.query_one('#language', Select).value = 'auto'
        self.query_one('#status', Static).update(
            f'language: saved {self.LANG_NAMES[saved]}, but the transcript reads as '
            f'{self.LANG_NAMES[detected]} — switched to Auto-detect (Save to keep)')

    def _project_wpm(self):
        pd = getattr(self.app, 'project_dir', None)
        if not pd or not os.path.isfile(os.path.join(pd, 'project.json')):
            return None
        try:
            from .. import project as project_mod
            return project_mod.load(pd).get('wpm')
        except (ValueError, OSError):
            return None

    def _sync_wpm_field(self):
        """B4: with a voiceover set, the wpm Input is replaced in place by a muted indicator
        (the VO's measured rate); without a VO it stays the editable Input."""
        from textual.widgets import Input, Static
        vo = self.query_one('#vo', Input).value.strip()
        has_input = bool(self.query('#wpm'))
        has_ind = bool(self.query('#wpm-indicator'))
        if vo and has_input and not has_ind:
            inp = self.query_one('#wpm', Input)
            ind = Static('— wpm (computed with timings)', id='wpm-indicator', classes='muted')
            inp.parent.mount(ind, before=inp)
            inp.remove()
        elif not vo and has_ind and not has_input:
            ind = self.query_one('#wpm-indicator', Static)
            # review finding: keep the saved wpm in the restored field (never wipe it)
            last = str(getattr(self, '_last_wpm', None) or self._project_wpm() or 140)
            inp = Input(id='wpm', value=last, placeholder='140')
            ind.parent.mount(inp, before=ind)
            ind.remove()

    def _update_wpm_indicator(self):
        """Once a measured timing exists, the indicator shows 'measured N wpm'."""

        from textual.widgets import Static
        if not self.query('#wpm-indicator'):   # also guards unmounted screens
            return
        pd = getattr(self.app, 'project_dir', None)
        if not pd:
            return
        try:
            timing = load_json(os.path.join(pd, 'timing.json'))
        except (OSError, ValueError):
            return
        from .. import align
        wpm = align.measured_wpm(timing)
        if wpm is not None:
            self.query_one('#wpm-indicator', Static).update(f'measured {wpm} wpm')

    def on_input_changed(self, event) -> None:
        if event.input.id == 'vo':
            self._sync_wpm_field()
            self._update_wpm_indicator()

    def on_select_changed(self, event) -> None:
        """0.10.0 Task 4.2: picking 'Whisper medium' with the model absent asks Install now /
        Not now (MediumModelScreen) instead of silently starting a 1.5 GB download."""
        if event.select.id != 'aligner':
            return
        prev = getattr(self, '_aligner_last', None)
        if event.value != prev:
            self._aligner_last = event.value
        if event.value != 'whisper-medium' or prev is None or prev == event.value:
            return   # not a fresh pick of medium (prefill echo changes nothing)
        from .. import align_whisper
        try:
            have_medium = align_whisper.find_engine('medium') is not None
        except ValueError as e:
            self.query_one('#error', Static).update(f'error: {e}')
            return
        if have_medium:
            return
        self.app.push_screen(MediumModelScreen(),
                             callback=lambda r: self._on_medium_choice(r, prev))

    def _on_medium_choice(self, result, prev) -> None:
        from textual.widgets import Select
        if result == 'install':
            self.on_action('save')          # persist inputs, download medium, then time
        else:
            self.query_one('#aligner', Select).value = prev   # revert; nothing downloaded

    def _on_timing_done(self, rc: int) -> None:
        # user-reported crash (2026-11-21): the job can finish after the user left this screen
        # (e.g. entering step 4 mid-job) — then the widgets are gone from the DOM and
        # query_one raises NoMatches. Guard on DOM presence, not is_mounted (stays True).
        if not self.query('#timing-spinner'):
            return
        # Task 17: job finished — hide spinner/bar, show the log with the result
        from textual.widgets import LoadingIndicator, ProgressBar, RichLog
        self.query_one('#timing-spinner', LoadingIndicator).display = False
        self.query_one('#timing-progress', ProgressBar).display = False
        self.query_one('#timing-stage', Static).display = False
        self.query_one('#timing-log', RichLog).display = True
        """Task 5 (A5): the prepare-only job is observed via run_command's on_finish (called
        on the UI thread). rc 0 -> report the saved counts; else surface the named error
        line from the job log (e.g. 'missing dependency: transcript …')."""

        from textual.widgets import RichLog
        pd = getattr(self.app, 'project_dir', None)
        if rc == 0 and pd:
            try:
                timing = load_json(os.path.join(pd, 'timing.json'))
                model = load_json(os.path.join(pd, 'transcript_model.json'))
                from .. import project as project_mod
                ch, pg, src = project_mod.chapter_page_counts(pd)
                ch = ch if ch is not None else len(model['sections'])
                label = f'{ch} chapter' + ('s' if ch != 1 else '')
                if pg:
                    label += f' · {pg} pages (source {src})'
                self.query_one('#status', Static).update(
                    f'timings saved — {len(model["words"])} words, {label}, '
                    f'engine {timing["method"]}')
                self.query_one('#error', Static).update('')
                self._update_wpm_indicator()
                self._sync_render_text()   # 0.10.0 Task 4.2: timings now fresh -> render-now enabled
                return
            except Exception as e:
                self.query_one('#error', Static).update(f'error: {e}')
                self.query_one('#status', Static).update('')
                return
        # the wrapper captured the named line (log lines can land after on_finish)
        named = getattr(self, '_timing_log_wrap', None)
        msg = named.last_named if named and named.last_named else f'failed (exit {rc})'
        self.query_one('#error', Static).update(msg)
        self.query_one('#status', Static).update('')

    def _update_engine_status(self):
        """Task 18 (B4): the engine line shows the app's live model_state (self-install)."""
        if not self.query('#engine-status'):
            return
        self.query_one('#engine-status', Static).update(self.app._engine_line())
        menu = self.query_one('#actions')
        failed = self.app.model_state.startswith('failed:')
        menu.set_hidden('retry-model', not failed)   # 0.10.0 Task 4.2: hidden until failure
        if failed:
            menu.set_enabled('retry-model', True)

    def _sync_render_text(self):
        """0.10.0 Task 4.2: 'Render now — text animations only' is enabled only while the
        saved timings are still fresh for the current inputs."""
        if not self.query('#actions'):
            return
        pd = getattr(self.app, 'project_dir', None)
        fresh = False
        if pd:
            from .. import align
            from .. import project as project_mod
            try:
                fresh = align.timing_is_fresh(pd, project_mod.load(pd))
            except Exception:
                fresh = False
        self.query_one('#actions').set_enabled('render-text', fresh)

    def on_screen_resume(self):
        super().on_screen_resume()
        self._update_engine_status()   # re-check the hidden retry row on resume
        self._sync_render_text()

    def on_action(self, action_id):
        if action_id == 'retry-model':
            if getattr(self, '_retry_model', 'base') == 'medium':
                # 0.9.0 final review: a failed MEDIUM download retries medium (then timings), not base
                self._download_medium_then_time(self.require_project())
                return
            # Task 18 (B4): retry the failed self-install
            from .. import align_whisper
            self.app.model_state = 'downloading 0%'
            self._update_engine_status()
            mdir = os.environ.get('MP_MODELS_DIR') or os.path.join(
                os.path.expanduser('~'), '.cache', 'motion-pipeline', 'models')

            def _dl():
                try:
                    align_whisper.ensure_model(
                        mdir,
                        progress=lambda d, t: self.app.call_from_thread(
                            self.app._set_model_state, f'downloading {round(d / max(t, 1) * 100)}%'))
                    self.app.call_from_thread(self.app._set_model_state, 'ready')
                except Exception as e:
                    self.app.call_from_thread(self.app._set_model_state, f'failed: {e}')

            self.run_worker(_dl, thread=True, exclusive=True, name='model-download')
            return
        if action_id == 'render-text':
            # 0.10.0 Task 4.2: save the text animation choice, then jump to the render step
            import json

            from textual.widgets import Select

            from .. import project as project_mod
            try:
                pd = self.require_project()
                if getattr(self, '_load_error', None):
                    raise ValueError(self._load_error)
                p = project_mod.load(pd)
                p['text_style'] = self.query_one('#text-style', Select).value
                project_mod.save(pd, p)
            except (ValueError, json.JSONDecodeError) as e:
                self.query_one('#error', Static).update(f'error: {e}')
                return
            # 0.11.5: this route IS the text-only render — the render screen arrives ticked
            self.app.goto_step('render', text_only=True)
            return
        if action_id != 'save':
            return
        import json

        from textual.widgets import Input, Select

        from .. import project as project_mod
        try:
            pd = self.require_project()
            if getattr(self, '_load_error', None):
                # Task 6 (X2): refuse to save over a project.json we could not read
                raise ValueError(self._load_error)
            pj = os.path.join(pd, 'project.json')
            p = project_mod.load(pd) if os.path.isfile(pj) else project_mod.default_project(os.path.basename(pd))
            p['transcript'] = self.query_one('#transcript', Input).value.strip()
            p['vo'] = self.query_one('#vo', Input).value.strip() or None
            if not p['vo']:
                raw_wpm = self.query_one('#wpm', Input).value.strip()
                # B4: with a VO the wpm is measured, not read; an emptied field keeps the saved value
                p['wpm'] = int(raw_wpm) if raw_wpm else p.get('wpm', 140)
            p['language'] = self.query_one('#language', Select).value
            p['aligner'] = self.query_one('#aligner', Select).value
            p['text_style'] = self.query_one('#text-style', Select).value   # 0.10.0 Task 4.2
            project_mod.save(pd, p)
            self._update_engine_status()   # 0.10.0 Task 4.1: engine line names the model just saved
            from .. import align_whisper
            if p['aligner'] == 'whisper-medium' and not align_whisper.find_engine('medium'):
                if not getattr(self, '_medium_dl', False):
                    self._download_medium_then_time(pd)   # 0.9.0 Task W: fetched only when chosen
                return   # a running download queues the timings itself (_done) — Review Focus 5
            self._start_timing(pd)
        except (ValueError, json.JSONDecodeError) as e:
            self.query_one('#error', Static).update(f'error: {e}')

    def _download_medium_then_time(self, pd):
        """Fetch ggml-medium.bin (sha256-pinned, ~1.5 GB) with the engine line showing progress,
        then compute timings; a failed download shows the error and computes nothing."""
        from .. import align_whisper
        self._retry_model = 'medium'   # "Retry speech model download" now means this download
        self._medium_dl = True   # 0.10.0 Task 4.2: Save mid-download must not start a second one
        app = self.app   # the screen may be detached when the download ends (self.app would
                         # raise NoActiveAppError) — jobs outlive screens, so hold the app
        self.app.model_state = 'medium downloading 0%'
        self._update_engine_status()
        self.query_one('#status', Static).update('saving inputs… downloading the whisper medium model…')
        mdir = os.environ.get('MP_MODELS_DIR') or os.path.join(
            os.path.expanduser('~'), '.cache', 'motion-pipeline', 'models')

        def _done():
            self._retry_model = 'base'
            self._medium_dl = False
            app._set_model_state('ready')
            if not self.query('#actions'):
                return                 # job-done on a removed screen (B2)
            self._start_timing(pd)

        def _dl_fail(e):
            if not self.query('#actions'):
                return                 # job-done on a removed screen (B2)
            self.query_one('#error', Static).update(f'error: whisper medium download failed: {e}')

        def _dl():
            try:
                align_whisper.ensure_model(
                    mdir, model='medium',
                    progress=lambda d, t: app.call_from_thread(
                        app._set_model_state, f'medium downloading {round(d / max(t, 1) * 100)}%'))
                app.call_from_thread(_done)
            except Exception as e:
                self._medium_dl = False
                app.call_from_thread(app._set_model_state, f'failed: whisper medium: {e}')
                app.call_from_thread(_dl_fail, e)

        app.run_worker(_dl, thread=True, exclusive=True, name='model-download')

    def _start_timing(self, pd):
        # Task 5 (A5): compute timings in a job (prepare-only) via jobs.run_command so the
        # output streams into #timing-log and the exit code is OBSERVED (on_finish) — the
        # graphics step gates on the result
        from textual.widgets import LoadingIndicator, ProgressBar, RichLog
        log = self.query_one('#timing-log', RichLog)
        spinner = self.query_one('#timing-spinner', LoadingIndicator)
        bar = self.query_one('#timing-progress', ProgressBar)
        stage = self.query_one('#timing-stage', Static)
        spinner.display = True       # spinner + bar replace the log area while the job runs
        bar.display = True
        stage.display = True
        bar.update(total=100, progress=0)
        stage.update('starting…')
        self._timing_log_wrap = _ProgressLog(log, bar, stage)
        self._timing_job = run_command(
            self.app,
            self.app.prepare_cmd(pd),
            self._timing_log_wrap,
            on_finish=self._on_timing_done)
        self.query_one('#status', Static).update('saving inputs… computing timings…')


class RenderScreen(_RenderScreenBase):
    TITLE = 'Full render (all variants)'
    ACTIONS: ClassVar[list] = [('run', 'Render'), ('cancel', 'Cancel'), ('open', 'Open output in Finder'),
               ('xml', 'Reveal Premiere XML in Finder'),
               ('setup', 'Install render toolchain'), ('remux', 'Re-mux audio (no re-render)')]
    OUT_PLACEHOLDER = '<project>/renders/<variant>'

    def command(self):
        return self.app.full_render_cmd()

    def _check_export_choice(self, cmd):
        """0.8.13: masters made differently -> ask Overwrite / Keep both before starting."""
        from .. import exports
        from .. import project as project_mod
        pd = self.app.project_dir
        try:
            variants = project_mod.load(pd)['variants']
        except Exception:
            variants = ['default']
        labels, version, variant = [], None, 'default'
        for v in variants:
            st = exports.state(pd, v)
            if st.has_masters and st.changed:
                variant, version = v, st.version
                for l in st.changed:
                    if l not in labels:
                        labels.append(l)
        if not labels:
            return True
        self._pending_cmd = list(cmd)
        self.app.push_screen(ExportChoiceScreen(variant, version, labels),
                             callback=self._on_export_choice)
        return False

    def _on_export_choice(self, choice):
        if choice:
            self._start_job(self._pending_cmd + ['--' + choice])

    def open_target(self):
        """Multiple variants render into <project>/renders/<variant>/ — open the renders ROOT;
        a single variant opens its own (latest _vN) folder."""
        if self.outdir():
            return self.outdir()
        pd = self.app.project_dir
        try:
            from .. import project as project_mod
            variants = project_mod.load(pd)['variants']
        except Exception:
            variants = ['default']
        renders = os.path.join(pd, 'renders')
        if len(variants) > 1:
            return renders
        from .. import exports
        return exports.latest(pd, variants[0] if variants else 'default')[0]

    def xml_targets(self):
        """The Premiere XML of each variant's LATEST export (render_cli writes
        <variant><_vN>_sequence.xml into that folder; a custom output dir holds one per variant)."""
        import glob

        from .. import exports
        from .. import project as project_mod
        pd = self.app.project_dir
        try:
            variants = project_mod.load(pd)['variants'] or ['default']
        except Exception:
            variants = ['default']
        out = self.outdir()
        if out:
            dirs = [out] if len(variants) == 1 else [os.path.join(out, v) for v in variants]
        else:
            dirs = [exports.latest(pd, v)[0] for v in variants]
        return [x for d in dirs for x in sorted(glob.glob(os.path.join(glob.escape(d), '*_sequence.xml')))]


class FirstRunScreen(SubmenuScreen):
    """Asked once: where projects live (remembered in ~/.config/motion-pipeline). Never inside
    the installed package — Homebrew replaces it on every upgrade."""

    def compose(self):

        from .. import config
        with Vertical(classes='panel'):
            yield Static('motion-pipeline — where should your projects live?', classes='title')
            yield Static('Chosen once and remembered; change it later in step 0. '
                         'Drop a folder from Finder to paste its path.', classes='subtitle')
            yield PathInput(id='root', value=config.projects_root() or config.SUGGESTED_ROOT,
                            accepts_dirs=True)
            yield ActionMenu([('save', 'Use this folder'), ('quit', 'Quit')], id='actions')
            yield Static('', id='error', classes='feedback-error')
            yield Static("Enter in the path field or on \"Use this folder\" confirms · ↑↓ move · q quit", classes='hint')

    def on_paste(self, event):
        # same drop routing as every submenu (spec A2): a Finder drop on a non-input widget
        # (e.g. the action list) lands in #root
        from textual.widgets import Input

        from .base import route_drop
        if isinstance(self.focused, Input):
            return
        target = route_drop(self, event.text)
        if target is None:
            return
        event.stop()
        target.focus()
        target.post_message(type(event)(event.text))

    def on_input_submitted(self, event):
        # Enter in the path field confirms, same as 'Use this folder' (keyboard-only users)
        if event.input.id == 'root':
            event.stop()
            self._save()

    def on_action_menu_chosen(self, event):
        if event.action_id == 'quit':
            self.app.action_quit_app()   # 0.8.10: asks first when a render is running
            return
        self._save()

    def _save(self):
        from textual.widgets import Input

        from .. import config
        try:
            config.set_projects_root(self.query_one('#root', Input).value)
        except (ValueError, OSError) as e:
            self.query_one('#error', Static).update(f'error: {e}')
            return
        if len(self.app.screen_stack) > 2:
            self.app.pop_screen()
        else:
            scr = self.app.SCREENS['project']()  # land in step 0, not Home (0.5.2)
            scr.root_entry = True
            self.app.switch_screen(scr)


class MenuApp(MenuAppBase):
    CSS = MenuAppBase.CSS + OVERLAY_CSS   # 0.8.13: dimmed screen + overlay boxes
    SCREENS: ClassVar[dict] = {}  # filled in on_mount to avoid import cycles

    def graphics_step_enabled(self):
        """Task 21 gate: the 'Add motion graphics' step needs fresh saved timings."""
        pd = getattr(self, 'project_dir', None)
        if not pd:
            return False
        from .. import align
        from .. import project as pm
        try:
            return align.timing_is_fresh(pd, pm.load(pd))
        except Exception:
            return False

    def goto_step(self, step_id: str, text_only: bool = False) -> None:
        """'Continue to …' row (0.10.0 Task 2): leave the current submenu so Back from the
        target lands on the main menu — pop down to the MenuScreen when one is on the stack,
        else push one (the root-entry project screen has none yet). text_only=True asks the
        render screen to arrive with 'Text only' already ticked (0.11.5: the text-only render
        action on the design/inputs steps)."""
        self._pending_text_only = bool(text_only)
        menu = next((s for s in reversed(self.screen_stack) if isinstance(s, MenuScreen)), None)
        if menu is None:
            self.push_screen(MenuScreen())
        else:
            while self.screen is not menu:
                self.pop_screen()
        self.push_screen(self.SCREENS[step_id]())

    def __init__(self, test_render_cmd=None, full_render_cmd=None, test_prepare_cmd=None):
        super().__init__()
        self._test_cmd = test_render_cmd
        self._full_cmd = full_render_cmd
        self._prepare_cmd = test_prepare_cmd
        self.project_dir = None
        self.model_state = 'ready'   # 'ready' | 'downloading <pct>%' | 'failed: <msg>' | 'no whisper-cli'

    def _set_model_state(self, state):
        self.model_state = state
        for scr in self.screen_stack:
            if scr.query('#engine-status'):
                scr.query_one('#engine-status', Static).update(self._engine_line())
            menus = scr.query('#actions')
            if menus:
                menu = menus.first()
                if any(aid == 'retry-model' for aid, _ in menu.actions):
                    failed = state.startswith('failed:')
                    menu.set_hidden('retry-model', not failed)   # 0.10.0 Task 4.2: hidden until failure
                    if failed:
                        menu.set_enabled('retry-model', True)

    def _engine_line(self):
        """Task 18 (B4): the engine line shows the live model state."""
        st = self.model_state
        if st == 'no whisper-cli':
            return 'speech engine not installed — brew install whisper-cpp, or restart the app to self-install'
        if st == 'ready':
            from .. import align_whisper
            medium = False
            try:   # 0.9.0: name the model THIS project aligns with
                from .. import project as project_mod
                medium = bool(self.project_dir) and project_mod.load(self.project_dir).get('aligner') == 'whisper-medium'
            except (ValueError, OSError):
                pass
            try:
                eng = align_whisper.find_engine('medium') if medium else align_whisper.find_engine()
            except ValueError:
                eng = None
            if eng:
                return f'speech model: {os.path.basename(eng[1])} (found)'
            if medium:
                return 'speech model: whisper medium not downloaded yet — Save inputs to download it'
            return 'speech model: ggml-base.bin (found)'
        return f'speech model: {st}'   # downloading N% / failed: …

    def prepare_cmd(self, pd):
        import sys
        if self._prepare_cmd:
            return list(self._prepare_cmd)
        return [sys.executable, '-P', '-m', 'motion_pipeline.render_cli',
                '--project', pd, '--prepare-only']

    def _cli(self, mode):
        import sys
        if not self.project_dir:
            return ['bash', '-c', 'echo "no project open — create or load one in step 0 first" >&2; exit 2']
        return [sys.executable, '-m', 'motion_pipeline.render_cli', '--project', self.project_dir,
                '--mode', mode]

    def test_render_cmd(self):
        return list(self._test_cmd) if self._test_cmd else self._cli('test')

    def full_render_cmd(self):
        return list(self._full_cmd) if self._full_cmd else self._cli('full')

    def default_out(self):
        from .. import exports
        return exports.latest(self.project_dir or '.', 'default')[0]

    def on_mount(self) -> None:
        from .. import config
        # 2026-11-22 (user report: launch slow): import screen modules lazily on first push —
        # only the launch screen is needed at startup, the rest load when their menu row is drawn
        # 'zones'/'bgtest' stay wired though their menu rows are gone (0.10.0 Task 3):
        # reviving one is a one-line STEPS change
        self.SCREENS = {
            'menu': MenuScreen,  # same module as the app — free
            'project': lambda: __import__('motion_pipeline.tui.project_screen', fromlist=['ProjectScreen']).ProjectScreen(),
            'colours': lambda: __import__('motion_pipeline.tui.colours_screen', fromlist=['ColoursScreen']).ColoursScreen(),
            'fonts': lambda: __import__('motion_pipeline.tui.fonts_screen', fromlist=['FontsScreen']).FontsScreen(),
            'zones': lambda: __import__('motion_pipeline.tui.zones_screen', fromlist=['ZonesScreen']).ZonesScreen(),
            'bgtest': lambda: __import__('motion_pipeline.tui.app', fromlist=['BgTestScreen']).BgTestScreen(),
            'inputs': lambda: __import__('motion_pipeline.tui.app', fromlist=['InputsScreen']).InputsScreen(),
            'design': lambda: __import__('motion_pipeline.tui.design_screen', fromlist=['DesignScreen']).DesignScreen(),
            'graphics': lambda: __import__('motion_pipeline.tui.graphics_screen', fromlist=['GraphicsScreen']).GraphicsScreen(),
            'render': lambda: __import__('motion_pipeline.tui.app', fromlist=['RenderScreen']).RenderScreen(),
        }
        last = config.last_project() if self.project_dir is None else None
        if config.projects_root() is None:
            scr = FirstRunScreen()
            self.push_screen(scr)
        else:
            # 0.5.2: always launch in step 0 (New / load project) — every setting depends on a
            # saved project; Home is reached from there via the 'Home' row.
            scr = self.SCREENS['project']()
            scr.root_entry = True
            self.push_screen(scr)
        # user requirement 2026-11-22: anything loading >100 ms shows a loading animation where
        # the content lands — the initial launch shows it immediately (free-agents pattern)
        def _launch_loader():
            scr.start_loading(text='loading…', immediate=True)
            scr.set_timer(0.8, scr.stop_loading)   # visible through launch, then hidden
        scr.call_after_refresh(_launch_loader)
        if last:   # part 2: restoring the last project goes through the ONE activation point
            from .activation import activate_project
            try:
                activate_project(self, last, then=getattr(scr, 'refresh_from_project', None))
            except (ValueError, OSError):
                pass   # too new / invalid: not activated; picking it in step 0 shows why
        # 0.8.16 (user): warm the free-agents inventory for 'Add motion graphics' in the
        # background — only AFTER the first screen is drawn, so its launch never waits on it
        from .. import free_agents
        scr.call_after_refresh(lambda: free_agents.prefetch())
        # Task 18 (B4): the speech model installs itself on first launch (sha256-pinned);
        # the whisper-cli binary self-installs too when Homebrew is absent (2026-11-22)
        from .. import align_whisper
        try:
            cli = align_whisper.find_cli()
            eng = align_whisper.find_engine()
        except ValueError:
            cli = eng = None
        if eng:
            self.model_state = 'ready'
        else:
            self.model_state = 'downloading 0%'
            mdir = os.environ.get('MP_MODELS_DIR') or os.path.join(
                os.path.expanduser('~'), '.cache', 'motion-pipeline', 'models')

            def _dl():
                try:
                    if not cli:
                        # non-Homebrew fallback: build/fetch whisper-cli into the user cache
                        align_whisper.ensure_cli(
                            progress=lambda s: self.call_from_thread(
                                self._set_model_state, f'installing speech engine… ({s})'))
                    align_whisper.ensure_model(
                        mdir,
                        progress=lambda d, t: self.call_from_thread(
                            self._set_model_state, f'downloading {round(d / max(t, 1) * 100)}%'))
                    self.call_from_thread(self._set_model_state, 'ready')
                except Exception as e:
                    self.call_from_thread(self._set_model_state, f'failed: {e}')

            self.run_worker(_dl, thread=True, exclusive=True, name='model-download')
