"""theme.py — the ONE place the TUI's look is defined (0.9.2, user: "a central textual theme
definition, so we don't have to switch out each iteration of the stock design fallbacks
individually").

Three layers, cheapest first:
1. MP_THEME — a Textual Theme whose design variables ($surface, $panel, $background, $primary…)
   are terminal-native. Every stock widget reads these, so a widget no rule below names still
   draws on the terminal's own background (probe 2026-12-07: TextArea/Switch/DataTable painted
   $surface grey in ansi mode until the theme set it to ansi_default).
2. CSL_CSS — what variables cannot reach: frames, spacing, text-colour-only highlights.
3. RadioChoice — glyphs are a Python class attribute, not CSS: plain ○/●.
Screens build toggles from here; tests/test_theme_guard.py fails on any screen that shows the
stock look, and on a RadioButton/Checkbox constructed anywhere else.
"""
from textual.content import Content
from textual.theme import Theme
from textual.widgets import RadioButton

# Cycle-row glyphs, copied from free-agents bin/emoji_constants.py (csl 0.55.4). Hover colour:
# the OptionList row-hover rule below (ansi_bright_blue), like every other action row
CYCLE_LEFT = '❮'
CYCLE_RIGHT = '❯'

MP_THEME = Theme(
    name='motion-pipeline',
    primary='ansi_bright_blue',
    accent='ansi_bright_blue',
    foreground='ansi_default',
    background='ansi_default',
    surface='ansi_default',
    panel='ansi_default',
    error='ansi_red',
    warning='ansi_yellow',
    success='ansi_green',
    dark=True,
    # focus/cursor = soft-blue TEXT, never a filled block (the CSL rule below, as variables)
    variables={'block-cursor-background': 'ansi_default',
               'block-cursor-foreground': 'ansi_bright_blue',
               'block-cursor-text-style': 'bold',
               # a TEXT cursor must stand out: derived from the ansi_default tokens it came out
               # ansi_default on ansi_default (invisible in the TextArea) — same look as Input's own
               'input-cursor-background': 'ansi_white',
               'input-cursor-foreground': 'ansi_black',
               # unfocused stock frames: the app's frame colour, not the derived pure black
               'border-blurred': 'ansi_bright_black'},
)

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
/* a blank line between stacked blocks (nav row / body / actions): one empty row, so content
   blocks keep their distance instead of touching */
.action-gap { height: 1; min-height: 1; background: ansi_default; }
OptionList { background: ansi_default; color: ansi_default; border: none; background-tint: ansi_default 0%; }
OptionList:focus { background: ansi_default; color: ansi_default; border: none; }
OptionList > .option-list--option-highlighted { background: ansi_default; color: ansi_bright_blue; text-style: none; }
OptionList:focus > .option-list--option-highlighted { background: ansi_default; color: ansi_bright_blue; text-style: bold; }
OptionList > .option-list--option-hover { background: ansi_default; color: ansi_bright_blue; }
/* 0.10.0 (user): anything not clickable yet is visibly dim — a disabled row/button/field read
   exactly like an enabled one (same fill in the screenshot). Kept AFTER the highlight/hover rules. */
OptionList > .option-list--option-disabled { background: ansi_default; color: ansi_bright_black; text-style: dim; }
Button:disabled, Select:disabled > SelectCurrent, Input:disabled, RadioButton:disabled, Checkbox:disabled { color: ansi_bright_black; text-style: dim; }
/* home menu: one empty line between all items */
#menu-list > ListItem { margin: 0 0 1 0; }
/* rounded frames surround the TEXT FIELDS only (inputs + dropdowns), not the window */
Input { background: ansi_default; color: ansi_default; border: round ansi_bright_black; }
Input:focus { border: round ansi_bright_blue; }
/* Select: the VISIBLE field is its inner SelectCurrent (Textual 8.2.8 _select.py gives it a
   `tall` border, also under :ansi) — frame that, never the wrapper (v0.4.x drew both) */
Select { border: none; background: ansi_default; }
Select > SelectCurrent, Select > SelectCurrent:ansi { border: round ansi_bright_black; background: ansi_default; color: ansi_default; background-tint: ansi_default 0%; }
/* 0.9.2: a long option (a model name) is cut with … instead of wrapping — a wrapped label grew the
   dropdown taller than the row it sits in (the free-agents bar) */
Select > SelectCurrent > #label { text-wrap: nowrap; text-overflow: ellipsis; }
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
.panel { padding: 0 1; background: ansi_default; height: 1fr; overflow-y: auto; scrollbar-size-vertical: 0; }  /* 0.12 D2: a screen taller than the window scrolls (wheel/focus), Back stays reachable; no visible bar, so a growing screen never narrows content already wrapped (render log) */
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
/* 0.10.0 Task 6: the PICKED answer reads cyan + bold (the wizard's lock-in signal) */
RadioSet > RadioButton.-on > .toggle--label { color: ansi_bright_cyan; text-style: bold; }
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


class RadioChoice(RadioButton):
    """A plain ○/● instead of Textual's '▐●▌' block (the inner glyph follows the value).
    Long (pre-wrapped, newline-separated) labels are kept whole: stock ToggleButton keeps
    only Content.first_line and hard-codes its height to 1, which clipped the design
    wizard's long answers (user report 0.10.1)."""

    BUTTON_LEFT = BUTTON_RIGHT = ''

    @property
    def BUTTON_INNER(self):
        return '●' if self.value else '○'

    def _make_label(self, label):
        return Content.from_text(label)   # keep every line — callers pre-wrap long labels

    def get_content_height(self, container, viewport, width):
        return max(1, len(self._label.plain.splitlines()))


