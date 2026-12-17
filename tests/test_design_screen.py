"""part 2 Part B Task 5: DesignScreen — the 'Design decisions' wizard replaces 'Text animation'."""
import json
import os

import pytest
from projfix import make_project
from textual.widgets import RadioButton, RadioSet
from tui_probe import choose, on_screen

from motion_pipeline.tui.app import STEPS, MenuApp
from motion_pipeline.tui.design_screen import DesignScreen


async def _wait_page(scr, pilot, qid):
    """Wait until the named question's page is fully rendered (title + options mounted)."""
    from motion_pipeline import decisions
    qs = decisions.questions()
    i = [q.id for q in qs].index(qid)
    want = f'Design decisions — {i + 1} of {len(qs)}: {qs[i].title}'
    await _wait_title(scr, pilot, want)
    import time

    from textual.css.query import NoMatches
    deadline = time.monotonic() + 10     # generous: -n 12 starves the event loop
    while time.monotonic() < deadline:
        await pilot.pause(0.05)
        try:
            if str(scr.query_one('#page-title').render()) == want and scr.query('#options RadioButton'):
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
        scr.goto_page('style')
        await _wait_page(scr, pilot, 'style')
        await pilot.click('#opt-other')          # Something else reveals the TextArea
        await pilot.pause()
        ta = scr.query_one('#other')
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
        scr.goto_page('style')
        await _wait_page(scr, pilot, 'style')
        await pilot.click('#opt-other')
        await pilot.pause()
        text = ' '.join(['w'] * 201)
        scr.query_one('#other').text = text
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
        assert _saved(d)['decisions']['style'] == {'other': text}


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
        scr.answer_current('geometric')
        scr.save()
        await pilot.pause()
        assert _saved(d)['decisions']['style'] == 'geometric'
        scr.skip_current()
        scr.save()
        await pilot.pause()
        assert 'style' not in _saved(d)['decisions'], _saved(d)['decisions']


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
async def test_style_page_lists_the_style_table(tmp_path):
    """The Graphics style page renders decisions.GENRE_OPTIONS, Skip first, Something else last."""
    from motion_pipeline import decisions
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page('style')
        await _wait_page(scr, pilot, 'style')
        ids = [r.id for r in scr.query('#options RadioButton')]
        assert ids[0] == 'opt-skip' and ids[-1] == 'opt-other', ids
        assert ids[1:-1] == [f'opt-{p}' for p, _l in decisions.GENRE_OPTIONS], ids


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
    """0.11.5: loudness and colour are no longer asked — they are defaults the AI may deviate
    from. With sfx = none there is no loudness to record: the saved decisions hold only the
    ASKED ids (the wizard cannot answer a question it does not ask)."""
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        from motion_pipeline import decisions
        scr.goto_page('sfx'); await _wait_page(scr, pilot, 'sfx')
        i = [q.id for q in decisions.questions()].index('sfx')
        assert str(scr.query_one('#page-title').render()) == \
            f'Design decisions — {i + 1} of {len(decisions.questions())}: Sound effects'
        await pilot.click('#opt-none')
        await _wait_title(scr, pilot, 'Design decisions — summary')
        await choose(pilot, scr, 'save'); await _wait_saved(scr, pilot)
        dec = _saved(d)['decisions']
        assert dec['sfx'] == 'none', dec
        assert 'sfx_loudness' not in dec and 'colour' not in dec, dec
        # a project that DID answer them keeps them (validation still accepts the ids)
        from motion_pipeline import project as project_mod
        pp = project_mod.load(d)
        pp['decisions']['sfx_loudness'] = 'quiet'
        pp['decisions']['colour'] = 'accent'
        project_mod.save(d, pp)                            # must not raise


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
async def test_navigation_and_summary_page(tmp_path):
    from motion_pipeline import decisions
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await _wait_page(scr, pilot, 'text_mode')
        await choose(pilot, scr, 'next')
        await _wait_page(scr, pilot, 'density')          # 0.13 (D8): density is page 2
        assert scr.current_id() == 'density', scr.current_id()
        await choose(pilot, scr, 'prev')
        await _wait_page(scr, pilot, 'text_mode')
        assert scr.current_id() == 'text_mode', scr.current_id()
        scr.goto_page(decisions.questions()[-1].id)
        await _wait_page(scr, pilot, decisions.questions()[-1].id)
        await choose(pilot, scr, 'next')          # past the last question -> the summary page
        await _wait_title(scr, pilot, 'Design decisions — summary')
        summary = str(scr.query_one('#summary').render())
        assert 'skipped — the AI asks' in summary, summary


@pytest.mark.asyncio
async def test_click_radio_button_then_save_from_the_landed_page(tmp_path):
    """Real UI path: click a RadioButton (pick-to-advance), then Save from the page it lands on."""
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page('style'); await _wait_page(scr, pilot, 'style')
        await pilot.click('#opt-line-art')        # advances to sfx (0.13: style is page 3)
        await _wait_page(scr, pilot, 'sfx')
        await choose(pilot, scr, 'save')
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
        await _wait_page(scr, pilot, 'text_mode')
        scr.goto_page('style')
        await _wait_page(scr, pilot, 'style')
        assert scr.query('#actions'), 'action rows must be mounted when the wait returns'
        assert scr.query('#options RadioButton'), 'options must be mounted when the wait returns'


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
        await pilot.click(f'#{opts[1].id}')       # a real option (opts[0] is Skip): pick-to-advance
        await pilot.pause(0.3)
        await choose(pilot, scr, 'prev')           # back to the style page to inspect the picked row
        await _wait_page(scr, pilot, 'style')
        rs = scr.query_one('#options', RadioSet)
        on_rb = [r for r in rs.query(RadioButton) if r.value]
        assert on_rb and on_rb[0].get_visual_style('toggle--button').foreground.ansi == 12, 'on toggle is not blue'
        last = list(rs.query(RadioButton))[-1]
        actions = scr.query_one('#actions')
        # the action rows keep at least one blank row under the questions — the user-requested
        # buffer, so they neither touch the options nor sit flush against the block
        assert actions.region.y - last.region.bottom >= 1, (last.region, actions.region)
        other = scr.query_one('#other')
        assert other.styles.display == 'none', f'#other visible before picked: {other.styles.display}'
        assert other.region.height == 0, other.region
        await pilot.click('#opt-other')
        await pilot.pause(0.4)
        assert scr.query_one('#other').styles.display != 'none'
        assert scr.query_one('#other').region.height > 0
        # the buffer survives the Something-else field opening: still separated, never overlapping
        other = scr.query_one('#other')
        assert scr.query_one('#actions').region.y >= other.region.y + other.region.height + 1, (
            other.region, scr.query_one('#actions').region)
        assert scr.query_one('#actions-above').region.y <= scr.query_one('#body').region.y, 'nav must stay above'


@pytest.mark.asyncio
@pytest.mark.parametrize('size', [(80, 24), (120, 45)])
async def test_toggles_draw_plain_circle_glyphs(tmp_path, size):
    """0.9.2 (dogfood 0.9.1): the radios must not draw Textual's stock '▐●▌' block. Approved look:
    ○ / ●, nothing around them."""
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=size) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page('style'); await _wait_page(scr, pilot, 'style')
        await pilot.click('#opt-geometric')       # pick-to-advance, then back to inspect
        await pilot.pause(0.3)
        await choose(pilot, scr, 'prev'); await _wait_page(scr, pilot, 'style')
        opts = list(scr.query_one('#options', RadioSet).query(RadioButton))
        texts = [str(rb.render()) for rb in opts]
        assert texts[1].lstrip().startswith('●'), texts[1]
        assert all(t.lstrip().startswith('○') for i, t in enumerate(texts) if i != 1), texts
        for t in texts:
            assert not set(t) & set('▐▌X'), f'stock toggle glyph left in {t!r}'


@pytest.mark.asyncio
@pytest.mark.parametrize('page', ['style'])
async def test_something_else_parts_hidden_until_picked(tmp_path, page):
    """0.9.2: the word counter belongs to the Something-else field — hidden until it is picked,
    and collapsed away again on blur."""
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page(page); await _wait_page(scr, pilot, page)
        for p in ('#other', '#counter'):
            assert scr.query_one(p).region.height == 0, f'{p} shows before Something else is picked'
        await pilot.click('#opt-other'); await pilot.pause(0.4)
        for p in ('#other', '#counter'):
            assert scr.query_one(p).region.height > 0, f'{p} still hidden after Something else picked'
        scr.query_one('#options').focus(); await pilot.pause(0.4)   # blur collapses the field
        for p in ('#other', '#counter'):
            assert scr.query_one(p).region.height == 0, f'{p} stays visible after blur'
        assert scr.query_one('#other-collapsed').region.height > 0, 'collapsed preview must show'


@pytest.mark.asyncio
@pytest.mark.parametrize('page', ['style'])
async def test_each_page_opens_with_focus_on_its_choices(tmp_path, page):
    """0.9.2 review (pty dogfood): focus started on the bottom 'Back to main menu' item, so ↓ moved
    nowhere visible and Enter LEFT the wizard without saving. Focus must start on the choices."""
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        scr.goto_page(page); await _wait_page(scr, pilot, page)
        await pilot.pause(0.2)
        f = app.focused
        assert isinstance(f, RadioSet) and f.id == 'options', f   # focus starts on the choices
        before = str(scr.query_one('#page-title').render())
        await pilot.press('enter'); await pilot.pause(0.3)
        assert app.screen is scr, 'Enter on a fresh page must not leave the wizard'
        after = str(scr.query_one('#page-title').render())
        assert after != before, f'Enter on the focused choice must pick-and-advance: {before!r} -> {after!r}'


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
        await pilot.click('#opt-line-art'); await pilot.pause(0.3)   # pick-to-advance leaves the page
        await choose(pilot, scr2, 'prev'); await _wait_page(scr2, pilot, 'style')
        glyph = {r.id: str(r.render()).lstrip()[0] for r in scr2.query('#options RadioButton')}
        assert glyph['opt-line-art'] == '●' and glyph['opt-data-viz'] == '○', glyph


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
        await _wait_page(scr, pilot, 'text_mode')
        for action, want in (('next', 'density'), ('prev', 'text_mode'), ('next', 'density')):
            scr.on_action(action)
            task = getattr(scr, '_render_task', None)
            assert task is not None and not task.done(), f'{action}: its page render is not tracked'
            await task
            assert scr.current_id() == want, (action, scr.current_id())


@pytest.mark.asyncio
async def test_quick_second_press_cancels_the_first_render(tmp_path, monkeypatch):
    """0.9.5 QC: _start_render must cancel the in-flight render, so two quick presses run ONE
    render_page to completion, not two interleaved ones."""
    import asyncio
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await _wait_page(scr, pilot, 'text_mode')
        done = []
        orig = scr.render_page
        async def slow():
            await asyncio.sleep(0.3)
            await orig()
            done.append(1)
        monkeypatch.setattr(scr, 'render_page', slow)
        scr.on_action('next')
        first = scr._render_task
        scr.on_action('next')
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
        await _wait_title(scr, pilot, 'Design decisions — 1 of 4: Text on screen')
        radios = list(scr.query('#options RadioButton'))
        assert str(radios[0].label).startswith('Skip'), str(radios[0].label)
        assert decisions.SKIP_LABEL in str(radios[0].label)
        await pilot.click(radios[0])
        await _wait_title(scr, pilot, 'Design decisions — 2 of 4: How many graphics')
        assert 'text_mode' not in scr._answers


@pytest.mark.asyncio
async def test_no_id_in_any_label(tmp_path):
    from motion_pipeline import decisions
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        await _wait_title(scr, pilot, 'Design decisions — 1 of 4: Text on screen')
        radios = list(scr.query('#options RadioButton'))
        assert radios, 'no options rendered'
        for r in radios:
            preset = r.id.removeprefix('opt-')
            assert f'({preset})' not in str(r.label), \
                f'id {preset!r} in brackets leaked into label {r.label!r}'
        for q in decisions.questions():
            for preset, label in q.options:
                assert f'({preset})' not in label, (q.id, preset, label)
        assert decisions.SKIP_LABEL and decisions.OTHER_LABEL


@pytest.mark.asyncio
async def test_pick_advances_and_locks_cyan_bold(tmp_path):
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        await _wait_title(scr, pilot, 'Design decisions — 1 of 4: Text on screen')
        await pilot.click(scr.query_one('#opt-full', RadioButton))
        await _wait_title(scr, pilot, 'Design decisions — 2 of 4: How many graphics')
        assert scr._answers.get('text_mode') == 'full'
        await choose(pilot, scr, 'prev')
        await _wait_title(scr, pilot, 'Design decisions — 1 of 4: Text on screen')
        row = scr.query_one('#opt-full', RadioButton)
        assert row.value
        st = row.get_visual_style('toggle--label').rich_style   # computed style of the picked row's text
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
        await _wait_title(scr, pilot, 'Design decisions — 1 of 4: Text on screen')
        await pilot.click(scr.query_one('#opt-full', RadioButton))
        await _wait_title(scr, pilot, 'Design decisions — 2 of 4: How many graphics')
        await choose(pilot, scr, 'prev')
        await _wait_title(scr, pilot, 'Design decisions — 1 of 4: Text on screen')
        await pilot.click(scr.query_one('#opt-full', RadioButton))
        await _wait_title(scr, pilot, 'Design decisions — 2 of 4: How many graphics')


@pytest.mark.asyncio
async def test_other_field_grows_and_collapses(tmp_path):
    from textual.widgets import TextArea
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        await _wait_title(scr, pilot, 'Design decisions — 1 of 4: Text on screen')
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
        await _wait_title(scr, pilot, 'Design decisions — 1 of 4: Text on screen')
        await choose(pilot, scr, 'next')
        await _wait_title(scr, pilot, 'Design decisions — 2 of 4: How many graphics')
        await pilot.click(scr.query_one('#opt-key-moments', RadioButton))
        await _wait_title(scr, pilot, 'Design decisions — 3 of 4: Graphics style — genre')
        await choose(pilot, scr, 'next')
        await _wait_title(scr, pilot, 'Design decisions — 4 of 4: Sound effects')
        await choose(pilot, scr, 'save')
        await _wait_saved(scr, pilot)
        assert _saved(d)['decisions'].get('density') == 'key-moments'


@pytest.mark.asyncio
async def test_action_rows_below_questions_with_buffer(tmp_path):
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        await _wait_title(scr, pilot, 'Design decisions — 1 of 4: Text on screen')
        menu = scr.query_one('#actions')
        body = scr.query_one('#body')
        assert menu.region.y == body.region.y + body.region.height + 1, (menu.region, body.region)
        # prev/next live in the nav row ABOVE the questions (0.11.4), not in this menu
        assert [a for a, _l in scr.ACTIONS_ABOVE] == ['prev', 'next']
        ids = [a for a, _l in scr.ACTIONS] + ['back']
        assert ids == ['save', 'render-text', 'graphics', 'back'], ids
        labels = [str(menu.get_option(a).prompt) for a in ids]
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
    from motion_pipeline import align, project as project_mod
    tp = os.path.join(d, 'timing.json')
    doc = json.load(open(tp))
    doc['inputs'] = align.inputs_fingerprint(d, project_mod.load(d))
    json.dump(doc, open(tp, 'w'))
    async with app.run_test(size=(100, 30)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        await _wait_title(scr, pilot, 'Design decisions — 1 of 4: Text on screen')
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
        await _wait_title(scr, pilot, 'Design decisions — 1 of 4: Text on screen')
        for legacy in ('text_animation', 'chapters', 'skills'):
            assert legacy not in scr._answers, legacy
        assert scr._answers.get('style') == 'bold-shapes'


@pytest.mark.asyncio
async def test_long_option_labels_fully_visible_at_80x24(tmp_path):
    """User report (0.10.1 dogfood): page 1 (text_mode) answers are longer than one row and
    clipped mid-sentence. Every option row must grow to its wrapped line count, no wrapped
    line may exceed the drawn width, and the action rows must stay on-screen at 80x24."""
    from motion_pipeline import decisions
    app, d = _app_with_project(tmp_path)
    async with app.run_test(size=(80, 24)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await pilot.pause()
        q = decisions.questions()[0]          # text_mode (0.13: short labels; wrap only when longer)
        await _wait_page(scr, pilot, 'text_mode')
        rs = scr.query_one('#options', RadioSet)
        for preset, label in q.options:
            rb = rs.query_one(f'#opt-{preset}', RadioButton)
            lines = rb.label.plain.splitlines()
            if len(label) > rb.region.width:
                assert len(lines) >= 2, f'{preset}: label not wrapped: {label!r}'
            assert rb.region.height == len(lines), (preset, rb.region, len(lines))
            longest = max(len(l) for l in lines)
            assert rb.region.width >= longest, (preset, rb.region.width, longest)
        assert on_screen(app, scr.query_one('#actions')), 'actions pushed off-screen at 80x24'
        assert on_screen(app, list(rs.query(RadioButton))[-1]), 'last choice off-screen at 80x24'
