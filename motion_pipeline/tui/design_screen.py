"""DesignScreen — the 'Design decisions' wizard (part 2 Part B Task 5), replacing 'Text animation'.

One page per decisions.questions() row; answers land in project.json's menu-owned `decisions`
key (answered ids only — skipping REMOVES the id), and page 1's preset also writes `text_style`.
The chapters page needs fresh saved timings; sfx_loudness is dropped when sfx == 'none'."""
import json
import os
from typing import ClassVar

from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Checkbox, RadioButton, RadioSet, Static, TextArea

from .. import align, decisions
from .. import project as project_mod
from ..util import read_text
from .base import SubmenuScreen
from .theme import CheckChoice, RadioChoice

OTHER_PARTS = ('#other', '#counter', '#other-note')   # the Something-else field and what belongs to it


class DesignScreen(SubmenuScreen):
    TITLE = 'Design decisions'
    ACTIONS: ClassVar[list] = []          # the wizard's buttons live in the page body
    BODY_FILL = True
    # base.py's Checkbox padding-top lines checkboxes up with 3-row input rows; a choice list is 1 row each
    CSS = '#page Checkbox { padding: 0; height: 1; }'

    def compose_body(self):
        yield Static('', id='page-title', classes='title')
        with Vertical(id='page'):
            yield Static('…', id='page-body')
        yield Static('', id='status', classes='feedback')
        yield Static('', id='error', classes='feedback-error')

    async def on_mount(self):
        self._page = 0
        self._answers = {}
        self._load_saved()
        await self.render_page()

    # ---- state -------------------------------------------------------------
    def _qs(self):
        return decisions.questions()

    def current_id(self):
        return self._qs()[self._page].id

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
                self._answers[k] = v
            # an older project's text_style is the page-1 answer when no decision was saved yet
            if 'text_animation' not in self._answers and p.get('text_style'):
                self._answers['text_animation'] = p['text_style']

    def goto_page(self, qid):
        self._collect_page()          # navigation keeps the current page's selection too
        self._page = [q.id for q in self._qs()].index(qid)
        self._start_render()

    def _start_render(self):
        """Every page render goes through here, so _render_task always names the one in flight
        (0.9.5: Back/Next/Skip rendered untracked, and the title flips before the old body goes)."""
        import asyncio
        prior = getattr(self, '_render_task', None)
        if prior is not None and not prior.done():
            prior.cancel()          # two quick presses run one render, not two interleaved
        self._render_task = asyncio.get_running_loop().create_task(self.render_page())

    def answer_current(self, value):
        self._answers[self.current_id()] = value

    def skip_current(self):
        self._answers.pop(self.current_id(), None)

    def chapters_disabled(self):
        pd, p = self._project()
        if not pd or p is None:
            return True
        try:
            return not align.timing_is_fresh(pd, p)
        except (ValueError, OSError):
            return True

    # ---- rendering ---------------------------------------------------------
    async def render_page(self):
        import asyncio  # noqa: F401  (loop handle kept via _render_task)
        qs = self._qs()
        q = qs[self._page]
        title = self.query_one('#page-title', Static)
        title.update(f'Design decisions — {self._page + 1} of {len(qs)}: {q.title}')
        page = self.query_one('#page', Vertical)
        await page.remove_children()
        if q.id == 'chapters':
            await self._render_chapters(page)
        else:
            await self._render_single(page, q)
        row = []
        if self._page > 0:
            row.append(Button('‹ Back', id='back'))
        row.append(Button('Skip — let the AI ask', id='skip'))
        if self._page < len(qs) - 1:
            row.append(Button('Next ›', id='next'))
        else:
            row.append(Button('Save', id='save', variant='primary'))
            await page.mount(Static(self._summary_text(), id='summary', classes='muted'))
        await page.mount(Horizontal(*row, id='page-buttons'))
        # 0.9.2: start on the choices — focus on the bottom menu made Enter leave without saving
        first = [w for w in page.query('#options, #page Checkbox, #page-buttons Button') if not w.disabled]
        if first:
            first[0].focus()

    async def _render_single(self, page, q):
        buttons = [RadioChoice(f'{label}  ({preset})', id=f'opt-{preset}') for preset, label in q.options]
        buttons.append(RadioChoice('Something else:', id='opt-other'))
        rs = RadioSet(*buttons, id='options')
        await page.mount(rs)
        await page.mount(TextArea(id='other', classes='hidden'))
        await page.mount(Static(decisions.counter_text(''), id='counter', classes='muted hidden'))
        cur = self._answers.get(q.id)
        if isinstance(cur, str) and cur in {p for p, _l in q.options}:
            rs.query_one(f'#opt-{cur}', RadioButton).value = True
        elif isinstance(cur, dict):
            rs.query_one('#opt-other', RadioButton).value = True
            self._show_other(True)
            ta = page.query_one('#other', TextArea)
            ta.text = cur.get('other', '')
            self.on_other_changed(ta.text)

    async def _render_chapters(self, page):
        disabled = self.chapters_disabled()
        if disabled:
            await page.mount(Static('needs saved timings (step 5) — answer after the first align',
                              id='chapters-disabled', classes='feedback-error'))
        pd, _p = self._project()
        names = []
        if pd and os.path.isfile(os.path.join(pd, 'transcript_model.json')):
            try:
                names = [sec['name'] for sec in json.loads(read_text(os.path.join(pd, 'transcript_model.json')))['sections']]
            except (ValueError, OSError):
                names = []
        cur = self._answers.get('chapters')
        cur_list = cur if isinstance(cur, list) else []
        self._chapter_names = {}
        for i, name in enumerate(names):
            cb = CheckChoice(name, id=f'chk-{i}', disabled=disabled)
            self._chapter_names[f'chk-{i}'] = name
            if name in cur_list:
                cb.value = True
            await page.mount(cb)
        other_cb = CheckChoice('Something else:', id='chk-other', disabled=disabled)
        await page.mount(other_cb)
        await page.mount(Static('free text replaces the chapter picks', id='other-note', classes='muted hidden'))
        await page.mount(TextArea(id='other', classes='hidden'))
        await page.mount(Static(decisions.counter_text(''), id='counter', classes='muted hidden'))
        if isinstance(cur, dict):
            other_cb.value = True
            self._show_other(True)
            page.query_one('#other', TextArea).text = cur.get('other', '')
            self.on_other_changed(cur.get('other', ''))

    def _summary_text(self):
        lines = []
        for q in self._qs():
            v = self._answers.get(q.id)
            lines.append(f'{q.title} — {v if v is not None else "skipped — the AI will ask"}')
        return '\n'.join(lines)

    # ---- events ------------------------------------------------------------
    def _show_other(self, show):
        for sel in OTHER_PARTS:
            for w in self.query(sel):
                w.set_class(not show, 'hidden')

    def on_other_changed(self, text):
        if not self.query('#counter'):
            return
        counter = self.query_one('#counter', Static)
        counter.update(decisions.counter_text(text))
        over = decisions.word_count(text) > decisions.WORD_LIMIT
        counter.set_class(over, '-over')

    def on_text_area_changed(self, event: TextArea.Changed):
        self.on_other_changed(event.text_area.text)

    def on_checkbox_changed(self, event: Checkbox.Changed):
        if event.checkbox.id == 'chk-other' and self.query('#other'):
            ta = self.query_one('#other', TextArea)
            self._show_other(event.checkbox.value)
            if event.checkbox.value:
                self.on_other_changed(ta.text)

    def on_radio_set_changed(self, event: RadioSet.Changed):
        if not self.query('#other'):
            return
        rs = self.query_one('#options', RadioSet)
        pressed = rs.pressed_button
        ta = self.query_one('#other', TextArea)
        self._show_other(pressed is not None and pressed.id == 'opt-other')
        if pressed is not None and pressed.id == 'opt-other':
            self.on_other_changed(ta.text)

    def on_button_pressed(self, event: Button.Pressed):
        bid = event.button.id
        if bid == 'back':
            self._collect_page()          # keep the current page's selection
            if self._page > 0:
                self._page -= 1
                self._start_render()
        elif bid == 'skip':
            self.skip_current()
            self._advance()
        elif bid == 'next':
            self._collect_page()
            self._advance()
        elif bid == 'save':
            self._collect_page()
            self.save()

    def _advance(self):
        if self._page < len(self._qs()) - 1:
            self._page += 1
            self._start_render()

    def _collect_page(self):
        q = self._qs()[self._page]
        if q.id == 'chapters':
            other = self.query_one('#other', TextArea).text if not self.query_one('#other').has_class('hidden') else ''
            if other.strip():   # mutually exclusive, and the page says so: free text wins
                self._answers['chapters'] = {'other': other}
            else:
                chosen = [self._chapter_names.get(cb.id, str(cb.label))
                          for cb in self.query('#page Checkbox') if cb.value and cb.id != 'chk-other']
                if chosen:
                    self._answers['chapters'] = chosen
                else:
                    self._answers.pop('chapters', None)
            return
        rs = self.query_one('#options', RadioSet)
        sel = [r for r in rs.query(RadioButton) if r.value]
        if not sel:
            return
        rid = sel[0].id
        if rid == 'opt-other':
            text = self.query_one('#other', TextArea).text
            if text.strip():
                self._answers[q.id] = {'other': text}
            else:
                self._answers.pop(q.id, None)
        else:
            self._answers[q.id] = rid.removeprefix('opt-')

    def save(self):
        err = self.query_one('#error', Static)
        status = self.query_one('#status', Static)
        err.update('')
        try:
            pd = self.require_project()
            p = project_mod.load(pd)
            d = dict(self._answers)
            if d.get('sfx') == 'none':
                d.pop('sfx_loudness', None)
            p['decisions'] = d
            page1 = d.get('text_animation')
            if isinstance(page1, str):
                p['text_style'] = page1
            project_mod.save(pd, p)                    # validate() re-checks decisions
            left = decisions.skipped(p)
            status.update(f'saved {len(d)} decisions — {len(left)} left for the AI')
        except (ValueError, OSError) as e:
            err.update(f'error: {e}')
