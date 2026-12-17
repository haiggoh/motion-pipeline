"""ColoursScreen — CI colours of the CURRENT project (design §2 step 1, G3), with live
swatches + H/S/L fields and optional colour variants (0.5.0 Tasks 4/4b/4c).

One labelled row per colour: [name][swatch][hex][H][S][L]. Values are prefilled from the
project's scheme.json; each hex edit live-updates its swatch + H/S/L, and an H/S/L edit
updates hex + swatch. Off by default, the "Multiple colour variants" checkbox reveals a
variant picker: a variant is an OVERLAY (<project>/variants/<name>.json holding only the
colours that differ from the base), so it stays in sync with every other project change.
"""
import json
import os
from typing import ClassVar

from textual.containers import Horizontal, Vertical
from textual.widgets import Input, Label, RichLog, Select, Static

from .. import project as project_mod
from .. import scheme as scheme_mod
from .base import ActionMenu, SubmenuScreen
from .fonts_screen import CheckRow
from .grid_picker import GridPointPicker

COLOUR_KEYS = scheme_mod.COLOUR_KEYS
NEW_VARIANT = '__new__'


class PasteHexInput(Input):
    """Hex field that applies its restrict/max_length to PASTES too (B1): whitespace and one
    leading '#' are stripped, the rest lowercased; a valid 3/6-digit paste is accepted whole,
    anything else is refused with no change — never truncated into a wrong colour."""

    def _on_paste(self, event) -> None:
        text = (event.text or '').strip()
        text = text.removeprefix('#')
        text = text.lower()
        if len(text) in (3, 6) and all(c in '0123456789abcdef' for c in text):
            event.prevent_default()
            event.stop()
            self.value = text
        else:
            event.prevent_default()
            event.stop()   # invalid paste: leave the field exactly as it was


def scheme_path(project_dir):
    return scheme_mod.base_scheme_path(project_dir)


class ColoursScreen(SubmenuScreen):
    TITLE = 'CI colours'
    ACTIONS: ClassVar[list] = [('derive', 'Derive & preview'), ('save', 'Save colours'),
               ('fix', 'Fix contrast'), ('force', 'Save anyway (ignore contrast)'),
               ('test-frame', 'Test frame (frame 120)')]   # 0.10.0 Task 5: dim until scheme saved
    NEXT_STEP = ('fonts', 'Continue to Font')   # 0.10.0 Task 2: row below Back
    CSS = '#actions { margin: 0; }'   # the two contrast actions cost rows; keep 80x24 fitting
    CSS += '.title { padding: 0; }'   # reclaim a row so the menu keeps fitting at 80x24
    CSS += '#gradient-bar { height: 3; } #gradient-bar > .gradient-label { padding: 1 0 0 1; }'
    CSS += '#gradient-shape { width: 34; margin: 0 0 0 1; }'
    CSS += '#grid-picker { height: 10; }'   # 0.12 D7: always shown, below the swatches — a rough preview
    CSS += '#joblog { display: none; height: 3; }'          # hidden job log for the test-frame run
    CSS += '#error { dock: bottom; max-height: 6; }'     # 0.13 D25: failures + accent warns stay
                                                        # on screen at 80x40; longer content scrolls

    def compose_body(self):
        with Vertical(id='colour-rows'):
            for key in COLOUR_KEYS:
                with Horizontal(classes='colour-row'):
                    yield Static('', id=f'flag-{key}', classes='contrast-flag')
                    yield Label(scheme_mod.BG_LABEL.get(key, key.replace('_', ' ')), classes='colour-label')
                    yield Static('░░', id=f'swatch-{key}', classes='swatch -empty')
                    yield Label('#', classes='hash-label')   # fixed, outside the field (B1)
                    yield PasteHexInput(id=key, placeholder='rrggbb', classes='hexfield',
                                        restrict='[0-9a-fA-F]*', max_length=6)
                    yield Label('H', classes='hsl-label')
                    yield Input(id=f'h-{key}', placeholder='H', classes='hsl',
                                restrict='[0-9]*', max_length=3)
                    yield Label('S', classes='hsl-label')
                    yield Input(id=f's-{key}', placeholder='S', classes='hsl',
                                restrict='[0-9]*', max_length=3)
                    yield Label('L', classes='hsl-label')
                    yield Input(id=f'l-{key}', placeholder='L', classes='hsl',
                                restrict='[0-9]*', max_length=3)
        with Horizontal(id='variant-bar'):
            yield CheckRow('Multiple colour variants', value=False, id='multi')
            yield Select([('default', 'default')], id='variant', value='default',
                         allow_blank=False, classes='variant-select')
            yield Input(id='variant-name', placeholder='new variant name', classes='variant-name')
        # 0.12: its own row, right above the preview it drives — in the variant bar it truncated
        # 'Solid — backg…' and, with the variant fields shown, sat off-screen at 80 columns
        with Horizontal(id='gradient-bar'):
            yield Label('gradient', classes='gradient-label')
            yield Select(self._shape_options(), id='gradient-shape', allow_blank=False,
                         value='horizontal')
        yield GridPointPicker(id='grid-picker')

    def compose_after_actions(self):
        yield Static('', id='preview', classes='feedback')
        yield Static('', id='error', classes='feedback-error')
        yield RichLog(id='joblog', wrap=True, markup=False, max_lines=100)

    def _shape_options(self):
        """The gradient choices; each Solid option carries a swatch of its background's CURRENT
        colour (0.12 D6), rebuilt on every edit of that field."""
        from rich.text import Text
        opts = [('Horizontal', 'horizontal'), ('Vertical', 'vertical'),
                ('Diagonal (bottom left → top right)', 'diagonal'),
                ('Circular, centred', 'radial'), ('Circular, off-centre', 'radial-offset')]
        for n, key in ((1, 'background_dark'), (2, 'background_light')):
            label = Text(f'Solid — background {n}')
            try:
                label.append(' ').append('  ', style=f'on {scheme_mod.normalise_hex(self.query_one(f"#{key}", Input).value)}')
            except Exception:  # noqa: S110 — mid-edit or not mounted yet: the option shows no swatch
                pass
            opts.append((label, f'solid-{n}'))
        return opts

    def _refresh_shape_options(self):
        sel = self.query_one('#gradient-shape', Select)
        keep = sel.value
        sel.set_options(self._shape_options())
        sel.value = keep

    def _ui_gradient(self):
        """The gradient the screen shows: None for horizontal (absent key), else a scheme dict."""
        v = self.query_one('#gradient-shape', Select).value
        if not isinstance(v, str) or v == 'horizontal':
            return None
        if v.startswith('solid-'):
            return {'shape': 'solid', 'background': int(v[-1])}
        if v == 'radial-offset':
            pk = self.query_one('#grid-picker', GridPointPicker)
            return {'shape': 'radial-offset', 'center': [pk.i, pk.j]}
        return {'shape': v}

    def _refresh_preview(self):
        try:
            scheme = self._current_scheme()
        except ValueError:
            return   # invalid hex mid-edit: the preview keeps its last good state
        self.query_one('#grid-picker', GridPointPicker).set_scheme(scheme)

    # ---- state ------------------------------------------------------------------------
    def project_dir(self):
        return getattr(self.app, 'project_dir', None)

    def on_mount(self):
        self._echo = set()
        self._hsl_prev = {}   # last in-range raw value per H/S/L field (range refusal, B1)
        pd = self.project_dir()
        variants = scheme_mod.list_variants(pd) if pd else ['default']
        multi = len(variants) > 1
        self.query_one('#multi', CheckRow).value = multi
        self._refresh_variant_options(variants, 'default')
        self._show_variant_bar(multi)
        self.query_one('#actions', ActionMenu).set_enabled('fix', False)
        self.query_one('#actions', ActionMenu).set_enabled('force', False)
        self._contrast_shown = False
        self.load_variant('default')
        self._refresh_contrast()
        gsel = self.query_one('#gradient-shape', Select)
        self._refresh_shape_options()
        gsel.value = 'horizontal'
        if pd and os.path.isfile(scheme_path(pd)):
            try:
                with open(scheme_path(pd)) as f:
                    g = json.load(f).get('gradient', {})
                if g.get('shape') == 'solid':
                    gsel.value = f"solid-{g.get('background', 1)}"
                else:
                    gsel.value = g.get('shape', 'horizontal')
                if g.get('shape') == 'radial-offset' and g.get('center'):
                    pk = self.query_one('#grid-picker', GridPointPicker)
                    pk.i, pk.j = g['center']   # 0.12: reopening used to show (0, 0) and Save reset it
            except (ValueError, OSError):
                pass
        self._refresh_preview()
        self.query_one('#actions', ActionMenu).set_enabled(
            'test-frame', bool(pd and os.path.isfile(scheme_path(pd))))

    def _refresh_variant_options(self, variants, selected):
        sel = self.query_one('#variant', Select)
        sel.set_options([(v, v) for v in variants] + [('+ new variant', NEW_VARIANT)])
        sel.value = selected

    def _show_variant_bar(self, on):
        self.query_one('#variant', Select).display = on
        self.query_one('#variant-name', Input).display = on and self.current_variant() == NEW_VARIANT

    def current_variant(self):
        v = self.query_one('#variant', Select).value
        return v if isinstance(v, str) else 'default'

    def load_variant(self, name):
        """Fill the rows from the resolved variant (base for 'default')."""
        pd = self.project_dir()
        if not pd or not os.path.isfile(scheme_path(pd)):
            for k in COLOUR_KEYS:
                self._set_swatch(k, None)
            return
        try:
            s = scheme_mod.resolve_variant(pd, name)
        except ValueError as e:
            self.query_one('#error', Static).update(f'error: {e}')
            return
        for k in COLOUR_KEYS:
            self.set_colour(k, s[k])
        self._refresh_contrast()

    def _current_scheme(self):
        colours = {k: scheme_mod.normalise_hex(v) for k, v in self.current_colours().items()}
        pd = self.project_dir()
        g = self._ui_gradient()
        return scheme_mod.validate_scheme({'name': os.path.basename(pd) if pd else 'x', **colours,
                                           **({'gradient': g} if g else {})})

    def _refresh_contrast(self):
        """Red '!' on exactly the rows in a failing pair; #error names each pair and shows
        the concrete Fix; fix/force actions only exist while a failure is showing (B1)."""
        try:
            scheme = self._current_scheme()
        except ValueError:
            return   # invalid hex mid-edit: flags stay; the error surfaces at derive/save
        failures = scheme_mod.contrast_failures(scheme)
        warns = scheme_mod.accent_visibility(scheme)   # D25: readable yet invisible
        involved = {d['fg_key'] for d in failures} | {d['bg_key'] for d in failures}
        for k in COLOUR_KEYS:
            self.query_one(f'#flag-{k}', Static).update('!' if k in involved else '')
        err = self.query_one('#error', Static)
        menu = self.query_one('#actions', ActionMenu)
        if not failures:
            if warns:                       # a warning, never a blocker: no fix/force
                err.update('\n'.join(warns))
                self._contrast_shown = True
            elif self._contrast_shown:
                err.update('')
                self._contrast_shown = False
            menu.set_enabled('fix', False)
            menu.set_enabled('force', False)
            return
        lines = [f"{d['role']} on {scheme_mod.BG_LABEL[d['bg_key']]}: {d['ratio']:.2f}:1"
                 f" — needs at least {d['floor']}:1" for d in failures]
        lines += warns
        fix = scheme_mod.suggest_contrast_fix(scheme)
        applied = dict(scheme, **{e['key']: e['new'] for e in fix}) if fix else scheme
        for e in fix:
            keyname = e['key'].replace('_', ' ')
            verb = 'darken' if scheme_mod._oklab_L(e['new']) < scheme_mod._oklab_L(e['old']) \
                else 'lighten'
            r = min(scheme_mod.contrast(applied[k], applied[bg])
                    for bg in scheme_mod.text_backgrounds(applied) for k in ('text', 'accent'))
            lines.append(f'Fix: {verb} {keyname} → {e["new"]} (reaches {r:.1f}:1)')
        err.update('\n'.join(lines))
        self._contrast_shown = True
        menu.set_enabled('fix', bool(fix))
        menu.set_enabled('force', True)

    def set_colour(self, key, hexv):
        hh, ss, ll = scheme_mod.hex_to_hsl(hexv)
        self._set_field(key, hexv.lstrip('#'))   # the '#' lives in the label now (B1)
        self._set_field(f'h-{key}', str(hh))
        self._set_field(f's-{key}', str(ss))
        self._set_field(f'l-{key}', str(ll))
        self._set_swatch(key, hexv)

    def current_colours(self):
        return {k: self.query_one(f'#{k}', Input).value.strip() for k in COLOUR_KEYS}

    # ---- events -----------------------------------------------------------------------
    def on_check_row_toggled(self, event):
        if event.row.id == 'multi':
            if not event.row.value:
                self.query_one('#variant', Select).value = 'default'
            self._show_variant_bar(event.row.value)

    def on_screen_resume(self):
        super().on_screen_resume()
        pd = self.project_dir()
        self.query_one('#actions', ActionMenu).set_enabled(
            'test-frame', bool(pd and os.path.isfile(scheme_path(pd))))

    def on_select_changed(self, event):
        if event.select.id == 'gradient-shape':   # 0.12 D7: the preview follows; nothing is hidden
            self._refresh_preview()
            self._refresh_contrast()   # solid checks only its own background (D5)
            return
        if event.select.id != 'variant':
            return
        v = event.value
        self.query_one('#variant-name', Input).display = (v == NEW_VARIANT)
        if isinstance(v, str) and v != NEW_VARIANT:
            self.load_variant(v)

    def _set_field(self, wid, value):
        """Set a field programmatically and mark the resulting Changed event as an echo, so
        it is not mistaken for a user edit (v0.5.0 bug: a deferred H/S/L echo overwrote a
        just-typed invalid hex with the previous colour). Only marks when the value really
        changes — an unchanged value fires no event and would swallow the next real edit."""
        inp = self.query_one(f'#{wid}', Input)
        if inp.value != value:
            self._echo.add(wid)
            inp.value = value

    def on_input_changed(self, event: Input.Changed) -> None:
        """Live two-way sync: hex <-> HSL <-> swatch."""
        wid = event.input.id
        if wid in self._echo:
            self._echo.discard(wid)
            return
        if wid in COLOUR_KEYS:  # hex edited by the user
            # NB: never _set_field(wid, …) here — Input.value applies immediately but Changed
            # events queue, so rewriting the field would mark the NEXT queued edit as an echo
            # and swallow it (0.5.1 bug). The field keeps the raw text; canonicalise at the
            # swatch/HSL and at save.
            try:
                canon = scheme_mod.normalise_hex(event.value)  # accepts bare 'ffffff' too
            except ValueError:
                self._set_swatch(wid, None)  # invalid input: empty swatch, never a crash
                return
            hh, ss, ll = scheme_mod.hex_to_hsl(canon)
            self._set_field(f'h-{wid}', str(hh))
            self._set_field(f's-{wid}', str(ss))
            self._set_field(f'l-{wid}', str(ll))
            self._set_swatch(wid, canon)
            if wid.startswith('background_'):
                self._refresh_shape_options()   # the Solid options' swatches follow the edit
        elif wid and wid[0] in 'hsl' and wid[1:2] == '-':  # H/S/L edited by the user
            key = wid[2:]
            if key not in COLOUR_KEYS:
                return
            raw = event.value.strip()
            if raw.isdigit():
                cap = 360 if wid[0] == 'h' else 100
                if int(raw) > cap:
                    # refuse at input: restore the last in-range value, never clamp silently
                    prev = self._hsl_prev.get(wid, '')
                    self._echo.add(wid)
                    event.input.value = prev
                    return
                self._hsl_prev[wid] = raw
            else:
                self._hsl_prev[wid] = raw   # empty/invalid mid-edit: allow, gate at derive/save
            try:
                hh = float(self.query_one(f'#h-{key}', Input).value or 0)
                ss = float(self.query_one(f'#s-{key}', Input).value or 0)
                ll = float(self.query_one(f'#l-{key}', Input).value or 0)
            except ValueError:
                return
            hexv = scheme_mod.hsl_to_hex(hh, ss, ll)
            self._set_field(key, hexv.lstrip('#'))   # the '#' lives in the label now (B1)
            self._set_swatch(key, hexv)
        self._refresh_contrast()   # live contrast markers/messages (B1)
        self._refresh_preview()

    def _set_swatch(self, key, hexv):
        """A field value must never be able to crash the app: only a canonical '#rrggbb'
        (Textual's parser rejects bare hex) is ever assigned to the style."""
        sw = self.query_one(f'#swatch-{key}', Static)
        try:
            canon = scheme_mod.normalise_hex(hexv) if hexv else None
        except ValueError:
            canon = None
        sw.set_class(canon is None, '-empty')
        if canon:
            sw.update('')
            sw.styles.background = canon
        else:
            sw.update('░░')  # visible empty marker: no colour yet
            sw.styles.background = 'ansi_default'

    def on_action(self, action_id) -> None:
        err = self.query_one('#error', Static)
        err.update('')
        try:
            pd = self.require_project()
            # canonicalise on the way in: scheme.json always stores '#rrggbb', never bare hex
            colours = {k: scheme_mod.normalise_hex(v) for k, v in self.current_colours().items()}
            scheme = scheme_mod.validate_scheme({'name': os.path.basename(pd), **colours})
            g = self._ui_gradient()
            if g:
                scheme['gradient'] = g   # derive/save see the shape on screen (solid: D5)
            if action_id == 'test-frame':
                # 0.10.0 Task 5: render ONLY frame 120 through the normal path (--start/--end),
                # then Quick Look the PNG (same viewer mechanism as the font preview)
                import subprocess as sp
                import sys

                from .jobs import run_command
                pd2 = self.require_project()
                cmd = [sys.executable, '-P', '-m', 'motion_pipeline.render_cli',
                       '--project', pd2, '--mode', 'test', '--still-frame', '120']
                png = os.path.join(pd2, 'scratch', 'test-render', 'default', '_test_frame.png')

                def _done(rc):
                    if not self.query('#actions'):
                        return     # job-done on a removed screen (B2)
                    if rc == 0 and os.path.isfile(png):
                        self.query_one('#preview', Static).update(f'test frame (frame 120): {png}')
                        sp.Popen(['qlmanage', '-p', png], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
                    else:
                        self.query_one('#error', Static).update(f'test frame failed (exit {rc})')

                run_command(self.app, cmd, self.query_one('#joblog', RichLog), on_finish=_done)
                return
            if action_id == 'fix':
                fix = scheme_mod.suggest_contrast_fix(scheme)
                if not fix:
                    raise ValueError('no automatic fix reaches the contrast floors')
                for e in fix:
                    self.set_colour(e['key'], e['new'])
                self._refresh_contrast()
                self.query_one('#preview', Static).update(
                    'applied: ' + ', '.join(f'{e["key"]} → {e["new"]}' for e in fix))
                return
            if action_id == 'force':
                scheme = {**scheme, 'contrast_override': True}   # Save anyway: persisted
            if action_id == 'derive':
                warns = []
                p = scheme_mod.derive_palette(
                    dict(scheme, contrast_override=bool(scheme.get('contrast_override')))
                    if scheme.get('contrast_override') else scheme,
                    warn=warns.append)
                self.query_one('#preview', Static).update(self._palette_line(p))
                if warns:
                    err.update('\n'.join(warns))
            elif action_id in ('save', 'force'):
                variant = self.current_variant() if self.query_one('#multi', CheckRow).value else 'default'
                if variant == NEW_VARIANT:
                    variant = scheme_mod.check_variant_name(self.query_one('#variant-name', Input).value.strip())
                if variant == 'default':   # the gradient (absent key = horizontal) was set above
                    scheme_mod.save_scheme(scheme_path(pd), scheme)
                    self.query_one('#actions', ActionMenu).set_enabled('test-frame', True)
                    msg = f'saved {scheme_path(pd)}'
                else:
                    if not os.path.isfile(scheme_path(pd)):
                        raise ValueError('save the default colours first — a variant only overrides them')
                    ov = scheme_mod.save_variant(pd, variant, colours)
                    msg = f'saved variant {variant!r} ({len(ov)} colour(s) differ from default)'
                self._sync_project_variants(pd)
                self._refresh_variant_options(scheme_mod.list_variants(pd), variant)
                self._show_variant_bar(self.query_one('#multi', CheckRow).value)
                self.query_one('#preview', Static).update(msg)
        except ValueError as e:
            err.update(f'error: {e}')

    def _sync_project_variants(self, pd):
        pj = os.path.join(pd, 'project.json')
        p = project_mod.load(pd) if os.path.isfile(pj) else project_mod.default_project(os.path.basename(pd))
        p['variants'] = scheme_mod.list_variants(pd)
        project_mod.save(pd, p)

    @staticmethod
    def _palette_line(p):
        from rich.text import Text
        t = Text()
        for k in ('secondary_text', 'label_tint', 'particle_colour', 'highlight_bar'):
            t.append(f'{k.replace("_", " ")} ')
            t.append('  ', style=f'on {p[k]}')
            t.append('  ')
        t.append('gradient ')
        for stop in p['gradient_stops']:
            t.append('  ', style=f'on {stop}')
        return t
