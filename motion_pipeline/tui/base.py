"""base.py — shared submenu behaviour: csl-style terminal-native CSS + Back-without-saving.

Style copied from csl (free-agents session_picker.py, 2026-11-09): every surface uses
`ansi_default` so the terminal's own background/theme shows through (no painted grey),
inputs get a symmetric `round ansi_bright_black` frame, highlights are text-colour only.
Menu grammar: the main menu numbers its steps; submenu rows are unnumbered (0.10.0), `b` = Back
to main menu WITHOUT saving, `q` = Quit.
"""
import os
from typing import ClassVar

from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.screen import Screen
from textual.widgets import Input, Label, LoadingIndicator, OptionList, Static
from textual.widgets.option_list import Option

from .terminal_driver import get_driver_class

from . import theme
from .theme import CSL_CSS, MP_THEME  # noqa: F401 — the look lives in theme.py; CSL_CSS re-exported


def show_path(p: str) -> str:
    """Abbreviate $HOME to ~ in feedback text."""
    home = os.path.expanduser('~')
    return '~' + p[len(home):] if p.startswith(home) else p


LOADING_DELAY_S = 0.1   # show a loader only when an op exceeds 100 ms (user, 2026-11-22)


class LoadingMixin:
    """Debounced loading indicator, ported from free-agents' session_picker pattern
    (_start_pending_op/_check_pending_op + frame animation): every submenu's panel carries a
    hidden .op-loader box (declared in compose, toggled here — never mounted dynamically,
    which Textual prunes); it appears only after LOADING_DELAY_S, or at once with
    immediate=True (startup). stop_loading() hides it when the op finishes."""

    def start_loading(self, text='loading…', immediate=False):
        boxes = self.query('.op-loader')
        if not boxes:
            return None
        box = boxes.first()
        if text:
            label = box.query('.op-loader-label')
            if label:
                label.first().update(text)
        box.display = bool(immediate)
        self._op_gen = getattr(self, '_op_gen', 0) + 1
        gen = self._op_gen

        def _show():   # re-query (the screen may re-compose) and honour a newer op/stop
            if getattr(self, '_op_gen', 0) != gen:
                return
            boxes = self.query('.op-loader')
            if boxes:
                boxes.first().display = True
        timer = None
        if not immediate:
            timer = self.set_timer(LOADING_DELAY_S, _show)
        self._op_loader_timer = timer
        return box

    def stop_loading(self):
        timer = getattr(self, '_op_loader_timer', None)
        if timer is not None:
            timer.stop()
            self._op_loader_timer = None
        self._op_gen = getattr(self, '_op_gen', 0) + 1   # invalidate queued _show callbacks
        boxes = self.query('.op-loader')
        if boxes:
            boxes.first().display = False


class MenuAppBase(LoadingMixin, App):
    """App with csl's terminal-native theme (ansi_default everywhere, ansi_color on)."""

    CSS = CSL_CSS
    # `b`/`q` as priority bindings: a focused Input still receives typed letters (Textual's
    # Input.check_consume_key wins over single-key bindings — verified 2026-11-10: typing
    # "abc" into a path field keeps the screen and the value).
    BINDINGS: ClassVar[list] = [Binding('b', 'back', 'Back to main menu (no save)', show=False, priority=True),
                Binding('q', 'quit_app', 'Quit', show=False, priority=True)]

    def __init__(self, **kwargs):
        kwargs.setdefault('ansi_color', True)
        # App.__init__ overwrites a class attribute (self.driver_class = driver_class or
        # self.get_driver_class()), so the Apple Terminal driver must come through the ctor.
        kwargs.setdefault('driver_class', get_driver_class())
        super().__init__(**kwargs)
        self.register_theme(MP_THEME)   # 0.9.2: stock widgets read its terminal-native variables
        self.theme = MP_THEME.name
        self.render_job = None     # the running render Job (jobs.run_command), else None
        self._pin_text = ''

    # 0.8.10: the pinned bottom bar. The app owns the state so the bar survives leaving the
    # render screen; every screen composes a #render-pin Static and syncs from here. The
    # 0.5 s timer also catches screens PUSHED after the render started (they never saw a
    # resume event), so no screen can show a silently-running render.
    def pin_render(self, job, text):
        self.render_job = job
        self._pin_text = text
        self._sync_pin()

    def pin_update(self, text):
        self._pin_text = text
        self._sync_pin()

    def pin_hide(self):
        self.render_job = None
        self._pin_text = ''
        self._sync_pin()

    def _sync_pin(self):
        for scr in self.screen_stack:
            pins = scr.query('#render-pin')
            if pins:
                w = pins.first()
                w.update(self._pin_text)
                w.set_class(bool(self._pin_text), '-on')

    async def action_back(self):
        # only a SUBMENU goes back; on the main menu `b` does nothing (v0.4.x popped the main
        # menu itself and left an empty screen). A root-entry screen (launched into step 0,
        # 0.5.2) has nothing behind it either.
        if isinstance(self.screen, SubmenuScreen) and not getattr(self.screen, 'root_entry', False):
            self.pop_screen()

    def action_quit_app(self):
        # 0.8.10: a running render must not be quit away silently (user report)
        if self.render_job:
            self.push_screen(QuitConfirmScreen())
        else:
            self.exit()


class ActionMenu(OptionList):
    """csl-style action rows, bare `Back` / `Quit` last. numbered=True (the main menu only)
    prefixes `N) ` and maps digit keys; submenus are unnumbered (0.10.0: numbers implied a
    mandatory order). spaced=True puts a blank (disabled, unselectable) row between items."""

    class Chosen(Message):
        def __init__(self, action_id: str):
            super().__init__()
            self.action_id = action_id

    BARE = ('back', 'quit', 'home')  # 'home' = the launch screen's way to the main menu

    def __init__(self, actions, spaced=False, first_number=1, nav_gap=1, numbered=True, **kwargs):
        # nav_gap=1 (D8 allows 1-2): 2 blank rows push the action rows off-screen at 80x24
        # on the inputs/project screens (ledgered ruling, plan Task 4)
        self.actions = list(actions)
        self._layout = (spaced, first_number, nav_gap, numbered)
        self._hidden = set()
        self._kept = {}   # id -> (disabled, prompt), carried across set_hidden() rebuilds
        super().__init__(*self._build_options(), **kwargs)

    def _build_options(self):
        spaced, first_number, nav_gap, numbered = self._layout
        self.numbers = {}
        opts = []
        n = first_number
        gap_done = False
        shown = [(aid, label) for aid, label in self.actions if aid not in self._hidden]
        for i, (aid, label) in enumerate(shown):
            if spaced and i:
                opts.append(Option(' ', disabled=True, id=f'_gap{i}'))
            if not gap_done and aid in self.BARE and nav_gap:
                for g in range(nav_gap):  # blank rows above the nav row (D8)
                    opts.append(Option(' ', disabled=True, id=f'_navgap{g}'))
                gap_done = True
            if aid in self.BARE or not numbered:
                opts.append(Option(label, id=aid))
            else:
                self.numbers[str(n)] = aid
                opts.append(Option(f'{n}) {label}', id=aid))
                n += 1
        return opts

    def set_hidden(self, action_id: str, hidden: bool) -> None:
        """Hide a row until it is needed (0.10.0: e.g. 'Retry speech model download' only after
        a failure). Rebuilds the rows in their declared order, keeping each row's disabled state,
        any replaced prompt and the highlighted row."""
        if (action_id in self._hidden) == hidden:
            return
        # a hidden row is not in self.options, so its state must outlive the call
        self._kept.update({o.id: (o.disabled, o.prompt) for o in self.options if o.id})
        keep = self._kept
        current = self.highlighted_option.id if self.highlighted_option is not None else None
        (self._hidden.add if hidden else self._hidden.discard)(action_id)
        opts = self._build_options()
        for o in opts:
            if o.id in keep and not o.id.startswith('_'):
                o.disabled = keep[o.id][0]
        self.clear_options()
        self.add_options(opts)
        for o in opts:
            if o.id in keep and not o.id.startswith('_'):
                self.replace_option_prompt(o.id, keep[o.id][1])
        ids = [o.id for o in opts]
        if current in ids:
            self.highlighted = ids.index(current)
        self._sync_pointer()

    def on_option_list_option_selected(self, event):
        event.stop()
        self.post_message(self.Chosen(event.option.id))

    def set_enabled(self, action_id: str, enabled: bool) -> None:
        (self.enable_option if enabled else self.disable_option)(action_id)
        self._sync_pointer()

    # Finger pointer (user 2026-11-30) only over a row that can actually be chosen: the blank
    # spacer rows and disabled actions keep the normal pointer, so the hand never promises a
    # click that does nothing. Textual reads styles.pointer up the ancestors (OSC 22).
    def _on_mouse_move(self, event) -> None:
        super()._on_mouse_move(event)
        self._sync_pointer()

    def _on_leave(self, _: events.Leave) -> None:   # param named like OptionList's own override
        super()._on_leave(_)
        self._sync_pointer()

    def _sync_pointer(self) -> None:
        idx = self._mouse_hovering_over
        live = idx is not None and 0 <= idx < self.option_count \
            and not self.get_option_at_index(idx).disabled
        shape = 'pointer' if live else 'default'
        if self.styles.pointer != shape:
            self.styles.pointer = shape
            if self.is_attached:
                self.screen.update_pointer_shape()



def cycle_prompt(head: str, value: str, width: int):
    """A csl cycle row's prompt: `head  ❮ value ❯`, the value centred in a cell `width` wide
    (the row's widest value, so the glyphs never jump); odd padding goes in front (csl rule)."""
    from rich.cells import cell_len
    from rich.text import Text
    pad = max(0, width - cell_len(value))
    left, right = pad - pad // 2, pad // 2
    return Text(f'{head}  {theme.CYCLE_LEFT} {" " * left}{value}{" " * right} {theme.CYCLE_RIGHT}')


class CycleMenu(ActionMenu):
    """ActionMenu whose cycle rows (ids in `cycle_ids`) step with Left/Right and with a click on
    a ❮/❯ glyph; Enter or a click elsewhere on the row selects it as usual (the screen steps +1)."""

    BINDINGS: ClassVar[list] = [Binding('left', 'cycle(-1)', show=False),
                                Binding('right', 'cycle(1)', show=False)]

    class Cycled(Message):
        def __init__(self, row_id: str, step: int):
            super().__init__()
            self.row_id, self.step = row_id, step

    def __init__(self, actions, cycle_ids=(), **kwargs):
        self.cycle_ids = set(cycle_ids)
        super().__init__(actions, **kwargs)

    def action_cycle(self, step: int) -> None:
        opt = self.highlighted_option
        if opt is not None and opt.id in self.cycle_ids:
            self.post_message(self.Cycled(opt.id, step))

    def _glyph_step(self, x: int, y: int):
        """-1 / +1 when (x, y) is on a drawn ❮ / ❯, else None — read from the rendered line, so
        padding and centring can never drift from the hit test."""
        from rich.cells import cell_len
        col = 0
        for seg in self.render_line(y):
            for ch in seg.text:
                w = cell_len(ch)
                if col <= x < col + max(w, 1):
                    return {theme.CYCLE_LEFT: -1, theme.CYCLE_RIGHT: 1}.get(ch)
                col += w
        return None

    async def _on_click(self, event) -> None:
        # Textual runs _on_click for EVERY class in the MRO: off a glyph, return and OptionList's
        # own handler selects the row; on a glyph, prevent_default() keeps it from also selecting
        idx = event.style.meta.get('option')
        step = self._glyph_step(event.x, event.y)
        if idx is None or step is None or self._options[idx].id not in self.cycle_ids:
            return
        event.prevent_default()
        event.stop()
        self.highlighted = idx
        self.post_message(self.Cycled(self._options[idx].id, step))


def route_drop(screen, text: str):
    """Route a dropped/pasted path by WHAT it is (spec A2): the single visible, enabled
    PathInput that accepts it wins; only on ambiguity (zero or several accept) does the
    focused PathInput decide, else the first visible PathInput. Module-level so non-submenu
    screens with path fields (FirstRunScreen) route drops the same way."""
    from .paths import PathInput, normalize_dropped_path
    path = normalize_dropped_path(text)
    if not path:
        return None
    fields = [f for f in screen.query(PathInput) if f.visible and f.display and not f.disabled]
    accepting = [f for f in fields if f.accepts_path(path)]
    if len(accepting) == 1:
        return accepting[0]
    focused = screen.focused
    if isinstance(focused, PathInput) and focused in fields:
        return focused
    return fields[0] if fields else None


class NavRow(Horizontal):
    """A one-line navigation row (the wizard's ‹ Previous / Next ›): buttons side by side,
    each posting ActionMenu.Chosen so the screen's on_action() flow — and its gating — is
    exactly the OptionList path's. ActionMenu rows are a vertical list, so two actions can
    never share a line inside it."""

    def __init__(self, actions, **kwargs):
        self._actions = list(actions)
        super().__init__(**kwargs)

    def compose(self):
        from textual.widgets import Button
        for aid, label in self._actions:
            yield Button(label, id=aid, classes='nav-button')

    def on_button_pressed(self, event):
        self.post_message(ActionMenu.Chosen(event.button.id))
        event.stop()


class SubmenuScreen(LoadingMixin, Screen):
    """Every submenu: bold title, body, then the action rows with `Back` (no save) LAST.
    Menu grammar: unnumbered rows (0.10.0: no implied order), b/esc = back, q = quit.
    Back never saves — the user may not have all inputs yet and wants to check the other
    menu options first. Subclasses set TITLE + ACTIONS and implement on_action()."""

    TITLE = ''
    ACTIONS: ClassVar[list] = []
    ACTIONS_ABOVE: ClassVar[list] = []   # one-line nav row of buttons rendered ABOVE the body
    # (wizard screens: nav buttons stay put while the answer block grows, instead of jumping with it)
    ACTIONS_ABOVE_LIST: ClassVar[list] = []   # OptionList action rows rendered ABOVE the body, when
    # a top control needs the app's row grammar (arrow keys + Enter + click + hover)
    # csl cycle rows, rendered in the list above the body: row_id -> (head, ((value_id, label), …)).
    # Left/Right or a glyph click step ±1, Enter +1; each step calls on_cycle(row_id, value_id).
    CYCLE_ROWS: ClassVar[dict[str, tuple[str, tuple[tuple[str, str], ...]]]] = {}
    NEXT_STEP: ClassVar[tuple[str, str] | None] = None   # (step id, label) for the row below Back
    BODY_FILL = False
    HINT = '↑↓ move · Enter/click select · b/esc back (no save) · q quit'
    BINDINGS: ClassVar[list] = [Binding('escape', 'back', 'Back (no save)', show=False)]

    def compose(self):
        with Vertical(classes='panel'):
            yield Static(self.TITLE, classes='title')
            # hidden loader box; start_loading() shows it where the body content lands
            with Horizontal(classes='op-loader'):
                yield LoadingIndicator()
                yield Label('loading…', classes='op-loader-label muted')
            if self.ACTIONS_ABOVE:
                yield NavRow(self.ACTIONS_ABOVE, id='actions-above')
                yield Static('', classes='action-gap')   # blank line under the nav row
            if self.ACTIONS_ABOVE_LIST or self.CYCLE_ROWS:
                yield CycleMenu(self.actions_above_list(), cycle_ids=self.CYCLE_ROWS,
                                numbered=False, id='actions-above-list')
                yield Static('', classes='action-gap')   # blank line under the row
            with Vertical(id='body', classes='body-fill' if self.BODY_FILL else ''):
                yield from self.compose_body()
            actions = self.ACTIONS + [self.trailing_action()]
            if self.NEXT_STEP:
                actions.append(('next-step', self.NEXT_STEP[1]))
            menu = ActionMenu(actions, numbered=False, id='actions')
            if self.NEXT_STEP:   # the shortcut leads into the pipeline: dim until a project is open
                menu.set_enabled('next-step', bool(getattr(self.app, 'project_dir', None)))
            yield menu
            yield from self.compose_after_actions()
            yield Static(self.hint_text(), classes='hint')
        yield Static('', id='render-pin', classes='render-pin')

    def hint_text(self):
        """The key hint: a root-entry (launch) screen has nothing to go Back to."""
        if getattr(self, 'root_entry', False):
            return '↑↓ move · Enter/click select · q quit'
        return self.HINT

    def trailing_action(self) -> tuple:
        """The last action row. ('back', 'Back to main menu') by default; a screen launched as
        the app's root (root_entry=True) overrides this — e.g. the project screen shows
        'Continue to main menu'."""
        return ('back', 'Back to main menu')

    def compose_body(self) -> ComposeResult:
        raise NotImplementedError

    def actions_above_list(self) -> list:
        """The rows rendered above the body. A screen overrides this when a row's label must
        carry per-instance state (e.g. the launch-surface switch showing the current surface);
        the class-level ACTIONS_ABOVE_LIST is the default."""
        return list(self.ACTIONS_ABOVE_LIST) + [(rid, self._cycle_prompt(rid)) for rid in self.CYCLE_ROWS]

    def cycle_value(self, row_id: str) -> str:
        """The current value id of a cycle row (the first value until stepped)."""
        values = self.CYCLE_ROWS[row_id][1]
        return values[getattr(self, '_cycle_pos', {}).get(row_id, 0)][0]

    def _cycle_prompt(self, row_id: str):
        from rich.cells import cell_len
        head, values = self.CYCLE_ROWS[row_id]
        label = dict(values)[self.cycle_value(row_id)]
        return cycle_prompt(head, label, max(cell_len(lab) for _v, lab in values))

    def cycle_step(self, row_id: str, step: int) -> None:
        values = self.CYCLE_ROWS[row_id][1]
        pos = getattr(self, '_cycle_pos', {})
        pos[row_id] = (pos.get(row_id, 0) + step) % len(values)
        self._cycle_pos = pos
        for menu in self.query('#actions-above-list'):
            menu.replace_option_prompt(row_id, self._cycle_prompt(row_id))
        self.on_cycle(row_id, self.cycle_value(row_id))

    def on_cycle(self, row_id: str, value_id: str) -> None:
        pass

    def on_cycle_menu_cycled(self, event):
        event.stop()
        self.cycle_step(event.row_id, event.step)

    def compose_after_actions(self) -> ComposeResult:
        return iter(())

    def on_action(self, action_id: str) -> None:
        pass

    def require_project(self) -> str:
        """The current project folder, or ValueError telling the user to pick one first."""
        pd = getattr(self.app, 'project_dir', None)
        if not pd:
            raise ValueError('no project open — create or load one in step 0 first')
        return pd

    def run_menu_action(self, action_id: str) -> None:
        if action_id == 'back':
            self.action_back()
        elif action_id == 'next-step' and self.NEXT_STEP:
            self.app.goto_step(self.NEXT_STEP[0])
        elif action_id in self.CYCLE_ROWS:
            self.cycle_step(action_id, 1)   # Enter / a click off the glyphs steps forward
        else:
            self.on_action(action_id)

    def on_action_menu_chosen(self, event):
        self.run_menu_action(event.action_id)

    def route_drop(self, text: str):
        return route_drop(self, text)

    def on_paste(self, event):
        """A Finder drop arrives as a paste to the FOCUSED widget. When that is not a text
        field (e.g. the action list), route it by file type via route_drop()."""
        if isinstance(self.focused, Input):
            return
        target = self.route_drop(event.text)
        if target is None:
            return
        event.stop()
        target.focus()
        target.post_message(type(event)(event.text))

    def action_back(self):
        if self.app.screen is self and not getattr(self, 'root_entry', False):
            self.app.pop_screen()

    def action_quit_app(self):
        if getattr(self.app, 'render_job', None):
            self.app.push_screen(QuitConfirmScreen())
        else:
            self.app.exit()

    def on_screen_resume(self):
        self.app._sync_pin()   # 0.8.10: keep the pinned render bar truthful on every screen
        self._sync_next_step()

    def _sync_next_step(self):
        """The 'next-step' row needs an open project — dim it while app.project_dir is falsy."""
        if self.NEXT_STEP and self.query('#actions'):
            self.query_one('#actions', ActionMenu).set_enabled(
                'next-step', bool(getattr(self.app, 'project_dir', None)))


class QuitConfirmScreen(SubmenuScreen):
    """0.8.10: quitting while a render runs asks first. 'Quit anyway' leaves the render
    process running in its own session (jobs.run_command uses start_new_session), so the
    render really does continue in the background; only 'cancel-quit' signals the whole
    process group. Root screen — no Back to a menu behind it."""
    TITLE = 'Quit while a render is still running?'
    ACTIONS: ClassVar[list] = [('cancel-quit', 'Cancel the render and quit'),
                               ('stay', 'Keep working (render continues)')]
    root_entry = True

    def compose_body(self):
        yield Static('A render job is still running. Its progress stays pinned at the '
                     'bottom of every screen until it finishes.', id='quit-note')

    def trailing_action(self):
        return ('quit-anyway', 'Quit anyway (render keeps running)')

    def on_action(self, action_id):
        if action_id == 'stay':
            self.app.pop_screen()
        elif action_id == 'cancel-quit':
            job = getattr(self.app, 'render_job', None)
            if job:
                job.cancel()
            self.app.pin_hide()
            self.app.exit()
        elif action_id == 'quit-anyway':
            self.app.pin_hide()
            self.app.exit()
