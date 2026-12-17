"""DesignScreen — the 'Design decisions' wizard (0.10.0 Task 6): six questions, pick-to-advance.

One page per decisions.questions() row plus a summary page after the last. Answers land in
project.json's menu-owned `decisions` key (answered ids only — skipping REMOVES the id).
Picking an option (mouse or Enter, INCLUDING re-picking the current one) records it and
advances; Skip is the first option and advances without recording; Something else opens a
growing free-text field and does NOT auto-advance. Action rows are the ordinary ActionMenu
directly under the page: prev/next/save on every page, render-text + graphics gated, Back last.
Legacy 0.9.x decision ids load but are ignored here."""
import os
from typing import ClassVar

from textual import events
from textual.containers import Vertical
from textual.widgets import RadioButton, RadioSet, Static, TextArea

from .. import decisions
from .. import project as project_mod
from .base import SubmenuScreen
from .theme import RadioChoice

OTHER_MAX_LINES = 6   # the Something-else field grows to at most this many lines
WRAP_COLS = 72   # answer rows pre-wrap at this width (80-col terminal minus panel margins)

# 0.13.0 (D8/D19): the summary's takeover line, keyed by decisions.effective_text_mode
TAKEOVER_LINES = {
    'takeover': 'yes: the text steps aside where a big graphic tells the moment better',
    'keywords-takeover': 'yes: key words, and they step aside for the big graphic moments',
    'full': 'none: the graphics run alongside the text',
    'keywords': 'none: the graphics run alongside the key words',
    'none': 'none needed: graphics carry every moment',
}
DENSITY_NO_TEXT_HINT = 'With no text on screen, this sets how much moves at once.'


def _wrap_label(label):
    # a ToggleButton row clips anything past its width; RadioChoice keeps every line
    # (theme.py), so the wizard pre-wraps long answers — continuation lines align under
    # the ● glyph (1 glyph col + 1 pad col)
    import textwrap
    return '\n'.join(textwrap.wrap(label, width=WRAP_COLS, subsequent_indent='  '))


class _OtherArea(TextArea):
    """Blur does not bubble (events.Blur, bubble=False) — collapse via the widget itself."""

    def _on_blur(self, event: events.Blur) -> None:
        super()._on_blur(event)
        if isinstance(self.screen, DesignScreen):
            self.screen._collapse_other()


class PickRadioSet(RadioSet):
    """A RadioSet that posts Changed for EVERY user pick — including re-clicking the already
    pressed button, which the stock set swallows (it bounces the value off and back). One pick,
    one Changed, mouse or keyboard."""

    def _on_radio_button_changed(self, event: RadioButton.Changed) -> None:
        if not event.radio_button.value and self._pressed_button is event.radio_button:
            super()._on_radio_button_changed(event)      # restores value=True
            self.post_message(self.Changed(self, event.radio_button))
            return
        super()._on_radio_button_changed(event)


class DesignScreen(SubmenuScreen):
    TITLE = 'Design decisions'
    # nav above the questions (one line, side by side): the answer block grows and shrinks
    # with the option count, and nav buttons must not travel with it
    ACTIONS_ABOVE: ClassVar[list] = [('prev', '‹ Previous question'), ('next', 'Next question ›')]
    ACTIONS: ClassVar[list] = [('save', 'Save decisions'),
                               ('render-text', 'Render now — text animations only'),
                               ('graphics', 'Add motion graphics')]
    BODY_FILL = False
    # gap under the nav row; buffer between the questions and the action rows; blank line
    # after the action rows (before status/error)
    CSS = '#other { height: 1; min-height: 1; border: none; }'   # Something-else: one line high, no frame
    CSS += '#actions-above { height: auto; }'   # D3: the row hugs its content; the shared .action-gap below it IS the one blank line (margin-bottom would double it)
    CSS += '#actions { margin-top: 1; margin-bottom: 1; }'

    def compose_body(self):
        yield Static('', id='page-title', classes='title')
        with Vertical(id='page'):
            yield Static('…', id='page-body')

    def compose_after_actions(self):
        yield Static('', id='status', classes='feedback')
        yield Static('', id='error', classes='feedback-error')

    async def on_mount(self):
        self._page = 0
        self._answers = {}
        self._last_gesture = None
        self._load_saved()
        await self.render_page()
        self._sync_gates()

    def on_screen_resume(self):
        super().on_screen_resume()
        self._sync_gates()

    # ---- state -------------------------------------------------------------
    def _qs(self):
        return decisions.questions()

    def current_id(self):
        qs = self._qs()
        return qs[self._page].id if self._page < len(qs) else None

    def goto_page(self, qid):
        self._page = [q.id for q in self._qs()].index(qid)
        self._start_render()

    def answer_current(self, value):
        self._answers[self.current_id()] = value

    def skip_current(self):
        self._answers.pop(self.current_id(), None)

    def _project(self):
        pd = getattr(self.app, 'project_dir', None)
        if not pd or not os.path.isfile(os.path.join(pd, 'project.json')):
            return None, None
        try:
            loaded = project_mod.load(pd)
        except (ValueError, OSError):
            return pd, None
        return pd, loaded

    def _load_saved(self):
        _pd, p = self._project()
        if p:
            for k, v in p.get('decisions', {}).items():
                if k not in decisions.LEGACY_IDS:
                    self._answers[k] = v

    # ---- rendering ---------------------------------------------------------
    def _start_render(self):
        """Every page render goes through here, so _render_task always names the one in flight."""
        import asyncio
        prior = getattr(self, '_render_task', None)
        if prior is not None and not prior.done():
            prior.cancel()
        self._render_task = asyncio.get_running_loop().create_task(self.render_page())

    async def render_page(self):
        import asyncio  # noqa: F401
        qs = self._qs()
        title = self.query_one('#page-title', Static)
        page = self.query_one('#page', Vertical)
        await page.remove_children()
        if self._page >= len(qs):
            title.update('Design decisions — summary')
            await page.mount(Static(self._summary_text(), id='summary', classes='muted'))
        else:
            q = qs[self._page]
            title.update(f'Design decisions — {self._page + 1} of {len(qs)}: {q.title}')
            await self._render_single(page, q)
        self._sync_gates()
        if page.query('#options'):
            page.query_one('#options').focus()   # focus starts on the choices, never the menu

    async def _render_single(self, page, q):
        buttons = [RadioChoice(decisions.SKIP_LABEL, id='opt-skip')]
        buttons += [RadioChoice(_wrap_label(label), id=f'opt-{preset}') for preset, label in q.options]
        buttons.append(RadioChoice(decisions.OTHER_LABEL, id='opt-other'))
        rs = PickRadioSet(*buttons, id='options')
        if q.id == 'density' and self._answers.get('text_mode') == 'none':
            await page.mount(Static(DENSITY_NO_TEXT_HINT, id='density-hint', classes='muted'))
        await page.mount(rs)
        await page.mount(_OtherArea(id='other', classes='hidden'))
        await page.mount(Static('', id='other-collapsed', classes='muted hidden'))
        await page.mount(Static(decisions.counter_text(''), id='counter', classes='muted hidden'))
        cur = self._answers.get(q.id)
        if isinstance(cur, dict):
            with rs.prevent(RadioButton.Changed):   # prefilling must not look like a pick
                b = rs.query_one('#opt-other', RadioButton)
                b.value = True
                rs._pressed_button = b
            self._show_other(True)
            ta = page.query_one('#other', TextArea)
            ta.text = cur['other']
            self.on_other_changed(ta.text)
        elif isinstance(cur, str) and cur in {p for p, _l in q.options}:
            with rs.prevent(RadioButton.Changed):
                b = rs.query_one(f'#opt-{cur}', RadioButton)
                b.value = True
                rs._pressed_button = b

    def _summary_text(self):
        lines = []
        for q in self._qs():
            v = self._answers.get(q.id)
            if v is None:
                lines.append(f'{q.title} — skipped — the AI asks')
            elif isinstance(v, dict):
                lines.append(f'{q.title} — the user\'s own brief')
            else:
                labels = {**decisions.LEGACY_LABELS.get(q.id, {}), **dict(q.options)}
                lines.append(f'{q.title} — {labels.get(v, v)}')
        lines.append(f'Takeovers — {self._takeover_line()}')
        return '\n'.join(lines)

    def _takeover_line(self):
        """D8/D19: what the text × density answers mean for takeovers, in words."""
        tm, den = self._answers.get('text_mode'), self._answers.get('density')
        if isinstance(tm, dict):
            return 'from your own brief: the AI maps it onto key words and takeovers'
        if tm is None:
            return 'decided by "Text on screen" (skipped — the AI asks)'
        if tm in ('full', 'keywords') and den is None:
            return 'decided by "How many graphics" (skipped — the AI asks)'
        return TAKEOVER_LINES[decisions.effective_text_mode({'decisions': self._answers})]

    # ---- picking -----------------------------------------------------------
    def on_radio_set_changed(self, event: RadioSet.Changed):
        pressed = event.radio_set.pressed_button
        if pressed is not None:
            self._pick(pressed)

    def _pick(self, radio):
        qid = self.current_id()
        if qid is None:
            return
        rid = radio.id
        # one user click can dispatch RadioSet.Changed more than once, and a duplicate may
        # arrive even after the user navigated back — swallow both: a duplicate is either for
        # the page we just left (last_pick) or names a button that is not the current set's
        # pressed button (stale set). A legit re-click is the current set's pressed button.
        import time
        now = time.monotonic()
        lg = getattr(self, '_last_gesture', None)
        if lg and lg[0] == rid and now - lg[1] < 0.03:
            return          # one user click can dispatch Changed twice; duplicates arrive together
        self._last_gesture = (rid, now)
        sets = self.query('#options')
        if sets and radio is not sets[0].pressed_button:
            return
        q = self._qs()[self._page]
        if rid not in ('opt-skip', 'opt-other') and rid.removeprefix('opt-') not in {p for p, _l in q.options}:
            return          # stale event from a previous page's radio set
        if rid == 'opt-skip':
            self._answers.pop(qid, None)
            self._advance()
        elif rid == 'opt-other':
            radio.value = True
            self._show_other(True)
            self.query_one('#other', TextArea).focus()
        else:
            self._answers[qid] = rid.removeprefix('opt-')
            radio.value = True
            self._advance()

    def _advance(self):
        if self._page < len(self._qs()):
            self._page += 1
            self._start_render()

    def _collect_page(self):
        qid = self.current_id()
        if qid is None or not self.query('#options'):
            return
        sel = [r for r in self.query_one('#options', RadioSet).query(RadioButton) if r.value]
        if not sel:
            return
        rid = sel[0].id
        if rid == 'opt-skip':
            self._answers.pop(qid, None)
        elif rid == 'opt-other':
            text = self.query_one('#other', TextArea).text
            if text.strip():
                self._answers[qid] = {'other': text}
            else:
                self._answers.pop(qid, None)
        else:
            self._answers[qid] = rid.removeprefix('opt-')

    # ---- actions -----------------------------------------------------------
    def on_action(self, action_id):
        if action_id == 'prev':
            if self._page > 0:
                self._page -= 1
                self._start_render()
        elif action_id == 'next':
            self._advance()
        elif action_id == 'save':
            self.save()
        elif action_id == 'render-text':
            self.save()
            # 0.11.5: this route IS the text-only render — the render screen arrives ticked
            self.app.goto_step('render', text_only=True)
        elif action_id == 'graphics':
            self.save()
            self.app.goto_step('graphics')

    def _sync_gates(self):
        if not self.query('#actions'):
            return
        menu = self.query_one('#actions')
        pd = getattr(self.app, 'project_dir', None)
        fresh = False
        if pd:
            from .. import align
            try:
                fresh = align.timing_is_fresh(pd, project_mod.load(pd))
            except Exception:
                fresh = False
        menu.set_enabled('render-text', fresh)
        menu.set_enabled('graphics', bool(getattr(self.app, 'graphics_step_enabled', lambda: False)()))

    def save(self):
        err = self.query_one('#error', Static)
        status = self.query_one('#status', Static)
        err.update('')
        try:
            pd = self.require_project()
            p = project_mod.load(pd)
            self._collect_page()
            d = dict(self._answers)
            if d.get('sfx') == 'none':
                d.pop('sfx_loudness', None)
            p['decisions'] = d
            project_mod.save(pd, p)                    # validate() re-checks decisions
            left = decisions.skipped(p)
            status.update(f'saved {len(d)} decisions — {len(left)} left for the AI')
        except (ValueError, OSError) as e:
            err.update(f'error: {e}')

    # ---- something-else field ----------------------------------------------
    def _show_other(self, show):
        for sel in ('#other', '#counter'):
            for w in self.query(sel):
                w.set_class(not show, 'hidden')
        for w in self.query('#other-collapsed'):
            w.set_class(True, 'hidden') if show else w.set_class(False, 'hidden')
        if show:
            ta = self.query_one('#other', TextArea)
            ta.styles.height = 1
            ta.styles.min_height = 1

    def _collapse_other(self):
        ta = self.query_one('#other', TextArea)
        if ta.has_class('hidden'):
            return
        first = ta.text.splitlines()[0] if ta.text.strip() else ''
        self.query_one('#other-collapsed', Static).update(first + ' […]' if first else '')
        for sel in ('#other', '#counter'):
            for w in self.query(sel):
                w.set_class(True, 'hidden')
        for w in self.query('#other-collapsed'):
            w.set_class(False, 'hidden')

    def on_other_changed(self, text):
        if not self.query('#counter'):
            return
        counter = self.query_one('#counter', Static)
        counter.update(decisions.counter_text(text))
        over = decisions.word_count(text) > decisions.WORD_LIMIT
        counter.set_class(over, '-over')
        ta = self.query_one('#other', TextArea)
        ta.styles.height = min(OTHER_MAX_LINES, max(1, text.count('\n') + 1))

    def on_text_area_changed(self, event: TextArea.Changed):
        self.on_other_changed(event.text_area.text)
