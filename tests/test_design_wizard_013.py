"""0.13.0 Task 3 (D8/D9/D19): the wizard follows the new table; the summary shows the
takeover inference from decisions.effective_text_mode."""
import json
import os
import time

import pytest
from projfix import make_project
from textual.widgets import RadioButton
from tui_probe import choose, on_screen

from motion_pipeline import decisions
from motion_pipeline.tui.app import MenuApp
from motion_pipeline.tui.design_screen import TAKEOVER_LINES, DesignScreen


def _app(tmp_path, dec=None):
    d = make_project(str(tmp_path / 'p'))
    if dec is not None:
        p = json.load(open(os.path.join(d, 'project.json')))
        p['decisions'] = dec
        json.dump(p, open(os.path.join(d, 'project.json'), 'w'))
    app = MenuApp()
    app.project_dir = d
    return app, d


async def _wait_title(scr, pilot, want):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        await pilot.pause(0.05)
        if str(scr.query_one('#page-title').render()) == want and (
                want.endswith('summary') or scr.query('#options RadioButton')):
            return
    raise AssertionError(f'title never became {want!r} (got {scr.query_one("#page-title").render()!s})')


def _summary(answers):
    scr = DesignScreen()
    scr._answers = dict(answers)
    return scr._summary_text()


@pytest.mark.parametrize(('answers', 'mode'), [
    ({'text_mode': 'full', 'density': 'key-moments'}, 'takeover'),
    ({'text_mode': 'keywords', 'density': 'every-chapter'}, 'keywords-takeover'),
    ({'text_mode': 'full', 'density': 'continuous'}, 'full'),
    ({'text_mode': 'none', 'density': 'continuous'}, 'none'),
    ({'text_mode': 'takeover'}, 'takeover'),
])
def test_summary_takeover_line_follows_effective_mode(answers, mode):
    assert decisions.effective_text_mode({'decisions': answers}) == mode
    assert f'Takeovers — {TAKEOVER_LINES[mode]}' in _summary(answers).splitlines()


def test_summary_none_says_graphics_carry_everything():
    assert 'Takeovers — none needed: graphics carry every moment' in \
        _summary({'text_mode': 'none'}).splitlines()


def test_summary_density_skipped_points_at_density():
    s = _summary({'text_mode': 'full'})
    assert 'Takeovers — decided by "How many graphics" (skipped — the AI asks)' in s.splitlines(), s


def test_summary_other_text_mode_names_the_brief():
    s = _summary({'text_mode': {'other': 'full takeover no text'}, 'density': 'continuous'})
    assert 'Takeovers — from your own brief: the AI maps it onto key words and takeovers' in \
        s.splitlines(), s


def test_summary_shows_legacy_answer_not_blank():
    s = _summary({'text_mode': 'takeover', 'style': 'bold-shapes'}).splitlines()
    assert 'Text on screen — Full text with takeovers' in s, s
    assert any(ln.startswith('Graphics style — genre — Bold shapes') for ln in s), s


@pytest.mark.asyncio
async def test_page_one_is_text_on_screen_with_three_options(tmp_path):
    app, _d = _app(tmp_path)
    async with app.run_test(size=(80, 40)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await _wait_title(scr, pilot, 'Design decisions — 1 of 4: Text on screen')
        labels = [rb.label.plain.replace('\n', ' ') for rb in scr.query('#options RadioButton')]
        assert len(labels) == 5, labels
        assert labels[0] == decisions.SKIP_LABEL and labels[-1] == decisions.OTHER_LABEL
        assert [' '.join(lbl.split()) for lbl in labels[1:4]] == \
            [lbl for _p, lbl in decisions.questions()[0].options]
        app.save_screenshot(str(tmp_path / 'p1.svg'))


@pytest.mark.asyncio
async def test_none_leads_to_density_hint_and_summary(tmp_path):
    app, _d = _app(tmp_path)
    async with app.run_test(size=(80, 40)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await _wait_title(scr, pilot, 'Design decisions — 1 of 4: Text on screen')
        await pilot.click(scr.query_one('#opt-none', RadioButton))
        await _wait_title(scr, pilot, 'Design decisions — 2 of 4: How many graphics')
        hint = scr.query_one('#density-hint')
        assert 'how much moves at once' in str(hint.render())
        assert on_screen(app, hint), 'density hint off-screen at 80x40'
        app.save_screenshot(str(tmp_path / 'p2.svg'))
        await pilot.click(scr.query_one('#opt-continuous', RadioButton))
        await _wait_title(scr, pilot, 'Design decisions — 3 of 4: Graphics style — genre')
        await choose(pilot, scr, 'next')
        await _wait_title(scr, pilot, 'Design decisions — 4 of 4: Sound effects')
        await choose(pilot, scr, 'next')
        await _wait_title(scr, pilot, 'Design decisions — summary')
        summary = str(scr.query_one('#summary').render())
        assert 'Takeovers — none needed: graphics carry every moment' in summary, summary
        app.save_screenshot(str(tmp_path / 'summary.svg'))


@pytest.mark.asyncio
async def test_density_hint_absent_with_text(tmp_path):
    app, _d = _app(tmp_path, {'text_mode': 'full'})
    async with app.run_test(size=(80, 40)) as pilot:
        scr = DesignScreen()
        app.push_screen(scr)
        await _wait_title(scr, pilot, 'Design decisions — 1 of 4: Text on screen')   # mounted first
        scr.goto_page('density')
        await _wait_title(scr, pilot, 'Design decisions — 2 of 4: How many graphics')
        assert not scr.query('#density-hint')
