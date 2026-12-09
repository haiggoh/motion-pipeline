"""part 2 Part B Task 5: DesignScreen — the 'Design decisions' wizard replaces 'Text animation'."""
import json
import os

import pytest
from projfix import make_project
from textual.widgets import Button, RadioButton, RadioSet
from tui_probe import choose, on_screen

from motion_pipeline.tui.app import STEPS, MenuApp
from motion_pipeline.tui.design_screen import DesignScreen


async def _wait_page(scr, pilot, qid):
    from motion_pipeline import decisions
    qs = decisions.questions()
    i = [q.id for q in qs].index(qid)
    want = f'Design decisions — {i + 1} of {len(qs)}: {qs[i].title}'
    import time

    from textual.css.query import NoMatches
    deadline = time.monotonic() + 10     # generous: -n 12 starves the event loop
    while time.monotonic() < deadline:
        await pilot.pause(0.05)
        task = getattr(scr, '_render_task', None)
        if task is not None and not task.done():
            continue                     # the title updates FIRST; the body is still mounting
        try:
            if (str(scr.query_one('#page-title').render()) == want
                    and scr.query('#page-buttons')):   # mounted last by render_page
                return
        except NoMatches:
            continue
    raise AssertionError(f'page never fully rendered: {want!r}')

async def _wait_saved(scr, pilot):
    """A pressed Save is a queued message: wait for its status line, never one pause."""
    import time
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        await pilot.pause(0.05)
        if str(scr.query_one('#status').render()).startswith('saved') or str(scr.query_one('#error').render()):
            return
    raise AssertionError('Save never reported a result')

def _app_with_project(tmp_path):
    d = make_project(str(tmp_path / 'p'))
    app = MenuApp()
    app.project_dir = d
    return app, d


def _saved(d):
    return json.load(open(os.path.join(d, 'project.json')))


@pytest.mark.asyncio
async def test_counter_updates_live(tmp_path):
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        assert isinstance(app.screen, DesignScreen)
        scr.goto_page('chapters')                      # the page with the Something-else TextArea
        await _wait_page(scr, pilot, 'chapters')
        from textual.css.query import NoMatches
        for _ in range(100):
            await pilot.pause(0.05)
            try:
                ta = scr.query_one('#other'); break
            except NoMatches:
                continue
        else:
            raise AssertionError('#other never mounted')
        ta.text = 'a b c'
        ta.post_message(type(ta).Changed(ta))   # the real TextArea.Changed path
        await pilot.pause()
        rendered = str(scr.query_one('#counter').render())
        assert rendered == '3 words · 197 left', rendered


@pytest.mark.asyncio
async def test_over_limit_is_red_and_still_saves(tmp_path):
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page('chapters')
        await _wait_page(scr, pilot, 'chapters')
        from textual.css.query import NoMatches
        for _ in range(100):
            await pilot.pause(0.05)
            try:
                scr.query_one('#other'); break
            except NoMatches:
                continue
        text = ' '.join(['w'] * 201)
        scr.on_other_changed(text)
        await pilot.pause()
        counter = scr.query_one('#counter')
        assert str(counter.render()) == '201 words · 1 over', counter.render()
        err_colour = scr.query_one('.feedback-error').styles.color
        assert counter.styles.color == err_colour, (counter.styles.color, err_colour)
        assert counter.has_class('-over')
        scr.answer_current({'other': text})
        scr.save()
        await pilot.pause()
        assert _saved(d)['decisions']['chapters'] == {'other': text}


@pytest.mark.asyncio
async def test_skip_leaves_key_absent(tmp_path):
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page('style')
        await _wait_page(scr, pilot, 'style')
        scr.skip_current()
        scr.save()
        await pilot.pause()
        assert 'style' not in _saved(d).get('decisions', {}), _saved(d)['decisions']
        assert str(scr.query_one('#error').render()) == '', 'a skipped page must save cleanly, not error'


@pytest.mark.asyncio
async def test_answer_then_skip_removes_key(tmp_path):
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page('style')
        await _wait_page(scr, pilot, 'style')
        scr.answer_current('bold-shapes')
        scr.save()
        await pilot.pause()
        assert _saved(d)['decisions']['style'] == 'bold-shapes'
        scr.skip_current()
        scr.save()
        await pilot.pause()
        assert 'style' not in _saved(d)['decisions'], _saved(d)['decisions']


@pytest.mark.asyncio
async def test_page1_preset_writes_text_style(tmp_path):
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        assert scr.current_id() == 'text_animation'
        preset = next(iter(__import__('motion_pipeline.text_styles', fromlist=['STYLES']).STYLES))
        scr.answer_current(preset)
        scr.save()
        await pilot.pause()
        assert _saved(d)['text_style'] == preset
        assert _saved(d)['decisions']['text_animation'] == preset


@pytest.mark.asyncio
async def test_chapters_disabled_before_timings(tmp_path):
    app, d = _app_with_project(tmp_path)          # fresh project: no fresh timings yet
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page('chapters')
        await _wait_page(scr, pilot, 'chapters')
        assert scr.chapters_disabled(), 'chapters page must be disabled without fresh timings'
        scr.answer_current('key-moments')          # another page saves fine
        scr.goto_page('density')
        await _wait_page(scr, pilot, 'density')
        scr.answer_current('key-moments')
        scr.save()
        await pilot.pause()
        assert _saved(d)['decisions']['density'] == 'key-moments'


@pytest.mark.asyncio
async def test_menu_step_reaches_wizard(_isolated_config, tmp_path):
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        assert 'design' in [k for k, _l in STEPS]
        from motion_pipeline.tui.app import MenuScreen
        app.push_screen(MenuScreen())          # the app launches in step 0; Home is reached from there
        await pilot.pause()
        await choose(pilot, app.screen, 'design')
        await pilot.pause()
        assert isinstance(app.screen, DesignScreen), type(app.screen)
        assert app.screen.TITLE == 'Design decisions'
        assert on_screen(app, app.screen.query_one('#page-title'))


@pytest.mark.asyncio
async def test_page1_lists_styles_and_saves(tmp_path):
    """Ported from test_text_style.py: the wizard's page 1 IS the data-driven style list."""
    from motion_pipeline import text_styles
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        assert scr.current_id() == 'text_animation'
        radios = list(scr.query('#options RadioButton'))
        assert len(radios) == len(text_styles.STYLES) + 1   # + the 'Something else' row
        labels = [str(r.label) for r in radios]
        assert all(st.label in labels[i] for i, st in enumerate(text_styles.STYLES.values())), labels
        target = 'typewriter'
        scr.answer_current(target)
        scr.save()
        await pilot.pause()
        assert _saved(d)['text_style'] == target


@pytest.mark.asyncio
async def test_page1_is_data_driven(tmp_path, monkeypatch):
    from motion_pipeline import text_styles
    extra = text_styles.TextStyle(label='Zigzag (test row)', granularity='word', css='',
                                 layout=lambda *a: [], tween_js=lambda: '')
    monkeypatch.setitem(text_styles.STYLES, 'zigzag', extra)
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        radios = list(scr.query('#options RadioButton'))
        assert len(radios) == len(text_styles.STYLES) + 1
        assert any('Zigzag (test row)' in str(r.label) for r in radios)


@pytest.mark.asyncio
async def test_page_header_tracks_page_number_and_title(tmp_path):
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        from motion_pipeline import decisions
        qs = decisions.questions()
        assert str(scr.query_one('#page-title').render()) == f'Design decisions — 1 of {len(qs)}: {qs[0].title}'
        scr.goto_page('sfx')
        await _wait_page(scr, pilot, 'sfx')
        i = [q.id for q in qs].index('sfx')
        assert str(scr.query_one('#page-title').render()) == f'Design decisions — {i + 1} of {len(qs)}: {qs[i].title}'


@pytest.mark.asyncio
async def test_sfx_none_drops_loudness_on_disk(tmp_path):
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page('sfx'); await _wait_page(scr, pilot, 'sfx')
        scr.answer_current('subtle')
        scr.goto_page('sfx_loudness'); await _wait_page(scr, pilot, 'sfx_loudness')
        scr.answer_current('prominent')
        scr.save(); await pilot.pause()
        assert _saved(d)['decisions']['sfx_loudness'] == 'prominent'
        scr.goto_page('sfx'); await _wait_page(scr, pilot, 'sfx')
        scr.answer_current('none')            # change sfx to none AFTER loudness was saved
        scr.save(); await pilot.pause()
        dec = _saved(d)['decisions']
        assert dec['sfx'] == 'none' and 'sfx_loudness' not in dec, dec


@pytest.mark.asyncio
async def test_reentry_prefills_saved_answers(tmp_path):
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page('style'); await _wait_page(scr, pilot, 'style')
        scr.answer_current('data-viz')
        scr.save(); await pilot.pause()
        app.pop_screen()
        await pilot.pause()
        scr2 = DesignScreen()                 # re-open: must prefill from project.json
        app.push_screen(scr2)
        await pilot.pause()
        scr2.goto_page('style'); await _wait_page(scr2, pilot, 'style')
        sel = [r for r in scr2.query('#options RadioButton') if r.value]
        assert sel and sel[0].id == 'opt-data-viz', [r.id for r in sel]


@pytest.mark.asyncio
async def test_navigation_buttons_and_summary_page(tmp_path):
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await _wait_page(scr, pilot, 'text_animation')
        scr.query_one('#next', Button).press()
        await _wait_page(scr, pilot, 'text_mode')
        assert scr.current_id() == 'text_mode', scr.current_id()
        scr.query_one('#back', Button).press()
        await _wait_page(scr, pilot, 'text_animation')
        assert scr.current_id() == 'text_animation', scr.current_id()
        from motion_pipeline import decisions
        scr.goto_page(decisions.questions()[-1].id)
        await _wait_page(scr, pilot, decisions.questions()[-1].id)
        assert scr.query('#save'), 'last page must have the Save button'
        summary = str(scr.query_one('#summary').render())
        assert 'skipped — the AI will ask' in summary, summary


@pytest.mark.asyncio
async def test_click_radio_button_through_next_and_save(tmp_path):
    """Real UI path: click a RadioButton (not answer_current), Next, Save."""
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        await _wait_page(scr, pilot, 'text_animation')
        scr.goto_page('style'); await _wait_page(scr, pilot, 'style')
        await pilot.click('#opt-line-art')
        await pilot.pause()
        scr.query_one('#next', Button).press()
        await _wait_page(scr, pilot, 'density')
        scr.goto_page('skills'); await _wait_page(scr, pilot, 'skills')
        scr.query_one('#save', Button).press()
        await _wait_saved(scr, pilot)
        assert _saved(d)['decisions']['style'] == 'line-art', _saved(d).get('decisions')


@pytest.mark.asyncio
async def test_wait_page_returns_only_once_the_page_is_fully_mounted(tmp_path, monkeypatch):
    """The title updates before the body mounts; under load a title-only wait returned while
    #back/#next/#save were still missing (NoMatches under -n 12). Widen that window on purpose."""
    import asyncio
    slow_single = DesignScreen._render_single

    async def _slow(self, page, q):
        await asyncio.sleep(0.4)
        await slow_single(self, page, q)
    monkeypatch.setattr(DesignScreen, '_render_single', _slow)
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await _wait_page(scr, pilot, 'text_animation')
        scr.goto_page('style')
        await _wait_page(scr, pilot, 'style')
        assert scr.query('#back') and scr.query('#next'), 'buttons must be mounted when the wait returns'
        assert scr.query('#options RadioButton'), 'options must be mounted when the wait returns'


@pytest.mark.asyncio
async def test_click_chapter_checkbox_through_save(tmp_path, monkeypatch):
    """BLOCKER regression: clicking a chapter Checkbox must save the section NAME (str), not Content."""
    import json as _json

    from motion_pipeline import align
    monkeypatch.setattr(align, 'timing_is_fresh', lambda pd, p=None: True)
    app, d = _app_with_project(tmp_path)
    model = _json.load(open(os.path.join(d, 'transcript_model.json')))
    model['sections'] = [{'name': 'Intro'}, {'name': 'Chorus 2'}]
    _json.dump(model, open(os.path.join(d, 'transcript_model.json'), 'w'))
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page('chapters'); await _wait_page(scr, pilot, 'chapters')
        assert not scr.chapters_disabled()
        from textual.css.query import NoMatches
        for _ in range(100):                       # checkboxes mount after the title
            await pilot.pause(0.05)
            try:
                scr.query_one('#chk-1'); break
            except NoMatches:
                continue
        else:
            raise AssertionError('#chk-1 never mounted')
        await pilot.click('#chk-1')
        await pilot.pause()
        scr.goto_page('skills'); await _wait_page(scr, pilot, 'skills')
        scr.query_one('#save', Button).press()
        await _wait_saved(scr, pilot)
        dec = _saved(d).get('decisions', {})
        assert dec.get('chapters') == ['Chorus 2'], dec
        assert str(scr.query_one('#error').render()) == '', scr.query_one('#error').render()


@pytest.mark.asyncio
@pytest.mark.parametrize('size', [(80, 24), (120, 45)])
async def test_decisions_page_layout_and_theme(tmp_path, size):
    """0.9.1 Task 9: the choices are themed like the rest of the app (no default Textual box or
    grey fill), the nav buttons sit directly under the last choice, and the Something-else
    field takes no space until that choice is picked."""
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=size) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page('style')
        await _wait_page(scr, pilot, 'style')
        from textual.color import Color
        default_bg = Color.parse('ansi_default')
        rs = scr.query_one('#options', RadioSet)
        assert rs.styles.border_top[0] == '', f'RadioSet still framed: {rs.styles.border_top}'
        assert rs.styles.background == default_bg, rs.styles.background
        opts = list(rs.query(RadioButton))
        for rb in opts:
            assert rb.styles.background == default_bg, f'{rb.id} paints a surface: {rb.styles.background}'
            # toggle--button is a component class in Textual 8, not a DOM node — read its visual style
            bg = rb.get_visual_style('toggle--button').background
            assert bg is None or bg.ansi == -1, f'{rb.id} toggle paints: {bg}'
        await pilot.click(f'#{opts[0].id}')
        await pilot.pause(0.3)
        on_rb = [r for r in rs.query(RadioButton) if r.value]
        assert on_rb and on_rb[0].get_visual_style('toggle--button').foreground.ansi == 12, 'on toggle is not blue'
        last = opts[-1]
        btns = scr.query_one('#page-buttons')
        assert btns.region.y - last.region.bottom <= 1, (last.region, btns.region)
        other = scr.query_one('#other')
        assert other.styles.display == 'none', f'#other visible before picked: {other.styles.display}'
        assert other.region.height == 0, other.region
        y_before = btns.region.y
        await pilot.click('#opt-other')
        await pilot.pause(0.4)
        assert scr.query_one('#other').styles.display != 'none'
        assert scr.query_one('#other').region.height > 0
        assert scr.query_one('#page-buttons').region.y > y_before, 'buttons must move down when Other shows'


async def _chapters_page(tmp_path, pilot_size, monkeypatch):
    import json as _json

    from motion_pipeline import align
    monkeypatch.setattr(align, 'timing_is_fresh', lambda pd, p=None: True)
    app, d = _app_with_project(tmp_path)
    model = _json.load(open(os.path.join(d, 'transcript_model.json')))
    model['sections'] = [{'name': 'Intro'}, {'name': 'Verse 1'}, {'name': 'Chorus'}]
    _json.dump(model, open(os.path.join(d, 'transcript_model.json'), 'w'))
    return app


@pytest.mark.asyncio
@pytest.mark.parametrize('size', [(80, 24), (120, 45)])
async def test_toggles_draw_plain_circle_and_box_glyphs(tmp_path, size, monkeypatch):
    """0.9.2 (dogfood 0.9.1): the toggles still drew Textual's stock '▐●▌' / '▐X▌' blocks, and an
    unchecked box showed a faint X. Approved look: ○ / ● and ☐ / ☑, nothing around them."""
    app = await _chapters_page(tmp_path, size, monkeypatch)
    async with app.run_test(size=size) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page('style'); await _wait_page(scr, pilot, 'style')
        opts = list(scr.query_one('#options', RadioSet).query(RadioButton))
        await pilot.click(f'#{opts[0].id}'); await pilot.pause(0.3)
        texts = [str(rb.render()) for rb in opts]
        assert texts[0].lstrip().startswith('●'), texts[0]
        assert all(t.lstrip().startswith('○') for t in texts[1:]), texts
        scr.goto_page('chapters'); await _wait_page(scr, pilot, 'chapters')
        await pilot.click('#chk-1'); await pilot.pause(0.3)
        boxes = [str(scr.query_one(f'#chk-{i}').render()) for i in range(3)]
        assert boxes[1].lstrip().startswith('☑') and boxes[0].lstrip().startswith('☐'), boxes
        for t in texts + boxes:
            assert not set(t) & set('▐▌X'), f'stock toggle glyph left in {t!r}'


@pytest.mark.asyncio
@pytest.mark.parametrize('size', [(80, 24), (120, 45)])
async def test_chapter_checkboxes_are_single_spaced(tmp_path, size, monkeypatch):
    """0.9.2: each chapter checkbox took two rows (base.py's Checkbox padding-top for 3-row input
    rows) — the chapter list must read like the radio list, one row per choice."""
    app = await _chapters_page(tmp_path, size, monkeypatch)
    async with app.run_test(size=size) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page('chapters'); await _wait_page(scr, pilot, 'chapters')
        ys = [scr.query_one(f'#{i}').region.y for i in ('chk-0', 'chk-1', 'chk-2', 'chk-other')]
        assert [b - a for a, b in zip(ys, ys[1:])] == [1, 1, 1], ys


@pytest.mark.asyncio
@pytest.mark.parametrize('page', ['style', 'chapters'])
async def test_something_else_parts_hidden_until_picked(tmp_path, page, monkeypatch):
    """0.9.2: the word counter (and on the chapters page the 'free text replaces…' note) showed
    while Something else was unpicked; they belong to the field and appear with it."""
    app = await _chapters_page(tmp_path, (100, 30), monkeypatch)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page(page); await _wait_page(scr, pilot, page)
        parts = ['#other', '#counter'] + (['#other-note'] if page == 'chapters' else [])
        for p in parts:
            assert scr.query_one(p).region.height == 0, f'{p} shows before Something else is picked'
        await pilot.click('#opt-other' if page == 'style' else '#chk-other'); await pilot.pause(0.4)
        for p in parts:
            assert scr.query_one(p).region.height > 0, f'{p} still hidden after Something else picked'
        await pilot.click('#chk-other' if page == 'chapters' else f'#{scr.query(RadioButton).first().id}')
        await pilot.pause(0.4)
        for p in parts:
            assert scr.query_one(p).region.height == 0, f'{p} stays after Something else is un-picked'


@pytest.mark.asyncio
@pytest.mark.parametrize('page', ['style', 'chapters'])
async def test_each_page_opens_with_focus_on_its_choices(tmp_path, page, monkeypatch):
    """0.9.2 review (pty dogfood): focus started on the bottom 'Back to main menu' item, so ↓ moved
    nowhere visible and Enter LEFT the wizard without saving. Arrows must move between choices."""
    app = await _chapters_page(tmp_path, (100, 30), monkeypatch)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page(page); await _wait_page(scr, pilot, page)
        await pilot.pause(0.2)
        f = app.focused
        if page == 'style':
            assert isinstance(f, RadioSet) and f.id == 'options', f
        else:
            assert f is not None and f.id == 'chk-0', f
        await pilot.press('enter'); await pilot.pause(0.3)
        assert app.screen is scr, 'Enter on a fresh page must not leave the wizard'


@pytest.mark.asyncio
async def test_reentry_paints_the_saved_choice_filled_and_moves_it_on_a_new_pick(tmp_path):
    """0.9.2 review: the prefilled answer (value set before mount) must draw ● at first paint, and
    picking another must repaint the old one ○ — the glyph is a property, nothing refreshes it."""
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page('style'); await _wait_page(scr, pilot, 'style')
        scr.answer_current('data-viz')
        scr.save(); await pilot.pause()
        app.pop_screen(); await pilot.pause()
        scr2 = DesignScreen()
        app.push_screen(scr2); await pilot.pause()
        scr2.goto_page('style'); await _wait_page(scr2, pilot, 'style')
        await pilot.pause(0.2)
        glyph = {r.id: str(r.render()).lstrip()[0] for r in scr2.query('#options RadioButton')}
        assert glyph['opt-data-viz'] == '●' and list(glyph.values()).count('●') == 1, glyph
        other = next(i for i in glyph if i not in ('opt-data-viz', 'opt-other'))
        await pilot.click(f'#{other}'); await pilot.pause(0.3)
        glyph = {r.id: str(r.render()).lstrip()[0] for r in scr2.query('#options RadioButton')}
        assert glyph[other] == '●' and glyph['opt-data-viz'] == '○', glyph


@pytest.mark.asyncio
async def test_next_and_back_renders_are_tracked(tmp_path):
    """0.9.5: Back/Next/Skip started render_page as untracked tasks. render_page updates the
    title FIRST, so a waiter saw the new title over the OLD page's buttons (NoMatches '#back'
    under load), and two quick presses could render concurrently. Every page render the
    buttons start is now the screen's _render_task, still in flight when the handler returns."""
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await _wait_page(scr, pilot, 'text_animation')
        for bid, want in (('next', 'text_mode'), ('back', 'text_animation'), ('skip', 'text_mode')):
            scr.on_button_pressed(Button.Pressed(scr.query_one(f'#{bid}', Button)))
            task = getattr(scr, '_render_task', None)
            assert task is not None and not task.done(), f'{bid}: its page render is not tracked'
            await task
            # the NEW page's buttons, not the old one's: Back exists exactly off page 1
            assert scr.current_id() == want, (bid, scr.current_id())
            assert bool(scr.query('#back')) == (want != 'text_animation'), bid


@pytest.mark.asyncio
async def test_quick_second_press_cancels_the_first_render(tmp_path, monkeypatch):
    """0.9.5 QC: _start_render must cancel the in-flight render, so two quick presses run ONE
    render_page to completion, not two interleaved ones."""
    import asyncio
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await _wait_page(scr, pilot, 'text_animation')
        done = []
        orig = scr.render_page
        async def slow():
            await asyncio.sleep(0.3)
            await orig()
            done.append(1)
        monkeypatch.setattr(scr, 'render_page', slow)
        scr.on_button_pressed(Button.Pressed(scr.query_one('#next', Button)))
        first = scr._render_task
        scr.on_button_pressed(Button.Pressed(scr.query_one('#next', Button)))
        second = scr._render_task
        assert first is not second, 'each press starts its own tracked render'
        await asyncio.gather(first, second, return_exceptions=True)
        assert first.cancelled(), 'the first render must be cancelled by the second press'
        assert len(done) == 1, f'exactly one render_page completed, got {done}'


# ---- 0.10.0 Task 6.1 (RED until 6.2): pick-to-advance wizard, action rows under the page ----

async def _wait_title(scr, pilot, want, timeout=10):
    import time

    from textual.css.query import NoMatches
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        await pilot.pause(0.05)
        task = getattr(scr, '_render_task', None)
        if task is not None and not task.done():
            continue
        try:
            if str(scr.query_one('#page-title').render()) == want:
                return
        except NoMatches:
            continue
    got = str(scr.query_one('#page-title').render())
    raise AssertionError(f'page title never became {want!r} (got {got!r})')


def _is_cyan(st) -> bool:
    c = st.color
    return c is not None and (c.name in ('bright_cyan', 'color(14)') or c.number == 14)


@pytest.mark.asyncio
async def test_skip_is_first_option_and_advances(tmp_path):
    from motion_pipeline import decisions
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        await _wait_title(scr, pilot, 'Design decisions — 1 of 6: Text on screen')
        radios = list(scr.query('#options RadioButton'))
        assert str(radios[0].label).startswith('Skip'), str(radios[0].label)
        assert decisions.SKIP_LABEL in str(radios[0].label)
        await pilot.click(radios[0])
        await _wait_title(scr, pilot, 'Design decisions — 2 of 6: Graphics style')
        assert 'text_mode' not in scr._answers


@pytest.mark.asyncio
async def test_no_id_in_any_label(tmp_path):
    from motion_pipeline import decisions
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        await _wait_title(scr, pilot, 'Design decisions — 1 of 6: Text on screen')
        labels = [str(r.label) for r in scr.query('#options RadioButton')]
        assert labels, 'no options rendered'
        for l in labels:
            assert '(' not in l, l
        for l in (decisions.SKIP_LABEL, decisions.OTHER_LABEL):
            assert l and '(' not in l, l


@pytest.mark.asyncio
async def test_pick_advances_and_locks_cyan_bold(tmp_path):
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        await _wait_title(scr, pilot, 'Design decisions — 1 of 6: Text on screen')
        await pilot.click(scr.query_one('#opt-full', RadioButton))
        await _wait_title(scr, pilot, 'Design decisions — 2 of 6: Graphics style')
        assert scr._answers.get('text_mode') == 'full'
        await choose(pilot, scr, 'prev')
        await _wait_title(scr, pilot, 'Design decisions — 1 of 6: Text on screen')
        row = scr.query_one('#opt-full', RadioButton)
        assert row.value
        st = row.query_one('.toggle--label').rich_style
        assert _is_cyan(st), f'picked row is not cyan: {st}'
        assert st.bold, f'picked row is not bold: {st}'


@pytest.mark.asyncio
async def test_reclick_selected_answer_advances(tmp_path):
    """Review Focus 2: re-picking the already-selected answer must advance too
    (RadioSet.Changed does not fire for it — the click path handles it)."""
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        await _wait_title(scr, pilot, 'Design decisions — 1 of 6: Text on screen')
        await pilot.click(scr.query_one('#opt-full', RadioButton))
        await _wait_title(scr, pilot, 'Design decisions — 2 of 6: Graphics style')
        await choose(pilot, scr, 'prev')
        await _wait_title(scr, pilot, 'Design decisions — 1 of 6: Text on screen')
        await pilot.click(scr.query_one('#opt-full', RadioButton))
        await _wait_title(scr, pilot, 'Design decisions — 2 of 6: Graphics style')


@pytest.mark.asyncio
async def test_other_field_grows_and_collapses(tmp_path):
    from textual.widgets import TextArea
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        await _wait_title(scr, pilot, 'Design decisions — 1 of 6: Text on screen')
        await pilot.click(scr.query_one('#opt-other', RadioButton))
        await pilot.pause()
        ta = scr.query_one('#other', TextArea)
        assert not ta.has_class('hidden'), 'Something else must reveal the text field'
        assert ta.region.height == 1, f'starts one line high: {ta.region.height}'
        text = '\n'.join(f'line {i}' for i in range(8))
        ta.text = text
        await pilot.pause()
        assert ta.region.height == 6, f'grows with content, capped at 6: {ta.region.height}'
        scr.query_one('#options').focus()
        await pilot.pause()
        assert ta.has_class('hidden') or ta.region.height <= 1, 'must collapse on blur'
        assert ta.text == text, 'the full text is preserved, only the display collapses'
        collapsed = [w for w in scr.query('Static') if '[…]' in str(w.render())]
        assert collapsed, 'collapsed view must show the first line + " […]" marker'


@pytest.mark.asyncio
async def test_save_from_any_page(tmp_path):
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        await _wait_title(scr, pilot, 'Design decisions — 1 of 6: Text on screen')
        await choose(pilot, scr, 'next')
        await _wait_title(scr, pilot, 'Design decisions — 2 of 6: Graphics style')
        await choose(pilot, scr, 'next')
        await _wait_title(scr, pilot, 'Design decisions — 3 of 6: How many graphics')
        await pilot.click(scr.query_one('#opt-key-moments', RadioButton))
        await _wait_title(scr, pilot, 'Design decisions — 4 of 6: Sound effects')
        await choose(pilot, scr, 'save')
        await _wait_saved(scr, pilot)
        assert _saved(d)['decisions'].get('density') == 'key-moments'


@pytest.mark.asyncio
async def test_action_rows_follow_page_not_pinned(tmp_path):
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        await _wait_title(scr, pilot, 'Design decisions — 1 of 6: Text on screen')
        menu = scr.query_one('#actions')
        body = scr.query_one('#body')
        assert menu.region.y == body.region.y + body.region.height + 1, (menu.region, body.region)
        ids = [a for a, _l in scr.ACTIONS] + ['back']
        assert ids == ['prev', 'next', 'save', 'render-text', 'graphics', 'back'], ids
        labels = [str(menu.get_option(a).label) for a in ids]
        assert labels[-1] == 'Back to main menu', labels


@pytest.mark.asyncio
async def test_render_text_and_graphics_rows_gated(tmp_path):
    app = MenuApp()                      # no project open: both rows dim
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        menu = scr.query_one('#actions')
        assert menu.get_option('render-text').disabled
        assert menu.get_option('graphics').disabled
    app, d = _app_with_project(tmp_path)  # project with fresh timings: both enabled
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        await _wait_title(scr, pilot, 'Design decisions — 1 of 6: Text on screen')
        menu = scr.query_one('#actions')
        assert not menu.get_option('render-text').disabled
        assert not menu.get_option('graphics').disabled


@pytest.mark.asyncio
async def test_legacy_decision_ids_load_and_are_ignored(tmp_path):
    """Review Focus 3: a real 0.9.x project.json (all nine old ids) still loads — the legacy
    ids validate — but the wizard ignores them."""
    from motion_pipeline import project as project_mod
    app, d = _app_with_project(tmp_path)
    p = json.load(open(os.path.join(d, 'project.json')))
    p['decisions'] = {'text_animation': 'typewriter', 'chapters': ['Intro'], 'skills': 'look-up',
                      'style': 'bold-shapes'}
    json.dump(p, open(os.path.join(d, 'project.json'), 'w'))
    loaded = project_mod.load(d)
    assert loaded['decisions']['text_animation'] == 'typewriter'
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        await _wait_title(scr, pilot, 'Design decisions — 1 of 6: Text on screen')
        for legacy in ('text_animation', 'chapters', 'skills'):
            assert legacy not in scr._answers, legacy
        assert scr._answers.get('style') == 'bold-shapes'
