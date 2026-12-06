"""base.py — shared submenu behaviour: csl-style terminal-native CSS + Back-without-saving.

Style copied from csl (free-agents session_picker.py, 2026-11-09): every surface uses
`ansi_default` so the terminal's own background/theme shows through (no painted grey),
inputs get a symmetric `round ansi_bright_black` frame, highlights are text-colour only.
Menu grammar: numbers = actions, `b` = Back to main menu WITHOUT saving, `q` = Quit.
"""
import os
from typing import ClassVar

from textual.app import App
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.screen import Screen
from textual.widgets import Input, Label, LoadingIndicator, OptionList, Static
from textual.widgets.option_list import Option

from .terminal_driver import get_driver_class

# csl-style CSS (session_picker.py): no painted background anywhere; the terminal's own
# theme shows through. Highlight = soft-blue text only, never a filled block.
CSL_CSS = """
Screen { layout: vertical; background: ansi_default; color: ansi_default; }
Static, Label { background: ansi_default; color: ansi_default; }
ListView { background: ansi_default; color: ansi_default; border: none; }
/* hover works like csl: soft-blue text on hover AND on keyboard highlight, never a filled block.
   Selectors copied from Textual 8.2.8's own ListView DEFAULT_CSS (widgets/_list_view.py): the
   live classes are `-hovered` / `-highlight`. v0.4.x targeted `.list-item:hover`, which matches
   NOTHING — tests/test_hover_csl.py asserts the computed style so a dead selector goes red. */
ListView > ListItem.-hovered { background: ansi_default; color: ansi_bright_blue; }
ListView > ListItem.-highlight { background: ansi_default; color: ansi_bright_blue; text-style: none; }
ListView:focus > ListItem.-highlight { background: ansi_default; color: ansi_bright_blue; text-style: bold; }
ListView:focus { background-tint: ansi_default 0%; }
/* the row's Label sets its own colour (`Static, Label` rule above), so it must be recoloured
   explicitly — inheritance from the ListItem never reaches it */
ListView > ListItem.-hovered Label, ListView > ListItem.-highlight Label { color: ansi_bright_blue; }
ListView:focus > ListItem.-highlight Label { color: ansi_bright_blue; text-style: bold; }
/* OptionList (menus): same rules as csl session_picker.py:814-821 */
OptionList { background: ansi_default; color: ansi_default; border: none; background-tint: ansi_default 0%; }
OptionList:focus { background: ansi_default; color: ansi_default; border: none; }
OptionList > .option-list--option-highlighted { background: ansi_default; color: ansi_bright_blue; text-style: none; }
OptionList:focus > .option-list--option-highlighted { background: ansi_default; color: ansi_bright_blue; text-style: bold; }
OptionList > .option-list--option-hover { background: ansi_default; color: ansi_bright_blue; }
/* home menu: one empty line between all items */
#menu-list > ListItem { margin: 0 0 1 0; }
/* rounded frames surround the TEXT FIELDS only (inputs + dropdowns), not the window */
Input { background: ansi_default; color: ansi_default; border: round ansi_bright_black; }
Input:focus { border: round ansi_bright_blue; }
/* Select: the VISIBLE field is its inner SelectCurrent (Textual 8.2.8 _select.py gives it a
   `tall` border, also under :ansi) — frame that, never the wrapper (v0.4.x drew both) */
Select { border: none; background: ansi_default; }
Select > SelectCurrent, Select > SelectCurrent:ansi { border: round ansi_bright_black; background: ansi_default; color: ansi_default; background-tint: ansi_default 0%; }
Select:focus > SelectCurrent, Select:focus > SelectCurrent:ansi { border: round ansi_bright_blue; background-tint: ansi_default 0%; }
Select > SelectOverlay { border: round ansi_bright_black; background: ansi_default; color: ansi_default; }
/* the free-AI and Claude launch buttons wear the same rounded frame as the dropdowns beside it */
#fa-launch, #cl-launch { border: round ansi_bright_black; background: ansi_default; color: ansi_default; }
#fa-launch:focus, #cl-launch:focus { border: round ansi_bright_blue; background-tint: ansi_default 0%; }
/* SelectOverlay IS an OptionList: `OptionList:focus { border: none }` above outranks a plain
   `Select > SelectOverlay` while the overlay is open (it has focus) — repeat with :focus */
Select > SelectOverlay:focus { border: round ansi_bright_blue; background: ansi_default; background-tint: ansi_default 0%; }
Button { background: ansi_default; color: ansi_default; border: none; }
Button:focus { background: ansi_default; color: ansi_bright_blue; text-style: bold; }
Button:hover { background: ansi_default; color: ansi_bright_blue; }
/* finger pointer over everything clickable (user 2026-11-30): Textual >= 7.4 sends OSC 22 for
   the shape under the mouse (Button/Checkbox/Select/Input ship their own); terminals without
   OSC 22 (Apple Terminal) ignore it silently, Ghostty/kitty show a pointing hand. Textual walks
   ancestors_with_self, so setting it on the row covers its labels too. */
ListView > ListItem, .role-row { pointer: pointer; }  /* ActionMenu sets it per row (_sync_pointer) */
Log { background: ansi_default; color: ansi_default; border: none; }
/* RichLog ships its own `background: $surface` + `:focus { background-tint: $foreground 5% }`
   (textual _rich_log.py) — the grey block behind job logs. csl look: no painted background,
   no focus tint (Task 2 / spec A3). */
RichLog { background: ansi_default; color: ansi_default; border: none; background-tint: ansi_default 0%; }
RichLog:focus { background-tint: ansi_default 0%; }
Header, Footer { background: ansi_default; color: ansi_bright_black; }
.panel { padding: 0 1; background: ansi_default; height: 1fr; }
.title { text-style: bold; padding: 0 0 1 0; }
.subtitle { color: ansi_bright_cyan; padding: 0 0 1 0; text-wrap: nowrap; overflow-x: hidden;
            text-overflow: ellipsis; }  /* never wraps: a long projects path must not push the
            menu off 80x24 (0.8.0 Task 4 added a 9th step) */
/* key hint (and the home menu's version footer) are DOCKED to the bottom: they claim their
   rows first, so content can never push them off-screen (a 1fr spacer still takes >= 1 row) */
.hint { color: ansi_bright_black; dock: bottom; }
.footer { dock: bottom; height: auto; }
.footer > .hint { dock: none; }
.version { color: ansi_bright_black; text-style: italic; padding: 1 0 0 0; }
/* form fields, then the action rows DIRECTLY below them (Back last); only screens with a
   long list (fonts) let the body fill the height (class body-fill) */
#body { height: auto; }
#body.body-fill { height: 1fr; }
/* the screens' own wrapper containers default to 1fr in Textual — size them to content */
#body > Vertical, #body > Horizontal { height: auto; }
#body.body-fill > Vertical, #body.body-fill > Horizontal { height: 1fr; }
#actions { height: auto; max-height: 100%; margin: 1 0 0 0; padding: 0; }
/* scrollbars: thin grey thumb on the terminal background, never a painted block */
* { scrollbar-background: ansi_default; scrollbar-background-hover: ansi_default;
    scrollbar-background-active: ansi_default; scrollbar-color: ansi_bright_black;
    scrollbar-color-hover: ansi_bright_blue; scrollbar-color-active: ansi_bright_blue;
    scrollbar-corner-color: ansi_default; scrollbar-size-vertical: 1; }
/* colour editor: one labelled row per colour, framed swatch (visible even when empty) */
.colour-row { height: 3; }
.colour-label { width: 17; padding: 1 1 0 0; }
.contrast-flag { width: 1; padding: 1 0 0 0; color: ansi_red; }   /* '!' on rows in a failing pair */
/* filled swatch = a solid colour block; only an EMPTY swatch is framed (+ ░ marker) */
.swatch { width: 6; height: 3; content-align: center middle; color: ansi_bright_black; }
.swatch.-empty { border: round ansi_bright_black; }
/* a field's frame (2) + padding (2) eat 4 columns: hex needs 6 chars + cursor; the '#'
   label sits OUTSIDE the field (B1) and takes its own column */
.hexfield { width: 11; padding: 0 1; }
.hash-label { width: 1; padding: 1 0 0 0; color: ansi_bright_black; }
.hsl-label { width: 2; padding: 1 0 0 1; color: ansi_bright_black; }
.hsl { width: 8; padding: 0 1; }
#variant-bar { height: 3; }
#variant-bar > Select, #variant-bar > Input { margin: 0 0 0 1; }
Checkbox { background: ansi_default; border: none; padding: 1 1 0 0; width: auto; }
Checkbox:focus { border: none; color: ansi_bright_blue; }
Checkbox > .toggle--button { background: ansi_default; color: ansi_bright_black; }
Checkbox.-on > .toggle--button { color: ansi_bright_blue; }
/* 0.9.1 Task 9: the design-decisions wizard themed like the rest (ListView/Input/Checkbox above) —
   no default Textual frame or grey surface. .hidden finally maps to display:none, so the
   Something-else TextArea takes no space until its choice is picked. */
.hidden { display: none; }
RadioSet { border: none; background: ansi_default; padding: 0; height: auto; width: 1fr; }
RadioSet:focus { border: none; background-tint: ansi_default 0%; }
RadioSet > RadioButton { background: ansi_default; color: ansi_default; border: none; padding: 0; height: auto; width: 1fr; }
RadioSet > RadioButton > .toggle--button { background: ansi_default; color: ansi_bright_black; }
RadioSet > RadioButton.-on > .toggle--button { color: ansi_bright_blue; }
RadioSet > RadioButton > .toggle--label { background: ansi_default; }
RadioSet:focus > RadioButton.-selected > .toggle--label,
RadioSet:blur > RadioButton.-selected > .toggle--label { background: ansi_default; color: ansi_bright_blue; text-style: none; }
TextArea { background: ansi_default; color: ansi_default; border: round ansi_bright_black; }
TextArea:focus { border: round ansi_bright_blue; }
/* 0.8.10: pinned bottom bar — a running render stays visible on EVERY screen (user report:
   "progress bar should stay pinned at the bottom persistently until finished") */
#render-pin { dock: bottom; height: 1; display: none; background: ansi_default; color: ansi_bright_cyan; }
#render-pin.-on { display: block; }
/* 0.8.11: update notice under the menu subtitle, hidden unless a newer release exists */
#update-note { display: none; color: ansi_bright_yellow; }
.variant-select { width: 22; }
.variant-name { width: 24; }
#preview, #error, #status { height: auto; }
/* 0.8.1: the inline font preview is removed; the list gets the space. The [x] checkbox row is
   a borderless button rendering literal [x]/[ ] text (get-haiggoh style). */
#all-roles { border: none; background: ansi_default; color: ansi_default; padding: 0; width: auto; min-width: 0; height: 1; }
#all-roles:focus { border: none; background-tint: ansi_default 0%; }
#fonts-top > Vertical { height: 1fr; }   /* 0.8.1: with the inline preview gone, the font list fills the body height */
#body > #fonts-top { min-height: 14; }  /* Task 13: the fonts role rows (family + 4x3) must stay on-screen at 80x24 */
/* hidden loader box (LoadingMixin): hidden by default, start_loading() shows it inline */
.op-loader { display: none; height: auto; }
/* feedback lines (Task 4): one empty row above the text, dimmed; errors red */
.feedback { margin: 1 0 0 0; color: ansi_bright_black; }
.feedback-error { margin: 0; color: ansi_red; }  /* the one empty row goes before the block (D8) */
#counter.-over { color: ansi_red; }  /* part 2: over-limit word counter goes error-red, still saves */
#image { height: auto; }
.joblog { height: 1fr; min-height: 3; color: ansi_bright_black; }
.role-row { height: 3; }
.role-label { width: 11; padding: 1 1 0 0; }
/* B2: the role row picked as edit target (or focused) highlights its label soft-blue */
.role-row.-editing .role-label, .role-row:focus .role-label { color: ansi_bright_blue; }
/* the role row is clickable (RoleRow.on_click) — hover shows it like every other clickable */
.role-row.-hover .role-label { color: ansi_bright_blue; }  /* -hover: RoleRow.on_enter/on_leave */
.weight { width: 16; }
.role-row > Static { width: 1fr; }  /* role family label takes what is left (Task 9 row) */
#fontlist { width: 1fr; }
#editor { width: 46; padding: 0 0 0 1; }
#family { height: 2; padding: 0 0 1 0; }
.zone-list { width: 30; }
.zone-editor { width: 1fr; padding: 0 0 0 1; }
/* step-0 picker (Task 3): the list takes the flexible space (max 8 rows), input rows stay 3 */
#projects { height: 1fr; max-height: 8; }
#body.body-fill > Horizontal.path-row, #body.body-fill > Horizontal.format-row { height: 3; }
/* project screen (0.5.0 Task 4e): label-left rows so name/dir/root + the format row +
   5 action rows + status/error all fit at 80x24 */
.path-row { height: 3; }
.path-row > Label { padding: 1 1 0 0; width: auto; }
.path-row > Input { width: 1fr; }
/* 0.9.1: the measured-wpm Static that replaces the wpm Input when a VO is set takes the row's
   leftover space like that Input (1fr; its text wraps in the 3-row row) — left to its default it
   filled the whole row and pushed #language/#aligner off-screen at every width */
.path-row > #wpm-indicator { width: 1fr; height: 3; padding: 1 1 0 0; }
.format-row { height: 3; }
.format-row > Label { padding: 1 0 0 1; width: auto; color: ansi_bright_black; }
.format-row > Select { width: 15; margin: 0 0 0 1; }
.format-row > Select#resolution { width: 17; }
.route-head { text-style: bold; padding: 1 0 0 0; }
.muted { color: ansi_bright_black; }
"""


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

    def action_back(self):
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
    """csl-style action rows: `N) label` for numbered actions, bare `Back` / `Quit` last.
    spaced=True puts a blank (disabled, unselectable) row between items (home menu)."""

    class Chosen(Message):
        def __init__(self, action_id: str):
            super().__init__()
            self.action_id = action_id

    BARE = ('back', 'quit', 'home')  # 'home' = the launch screen's way to the main menu

    def __init__(self, actions, spaced=False, first_number=1, nav_gap=1, **kwargs):
        # nav_gap=1 (D8 allows 1-2): 2 blank rows push the action rows off-screen at 80x24
        # on the inputs/project screens (ledgered ruling, plan Task 4)
        self.actions = list(actions)
        self.numbers = {}
        opts = []
        n = first_number
        gap_done = False
        for i, (aid, label) in enumerate(self.actions):
            if spaced and i:
                opts.append(Option(' ', disabled=True, id=f'_gap{i}'))
            if not gap_done and aid in self.BARE and nav_gap:
                for g in range(nav_gap):  # blank rows above the nav row (D8)
                    opts.append(Option(' ', disabled=True, id=f'_navgap{g}'))
                gap_done = True
            if aid in self.BARE:
                opts.append(Option(label, id=aid))
            else:
                self.numbers[str(n)] = aid
                opts.append(Option(f'{n}) {label}', id=aid))
                n += 1
        super().__init__(*opts, **kwargs)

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

    def _on_leave(self, event) -> None:
        super()._on_leave(event)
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


class SubmenuScreen(LoadingMixin, Screen):
    """Every submenu: bold title, body, then the action rows with `Back` (no save) LAST.
    Menu grammar: digits = actions (when no text field has focus), b/esc = back, q = quit.
    Back never saves — the user may not have all inputs yet and wants to check the other
    menu options first. Subclasses set TITLE + ACTIONS and implement on_action()."""

    TITLE = ''
    ACTIONS: ClassVar[list] = []
    BODY_FILL = False
    HINT = '↑↓ move · Enter/click select · 1-9 action · b/esc back (no save) · q quit'
    BINDINGS: ClassVar[list] = [Binding('escape', 'back', 'Back (no save)', show=False)]

    def compose(self):
        with Vertical(classes='panel'):
            yield Static(self.TITLE, classes='title')
            # hidden loader box; start_loading() shows it where the body content lands
            with Horizontal(classes='op-loader'):
                yield LoadingIndicator()
                yield Label('loading…', classes='op-loader-label muted')
            with Vertical(id='body', classes='body-fill' if self.BODY_FILL else ''):
                yield from self.compose_body()
            yield ActionMenu(self.ACTIONS + [self.trailing_action()], id='actions')
            yield from self.compose_after_actions()
            yield Static(self.hint_text(), classes='hint')
        yield Static('', id='render-pin', classes='render-pin')

    def hint_text(self):
        """The key hint: a root-entry (launch) screen has nothing to go Back to."""
        if getattr(self, 'root_entry', False):
            return '↑↓ move · Enter/click select · 1-9 action · q quit'
        return self.HINT

    def trailing_action(self) -> tuple:
        """The last action row. ('back', 'Back to main menu') by default; a screen launched as
        the app's root (root_entry=True) overrides this — e.g. the project screen shows
        'Continue to main menu'."""
        return ('back', 'Back to main menu')

    def compose_body(self):
        raise NotImplementedError

    def compose_after_actions(self):
        return iter(())

    def on_action(self, action_id: str) -> None:
        pass

    def require_project(self) -> str:
        """The current project folder, or ValueError telling the user to pick one first."""
        pd = getattr(self.app, 'project_dir', None)
        if not pd:
            raise ValueError('no project open — create or load one in step 0 first')
        return pd

    def run_action(self, action_id: str) -> None:
        if action_id == 'back':
            self.action_back()
        else:
            self.on_action(action_id)

    def on_action_menu_chosen(self, event):
        self.run_action(event.action_id)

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

    def on_key(self, event):
        menu = self.query_one('#actions', ActionMenu)
        if event.key in menu.numbers and not isinstance(self.focused, Input):
            aid = menu.numbers[event.key]
            if not menu.get_option(aid).disabled:
                self.run_action(aid)
            event.stop()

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
