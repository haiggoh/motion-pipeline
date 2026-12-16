"""FontsScreen — role-by-role font choice over the font index (Task 9, design G4).

The font list comes from font_index.scan (recursive, cached, background worker with the loader
IN the list area — never a bottom status row). Picking a family assigns it to the role chosen in
#edit-role (or all roles). Browsing copies NOTHING (P5): a system/client face is copied into the
project's gitignored fonts/ only on Save, via fonts.copy_client_faces, and flagged non-OFL.
Save: project.load → copy_client_faces → font_gate (validate BEFORE write) → project.save.
"""
import json
import os
import subprocess
from typing import ClassVar

from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import (
    Button,
    Input,
    Label,
    ListItem,
    ListView,
    LoadingIndicator,
    Select,
    Static,
)

from .. import font_index, font_preview
from .. import fonts as fonts_mod
from .. import project as project_mod
from ..util import load_json
from .base import ActionMenu, SubmenuScreen


class CheckRow(Button):
    """get-haiggoh-style checkbox: a borderless button row rendering literal `[x]` / `[ ]`
    (a str '[x]' would be eaten as markup — use rich Text). `.value` mirrors Checkbox,
    including posting a change message when set directly."""

    # Button's own DEFAULT_CSS is `width: auto` + content width = longest line, so a long
    # label overflows the row and its tail is cut off at the terminal edge. A CheckRow is a
    # full-width block row: constrain it and the label wraps (Textual wraps Content by default).
    DEFAULT_CSS = """
    CheckRow {
        width: 1fr;
        height: auto;
    }
    """

    class Toggled(Message):
        def __init__(self, row):
            super().__init__()
            self.row = row

    def __init__(self, label, value=True, id=None):
        from rich.text import Text
        self._label_text = label
        self._value = bool(value)
        super().__init__(Text('[x] ' + label if value else '[ ] ' + label), id=id)

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, v):
        self._value = bool(v)
        from rich.text import Text
        self.label = Text(('[x] ' if self._value else '[ ] ') + self._label_text)
        self.post_message(self.Toggled(self))

    def _on_button_pressed(self, event):
        self.value = not self._value


class RoleRow(Horizontal):
    """A role row is clickable/focusable (Enter or click): picking it selects the edit
    target role (spec B2) and posts RoleRow.Picked."""

    BINDINGS: ClassVar[list] = [Binding('enter', 'pick', show=False)]
    can_focus = True   # class attribute in Textual 8, not a ctor kwarg

    class Picked(Message):
        def __init__(self, role: str):
            super().__init__()
            self.role = role

    def __init__(self, role: str, **kw):
        super().__init__(classes='role-row', **kw)
        self.role = role

    def action_pick(self):
        self.post_message(self.Picked(self.role))

    def on_click(self, event):
        self.post_message(self.Picked(self.role))

    # Hover anywhere in the row (user 2026-11-30): Textual's :hover matches only the widget
    # directly under the mouse (the label), never this container — so track it as a class.
    # Enter/Leave bubble up from the children; is_mouse_over is True anywhere inside the row.
    def on_enter(self, event) -> None:
        self.set_class(self.is_mouse_over, '-hover')

    def on_leave(self, event) -> None:
        self.set_class(self.is_mouse_over, '-hover')


def project_json_path(project_dir):
    return os.path.join(project_dir, 'project.json')


def bundled_ref(abs_path):
    """'motion_pipeline/fonts/...' ref for a bundled face's abs path."""
    pkg = os.path.dirname(os.path.abspath(fonts_mod.__file__))
    return 'motion_pipeline/' + os.path.relpath(abs_path, pkg)


class FontsScreen(SubmenuScreen):
    TITLE = 'Font'
    ACTIONS: ClassVar[list] = [('save', 'Save font config'), ('sharp', 'Sharp preview (Quick Look)')]
    NEXT_STEP = ('inputs', 'Continue to Transcript + voiceover')   # 0.10.0 Task 2: row below Back
    BODY_FILL = True

    def compose_body(self):
        with Horizontal(id='fonts-top'):
            with Vertical(id='fontlist'):
                yield Label('Search fonts (bundled OFL first)')
                yield Input(id='font-search', placeholder='type to filter…')
                yield ListView(id='fonts')
            with Vertical(id='editor'):
                yield Static('Family: (none)', id='family')
                for role in fonts_mod.ROLES:
                    with RoleRow(role):
                        yield Label(role, classes='role-label')
                        yield Static('(none)', id=f'role-{role}-family')
                        yield Select([], id=f'role-{role}-weight', allow_blank=True, classes='weight')
                yield CheckRow('Apply to all roles', value=True, id='all-roles')   # B2 + 0.8.1: [x] look
                yield Static('', id='licence-warning', classes='feedback')
                yield Static('', id='status', classes='feedback')
                yield Static('', id='error', classes='feedback-error')
        # 0.8.1: the inline preview is REMOVED (user) — the freed space goes to the font list
        # (fonts-top is 1fr under BODY_FILL, so the list now fills the body height)

    def on_mount(self):
        self._all = {}       # family -> list[Face]
        self._selected = None
        self._shown = []     # (family, seq)
        self._seq = 0
        self._role_family = {r: None for r in fonts_mod.ROLES}
        self._edit_role = None      # None while "Apply to all roles" is on (B2)
        self._sharp_proc = None     # the Quick Look process while its window is open
        self._refresh_list('')
        # the loader sits where the list will appear (never a bottom status row)
        fl = self.query_one('#fontlist')
        self._scan_status = Static('scanning fonts…', id='scan-status', classes='muted')
        self._scan_loader = LoadingIndicator(id='scan-loader')
        # (kept) the scan loader sits where the list lands; the app-level LoadingMixin covers
        # other >100 ms ops (see base.py)
        fl.mount(self._scan_status)
        fl.mount(self._scan_loader)
        self._scan_worker = self.run_worker(self._scan, thread=True, exclusive=True, name='font-scan')
        self._update_sharp_row()   # 0.10.0: 'Sharp preview' dim until a family is picked

    def _scan(self):
        import time
        def prog(done, total):
            self.app.call_from_thread(self._on_scan_progress, done, total)
        batch: list = []
        files_seen = 0
        last = time.monotonic() - 1.0        # the first file flushes immediately
        def on_faces(faces):
            nonlocal files_seen, last
            files_seen += 1
            batch.extend(faces)
            now = time.monotonic()
            if files_seen >= 50 or now - last >= 0.25:   # flush at most every 0.25 s / 50 files
                self.app.call_from_thread(self._on_scan_partial, batch[:])
                batch.clear()
                last = now
        faces = font_index.scan(progress=prog, on_faces=on_faces)
        if batch:
            self.app.call_from_thread(self._on_scan_partial, batch)
        self.app.call_from_thread(self._on_scan_done, faces)

    def _on_scan_partial(self, faces):
        """0.9.6: stream rows in while the cold scan runs — append, never clear; _on_scan_done
        rebuilds the sorted list and keeps the highlight."""
        if self not in self.app.screen_stack or not self.query('#fonts'):
            return
        for f in faces:
            fam = f['family']
            if fam.startswith('.'):          # same hidden-family filter as families()
                continue
            self._all.setdefault(fam, []).append(f)
        lv = self.query_one('#fonts', ListView)
        shown = {fam for fam, _ in self._shown}
        for fam in list(self._all):
            if fam in shown:
                continue
            self._seq += 1
            bundled = any(f['bundled'] for f in self._all[fam])
            lv.append(ListItem(Label(fam + (' (OFL bundled)' if bundled else '')), id=f'font-{self._seq}'))
            self._shown.append((fam, self._seq))

    def _on_scan_progress(self, done, total):
        self._scan_status.update(f'scanning fonts… {done}/{total}')

    def _on_scan_done(self, faces):
        # thread callback on a removed (B2) or popped, half-torn-down screen (0.8.7 gate:
        # #font-search still there, #fonts already gone) — the result has nowhere to go
        if self not in self.app.screen_stack or not self.query('#font-search') or not self.query('#fonts'):
            return   # 0.8.16: #fonts is the one that goes first — the guard checked only #font-search
        fams = font_index.families(faces)
        self._all = dict(sorted(fams.items(),
                                key=lambda kv: (not any(f['bundled'] for f in kv[1]), kv[0])))
        self._scan_status.display = False
        self._scan_loader.display = False
        self._refresh_list(self.query_one('#font-search', Input).value)
        if self._selected:                    # 0.9.6: the final rebuild keeps the highlighted row
            lv = self.query_one('#fonts', ListView)
            for i, (fam, _seq) in enumerate(self._shown):
                if fam == self._selected:
                    lv.index = i
                    break
        self._prefill_from_project()

    def _prefill_from_project(self):
        pd = getattr(self.app, 'project_dir', None)
        if not pd:
            return
        if not os.path.isfile(os.path.join(pd, 'project.json')):
            return   # no project yet — not an error
        try:
            p = project_mod.load(pd)
            cfg_in = p.get('fonts') or {'family': 'Montserrat'}  # no fonts config: bundled fallback, NOT an error
            cfg = fonts_mod.normalise_fonts(cfg_in, pd)
        except (ValueError, OSError, json.JSONDecodeError) as e:
            # Task 6 (X2): name the corrupt project.json — never show defaults as real state
            from textual.widgets import Static
            self.query_one('#error', Static).update(f'error: project.json: {e}')
            return
        if not p.get('fonts'):
            from textual.widgets import Static
            self.query_one('#status', Static).update(
                'no client fonts — using bundled Montserrat (OFL); pick fonts to override')
        for role, r in cfg['roles'].items():
            self._set_role_family(role, r['family'], r['weight'], saved=r)

    @staticmethod
    def _face_key(face):
        """Select value = the face's identity, never its weight: faces of one .ttc share a file
        and may share a weight (Bold / Condensed Bold) — a weight key collapsed them (0.8.3)."""
        return f"{face['path']}#{face['index']}"

    def _face_for_key(self, family, key):
        return next((f for f in self._all.get(family, []) if self._face_key(f) == key), None)

    def _set_role_family(self, role, family, weight=None, saved=None):
        self._role_family[role] = family
        faces = [f for f in self._all.get(family, []) if not f['italic']]
        sel = self.query_one(f'#role-{role}-weight', Select)
        # Select options are (prompt, value) tuples in Textual 8
        sel.set_options([(font_index.weight_label(f), self._face_key(f)) for f in faces])
        pick = None
        if saved:   # a saved face: same file name + index first (copied client faces live in fonts/)
            base = os.path.basename(str(saved.get('file') or ''))
            pick = next((f for f in faces if os.path.basename(f['path']) == base
                         and f['index'] == saved.get('index', 0)), None)
        if pick is None and weight is not None:
            pick = next((f for f in faces if f['weight'] == weight), None)
        if pick is None and faces:
            default_w = fonts_mod.DEFAULT_WEIGHTS[role]
            pick = next((f for f in faces if f['weight'] == default_w), faces[0])
        if pick is not None:
            sel.value = self._face_key(pick)
        self._update_role_label(role, pick)

    def _update_role_label(self, role, face):
        """The role row names the PICKED face (0.8.3: it showed the family's first face, so the
        row kept saying 'Regular' after the user chose Bold)."""
        family = self._role_family.get(role) or ''
        label = f'{family} · {font_index.weight_label(face)}' if face else family
        self.query_one(f'#role-{role}-family', Static).update(label)

    def on_select_changed(self, event: Select.Changed) -> None:
        sid = event.select.id or ''
        if sid.startswith('role-') and sid.endswith('-weight'):
            role = sid.removeprefix('role-').removesuffix('-weight')
            self._update_role_label(role, self._face_for_key(self._role_family.get(role), event.value))

    def _refresh_list(self, query):
        lv = self.query_one('#fonts', ListView)
        lv.clear()
        q = query.strip().lower()
        self._shown = []
        for fam in self._all:
            if q and q not in fam.lower():
                continue
            self._seq += 1  # ever-increasing ids (lv.clear() is async — DuplicateIds trap)
            bundled = any(f['bundled'] for f in self._all[fam])
            lv.append(ListItem(Label(fam + (' (OFL bundled)' if bundled else '')), id=f'font-{self._seq}'))
            self._shown.append((fam, self._seq))

    def on_input_changed(self, event):
        if event.input.id == 'font-search':
            self._refresh_list(event.value)

    def on_role_row_picked(self, event: RoleRow.Picked) -> None:
        self._edit_role = event.role
        self._refresh_editing()

    def on_check_row_toggled(self, event) -> None:
        if event.row.id == 'all-roles':
            if not event.row.value and self._edit_role is None:
                self._edit_role = 'headline'    # unticked with no row picked -> headline
            self._refresh_editing()

    def _refresh_editing(self):
        all_on = bool(self.query_one('#all-roles', CheckRow).value)
        for row in self.query(RoleRow):
            row.set_class(not all_on and row.role == self._edit_role, '-editing')

    def _update_sharp_row(self):
        """0.10.0 Task 1.3: 'Sharp preview' errors without a picked family — dim until one is."""
        if self.query('#actions'):
            self.query_one('#actions', ActionMenu).set_enabled('sharp', self._selected is not None)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        seq = int(event.item.id.removeprefix('font-'))
        fam = next(s[0] for s in self._shown if s[1] == seq)
        self._selected = fam
        self._update_sharp_row()
        self.query_one('#family', Static).update(f'Family: {fam}')
        if self.query_one('#all-roles', CheckRow).value:
            targets = fonts_mod.ROLES
        else:
            targets = (self._edit_role or 'headline',)   # unticked with no row picked -> headline
        for role in targets:
            self._set_role_family(role, fam)
        # P5: browsing copies NOTHING — a client face is copied into the project only on Save
        bundled = any(f['bundled'] for f in self._all[fam])
        warn = self.query_one('#licence-warning', Static)
        if not bundled:
            warn.update(f'LICENCE WARNING: {fam} is a system/client font (licence not OFL-verified). '
                        'Copied into the project\'s gitignored fonts/ only on Save; never committed to this repo.')
        else:
            warn.update('')

    # --- sharp preview (Quick Look) only — the inline preview was removed in 0.8.1 (user) ---
    PX_BY_ROLE: ClassVar[dict] = {'headline': 24, 'label': 14, 'body': 16, 'emphasis': 16}

    def _preview_lines(self):
        text = font_preview.SAMPLE_TEXT   # 0.8.1: the sample-text input went away with the inline preview
        lines = []
        for role in fonts_mod.ROLES:
            fam = self._role_family.get(role)
            if not fam:
                continue
            face = self._face_for_key(fam, self.query_one(f'#role-{role}-weight', Select).value)
            if face is None:
                continue
            lines.append((text, face['path'], face['index'], self.PX_BY_ROLE[role]))
        return lines

    def _preview_colors(self):
        fg, bg = '#ffffff', '#101010'
        pd = getattr(self.app, 'project_dir', None)
        if pd:
            sp = os.path.join(pd, 'scheme.json')
            if os.path.isfile(sp):
                try:
                    from .. import scheme as scheme_mod
                    pal = scheme_mod.derive_palette(load_json(sp))
                    fg, bg = pal['text'], pal['background_dark']
                except Exception:  # noqa: S110 — deliberate: unreadable scheme.json falls back to default colours
                    pass
        return fg, bg

    def _sharp_png_path(self):
        return os.path.join(os.environ.get('TMPDIR', '/tmp'),
                            f'motion-pipeline-preview-{os.getpid()}.png')

    def _sharp_preview(self):
        err = self.query_one('#error', Static)
        err.update('')
        try:
            lines = self._preview_lines()
            if not lines:
                raise ValueError('pick a font family in the list first')
            fg, bg = self._preview_colors()
            width_px = 44 * 2   # fixed sharp-preview width (the inline area is gone in 0.8.1)
            factor = width_px / 88.0
            scaled = [(text, path, idx, int(px * factor)) for text, path, idx, px in lines]
            img = font_preview.render_sample(scaled, width_px, fg, bg, scale=2.0)
            png = self._sharp_png_path()
            img.save(png)
            # reopen once the user closed Quick Look (qlmanage exits) — a bool flag never
            # reset, so the 2nd preview in a row was a no-op (2026-11-30)
            if self._sharp_proc is None or self._sharp_proc.poll() is not None:
                # viewer choice probed 2026-11-21: qlmanage kept (the user's existing Quick
                # Look workflow); the stable path + rewrite below is what makes it live
                self._sharp_proc = subprocess.Popen(['qlmanage', '-p', png],
                                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.query_one('#status', Static).update(f'sharp preview: {png}')
        except (ValueError, OSError) as e:
            err.update(f'error: {e}')

    def on_action(self, action_id):
        if action_id == 'sharp':
            self._sharp_preview()
            return
        if action_id != 'save':
            return
        err = self.query_one('#error', Static)
        err.update('')
        try:
            pdir = self.require_project()
            roles = {}
            for role in fonts_mod.ROLES:
                fam = self._role_family[role] or self._selected
                if not fam:
                    raise ValueError(f'role {role!r} has no family — pick a font in the list first')
                key = self.query_one(f'#role-{role}-weight', Select).value
                face = self._face_for_key(fam, key)
                if face is None:
                    raise ValueError(f'font gate: no {fam} face picked for {role} — pick a weight from the list')
                roles[role] = {'family': fam, 'weight': face['weight'], 'index': face['index'],
                               'file': bundled_ref(face['path']) if face['bundled'] else face['path']}
            p = project_mod.load(pdir)
            cfg = {'roles': fonts_mod.copy_client_faces(pdir, roles)}  # P5: copy client faces at SAVE
            fonts_mod.font_gate(pdir, {'fonts': cfg})                   # validate BEFORE write (finding 5)
            p['fonts'] = cfg
            project_mod.save(pdir, p)
            self.query_one('#status', Static).update(f'saved {project_json_path(pdir)}')
        except (ValueError, OSError, KeyError) as e:
            err.update(f'error: {e}')
