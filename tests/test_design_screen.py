"""part 2 Part B Task 5: DesignScreen — the 'Design decisions' wizard replaces 'Text animation'."""
import json
import os

import pytest
from projfix import make_project
from tui_probe import choose, on_screen

from motion_pipeline.tui.app import STEPS, MenuApp
from motion_pipeline.tui.design_screen import DesignScreen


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
        scr.goto_page('chapters')
        await pilot.pause()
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
        await pilot.pause()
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
        await pilot.pause()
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
        await pilot.pause()
        assert scr.chapters_disabled(), 'chapters page must be disabled without fresh timings'
        scr.answer_current('key-moments')          # another page saves fine
        scr.goto_page('density')
        await pilot.pause()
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
