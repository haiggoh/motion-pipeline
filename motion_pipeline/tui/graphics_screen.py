"""graphics_screen.py — the "Add motion graphics" step (plan Task 23 / M5): live instructions,
status line, hand-off actions, and — only when free-agents is detected — the model/effort
Selects plus the free-session launcher row."""
import os
import subprocess
import sys
from typing import ClassVar

from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import RichLog, Select, Static

from .. import claude_session, free_agents, playbook
from ..util import kit_labels, load_json
from .base import ActionMenu, SubmenuScreen, show_path
from .jobs import run_command

EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max')


def _pbcopy(text):
    p = subprocess.Popen(['pbcopy'], stdin=subprocess.PIPE)
    p.communicate(text.encode())


class GraphicsScreen(SubmenuScreen):
    TITLE = 'Add motion graphics'
    ACTIONS: ClassVar[list] = [('reveal', 'Show the project folder in Finder'),
               ('copy', 'Copy the hand-off prompt'), ('check', 'Check AI graphics')]
    # 0.11.5 (user): the launch-surface switch is a REAL ROW above the body — arrow keys + Enter,
    # click, hover, and never dim. A muted keyboard-only hint line read as inert text and the
    # desktop option went unnoticed.
    ACTIONS_ABOVE_LIST: ClassVar[list] = [('surface', '')]   # label built per instance (see below)

    # 0.9.1 Task 8: a Horizontal defaults to height 1fr, so inside #fa-slot (height:auto) the bar
    # stretched to fill the screen and pushed the paid route + instructions off-screen
    # the surface row is one row and no blank line under it: this screen is tuned to fit
    # 80x24 (test_menu_ux) and every row counts
    CSS = '#fa-slot { height: auto; }\n#fa-bar, #cl-bar { height: auto; }'
    CSS += '#actions-above-list { height: 1; }\n.action-gap { display: none; }'
    # first focus as before the paid row existed: the free model picker when shown, else the actions
    AUTO_FOCUS = '#fa-model, #actions'
    # `t` stays as the power-user shortcut over the same row; the wording comes from the
    # vendored lib/spawn/labels.json (key surface_toggle) — never re-typed.
    # 2026-12-14: binary toggle — 'auto' opens Claude Code in the CURRENT terminal (Terminal/
    # Herdr/any tty — exactly the 0.11.0 behavior), 'desktop' forces the 3p Claude Desktop app
    LAUNCH_TOGGLE_SURFACES = ('auto', 'desktop')
    BINDINGS: ClassVar[list] = [*SubmenuScreen.BINDINGS,
                                Binding('t', 'surface_toggle', 'Switch launch surface',
                                        show=False)]

    def actions_above_list(self):
        # the row's label carries the CURRENT surface, so it must be built per instance
        return [('surface', self._surface_prompt())]

    def compose(self):
        # 0.8.16: the inventory (3-8 s) loads off the UI thread — prefetched at startup, shared
        # here; a finished result fills the section at once, otherwise a loader shows until it lands
        self._fa, self._fa_models, self._fa_error = None, [], ''
        self._surface = 'auto'
        self._fa_future = free_agents.load_async()
        self._fa_loaded = self._fa_future.done()
        if self._fa_loaded:
            self._fa, self._fa_models, self._fa_error = self._result(self._fa_future)
        yield from super().compose()

    @staticmethod
    def _result(fut):
        try:
            return fut.result()
        except Exception as e:
            return None, [], str(e)

    def _fa_widgets(self):
        from textual.widgets import Button
        if self._fa is not None:
            models = self._fa_models
            top = models[0]['alias'] if models else ''  # '(no keyed models)' option; Select.BLANK is False in Textual 8 (PR #7)
            yield Horizontal(
                Select([(m['display'], m['alias']) for m in models] or [('(no keyed models)', '')],
                       id='fa-model', value=top, classes='variant-select'),
                Select([(e, e) for e in EFFORTS],
                       id='fa-effort', value='max', classes='variant-select'),
                Button('Start free AI session', id='fa-launch'),   # rounded frame via #fa-launch CSS
                id='fa-bar')
            yield Static('Recommended — runs on free inference. '
                         'Launches a free AI session in a new Terminal window for this project — '
                         'it reads the playbook, asks about the style, and only adds files in '
                         'ai_graphics/.', id='fa-desc', classes='muted')
        else:
            why = f' ({self._fa_error})' if self._fa_error else ''
            yield Static('free-agents is not installed — install it from '
                         'github.com/haiggoh/free-agents to run this step on free inference'
                         f'{why}.', id='fa-install-hint', classes='muted')

    def _paid_widgets(self):
        from textual.widgets import Button
        if claude_session.available():
            yield Horizontal(
                Select(list(claude_session.MODELS), id='cl-model', value='opus', classes='variant-select'),
                Select([(e, e) for e in EFFORTS], id='cl-effort', value='max', classes='variant-select'),
                Button('Start Claude session', id='cl-launch'),
                id='cl-bar')
            yield Static('Opens a Claude session in a new Terminal window for this project — '
                         'uses your Claude account.', classes='muted')
        else:
            yield Static('Claude Code is not installed — get it from claude.com/claude-code to '
                         'run this step with Claude.', id='cl-install-hint', classes='muted')

    async def _await_fa(self, fut, only_if_changed=False):
        import asyncio
        try:
            # shield: a cancelled worker must not cancel the SHARED future through wrap_future (0.8.19)
            res = await asyncio.shield(asyncio.wrap_future(fut))
        except Exception as e:
            res = None, [], str(e)
        def key(fa, ms, err):   # the INSTALL counts too: same models from a new cache dir must swap
            inst = None if fa is None else (getattr(fa, 'root', id(fa)), getattr(fa, 'launcher', None))
            return (inst, ms, err)
        if only_if_changed and key(*res) == key(self._fa, self._fa_models, self._fa_error):
            return
        self._fa, self._fa_models, self._fa_error = res
        slot = self.query_one('#fa-slot', Vertical)
        await slot.remove_children()
        await slot.mount(*self._fa_widgets())
        self._fa_loaded = True
        self.stop_loading()

    def compose_body(self):
        pd = getattr(self.app, 'project_dir', None)
        n_words = n_sections = None
        if pd and os.path.isfile(os.path.join(pd, 'transcript_model.json')):
            m = load_json(os.path.join(pd, 'transcript_model.json'))
            n_words, n_sections = len(m.get('words', [])), len(m.get('sections', []))
        # 0.11.5 (user): the surface line sits at the TOP — it is the screen's mode switch and
        # must be the first thing read, never buried between the route blocks (60/30/10: the
        # line is the one control that changes where every launch below it lands)
        yield from ()   # the surface switch is the row above (ACTIONS_ABOVE_LIST), not a body line
        # paid route first (0.11.5 user request): the Claude models the project normally uses
        yield Static('Paid Claude session:', classes='route-head')
        yield from self._paid_widgets()
        # Free-Agents route below it: free lanes, dropdowns + launch
        yield Static('Free-Agents Route:', classes='route-head')
        with Vertical(id='fa-slot'):
            if self._fa_loaded:
                yield from self._fa_widgets()
        # 0.11.5: the manual-route head is gone — its text opens the instructions, so the
        # whole screen still fits 80x24 WITH the surface row above (test_menu_ux fit gate)
        if n_words is None:
            text = '(no project open — pick one in step 0 first)'
        else:
            from .. import project as project_mod
            ch, pg, src = project_mod.chapter_page_counts(pd)
            ch = ch if ch is not None else n_sections
            label = f'{ch} chapter' + ('s' if ch != 1 else '')
            if pg:
                label += f' · {pg} pages'
            from .. import align
            state = ('saved' if align.timing_is_fresh(pd) else
                     'out of date — re-run step 3 so graphics attach to the current timings')
            text = (
                f'Manual route (any external model) — give your AI this project folder:\n'
                f'{show_path(str(pd))}\n'
                f'1. Your timings are {state} ({n_words} words, {label}).\n'
                '2. A new VO take re-times the graphics automatically.\n'
                '3. "Copy the hand-off prompt" copies the AI\'s starting prompt.\n'
                '4. The AI adds files only in ai_graphics/; then "Check AI graphics", then render.')
        yield Static(text, id='instructions')
        yield Static('', id='status', classes='feedback')
        yield Static('', id='error', classes='feedback-error')

    def compose_after_actions(self):
        yield RichLog(id='log', wrap=True, markup=False, classes='joblog', min_width=0)

    def on_mount(self):
        pd = getattr(self.app, 'project_dir', None)
        if pd and os.path.isfile(os.path.join(pd, 'project.json')):
            try:
                playbook.write_playbook(pd)  # menu-owned: regenerated on every visit to the step
            except Exception:  # noqa: S110 — deliberate: playbook regeneration failure is non-fatal here
                pass
        has_graphics = bool(pd) and os.path.isdir(os.path.join(pd, 'ai_graphics'))
        self.query_one('#actions', ActionMenu).set_enabled('check', has_graphics)  # 0.10.0: dim without ai_graphics/
        self.refresh_status()
        if self._fa_loaded:   # shown from the last run; refresh for a key added since (swap only if changed)
            self.run_worker(self._await_fa(free_agents.load_async(refresh=True), only_if_changed=True),
                            group='free-agents', exclusive=True)
        else:
            self.start_loading('loading free models…', immediate=True)
            self.run_worker(self._await_fa(self._fa_future), group='free-agents', exclusive=True)

    def playbook_path(self):
        return os.path.join(self.require_project(), playbook.OUT_NAME)

    def refresh_status(self):
        try:
            pd = self.require_project()
        except ValueError:
            return
        try:
            from .. import ai_layer
            mp = os.path.join(pd, 'transcript_model.json')
            words = load_json(mp)['words'] if os.path.isfile(mp) else []
            entries = ai_layer.load_manifest(pd, words)
            n_sfx = sum(len(g.get('sfx', [])) for g in entries)
            self.query_one('#status', Static).update(
                f'AI graphics: {len(entries)} declared, {n_sfx} sound effects — OK')
        except Exception as e:
            self.query_one('#status', Static).update(f'AI graphics: {e}')

    def hand_off_prompt(self):
        return free_agents.FIRST_PROMPT.format(playbook=self.playbook_path())

    def _surface_text(self):
        """The row prompt: shared wording from the vendored labels.json, never re-typed.
        The row carries the current surface, so a relabel IS the state display."""
        return kit_labels()['surface_toggle'].format(current=self._surface, key='t')

    def _surface_prompt(self):
        """The action row's label — same wording, prefixed so it reads as a control."""
        return f'Launch surface — {self._surface_text()}'

    def action_surface_toggle(self):
        i = self.LAUNCH_TOGGLE_SURFACES.index(self._surface)
        self._surface = self.LAUNCH_TOGGLE_SURFACES[(i + 1) % len(self.LAUNCH_TOGGLE_SURFACES)]
        for menu in self.query('#actions-above-list'):
            menu.replace_option_prompt('surface', self._surface_prompt())

    def on_action(self, action_id):
        if action_id == 'surface':
            self.action_surface_toggle()   # the row above the body: same switch as `t`
        elif action_id == 'reveal':
            subprocess.Popen(['open', '-R', self.require_project()])
        elif action_id == 'copy':
            _pbcopy(self.hand_off_prompt())
            self.query_one('#status', Static).update('hand-off prompt copied to the clipboard')
        elif action_id == 'check':
            pd = self.require_project()
            self.query_one('#status', Static).update('checking ai_graphics…')
            self.worker = run_command(
                self.app, [sys.executable, '-P', '-m', 'motion_pipeline.render_cli',
                           '--check-graphics', pd],
                self.query_one('#log', RichLog),
                on_finish=self._check_graphics_done)

    def _check_graphics_done(self, rc):
        if not self.query('#actions'):
            return                     # job-done on a removed screen (B2)
        self.query_one('#status', Static).update(
            f'check-graphics exit {rc}' + (' — OK' if rc == 0 else ' — problems above'))

    def on_button_pressed(self, event) -> None:
        if getattr(event.button, 'id', None) == 'fa-launch':
            self._launch_free()
        elif getattr(event.button, 'id', None) == 'cl-launch':
            self._launch_paid()

    def _launch_paid(self):
        from textual.widgets import Button
        btn = self.query_one('#cl-launch', Button)
        if btn.disabled:          # one launch in flight at a time
            return
        try:
            project, prompt = self.require_project(), self.hand_off_prompt()
        except ValueError as e:
            self.query_one('#error', Static).update(str(e))
            return
        model = self.query_one('#cl-model', Select).value
        effort = self.query_one('#cl-effort', Select).value
        btn.disabled = True
        self.query_one('#error', Static).update('')
        self.query_one('#status', Static).update('opening a Claude session…')
        # screen-owned: Textual cancels it if the user leaves, so the result never hits a gone screen
        self.run_worker(self._run_paid(model, effort, project, prompt), group='claude-session')

    async def _run_paid(self, model, effort, project, prompt):
        import asyncio
        try:
            ok, status = await asyncio.to_thread(claude_session.launch, model, effort, project,
                                                 prompt, surface=self._surface)
        except Exception as e:   # the screen shows it instead of staying disabled forever
            ok, status = False, f'could not open a Claude session ({e})'
        from textual.widgets import Button
        self.query_one('#status' if ok else '#error', Static).update(status)
        if not ok:
            self.query_one('#status', Static).update('')
        self.query_one('#cl-launch', Button).disabled = False

    def _launch_free(self):
        fa = self._fa
        if fa is None:
            return
        alias = self.query_one('#fa-model', Select).value
        effort = self.query_one('#fa-effort', Select).value
        if not alias:
            self.query_one('#error', Static).update('no keyed free model available — set its API key first')
            return
        display = next((m['display'] for m in self._fa_models if m['alias'] == alias), alias)
        try:
            free_agents.launch(fa, alias, effort, self.require_project(), self.playbook_path(),
                               surface=self._surface)
        except RuntimeError as e:
            self.query_one('#error', Static).update(str(e))
            return
        self.query_one('#status', Static).update(
            f'free AI session opening ({self._surface}, {display}) — answer its questions there')
