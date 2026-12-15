"""2026-12-14: the wizard's nav row lives ABOVE the questions, on one line, with a blank
line under it; the other action rows keep a buffer below the questions and a blank line
after them. Nav must not travel with the answer block as options come and go."""
import pytest

from motion_pipeline import project
from motion_pipeline.tui.app import MenuApp
from motion_pipeline.tui.design_screen import DesignScreen


def mk(d):
    d = str(d)
    p = project.default_project('demo')
    project.save(d, p)
    return d


@pytest.mark.asyncio
async def test_nav_row_above_questions_on_one_line(tmp_path):
    app = MenuApp()
    mk(tmp_path / 'proj')
    async with app.run_test(size=(80, 30)) as pilot:
        app.push_screen(DesignScreen())
        await pilot.pause()
        screen = app.screen
        nav = screen.query_one('#actions-above')
        prev = screen.query_one('#actions-above Button#prev')
        nxt = screen.query_one('#actions-above Button#next')
        body = screen.query_one('#page-title')          # the question title inside the body
        gap = screen.query('.action-gap').first()
        # nav above the questions, and one shared line (same y, side by side in x)
        assert nav.region.y + nav.region.height <= body.region.y, 'the nav row must sit above the questions'
        assert prev.region.y == nxt.region.y, 'Previous/Next must share one line'
        assert prev.region.x < nxt.region.x and prev.region.x + prev.region.width <= nxt.region.x
        # the blank line between the nav row and the questions
        assert gap.region.y >= nav.region.y + nav.region.height
        assert gap.region.y + gap.region.height <= body.region.y
        # the other action rows stay below, with the buffer and the trailing blank line
        actions = screen.query_one('#actions')
        assert actions.region.y >= screen.query_one('#page').region.y + screen.query_one('#page').region.height


@pytest.mark.asyncio
async def test_nav_stays_put_while_answers_grow(tmp_path):
    """A Something-else answer grows the body by up to six lines; the nav row's y must not
    move (it is above the body), while the save rows stay below everything."""
    app = MenuApp()
    mk(tmp_path / 'proj')
    async with app.run_test(size=(80, 30)) as pilot:
        app.push_screen(DesignScreen())
        await pilot.pause()
        scr = app.screen
        nav_y = scr.query_one('#actions-above').region.y
        await pilot.click('#opt-other')
        await pilot.pause()
        other = scr.query_one('#other')
        other.text = '\n'.join(f'line {i}' for i in range(5))
        await pilot.pause()
        assert scr.query_one('#actions-above').region.y == nav_y, 'nav moved when the answers grew'
        assert scr.query_one('#actions').region.y >= scr.query_one('#page').region.bottom


@pytest.mark.asyncio
async def test_nav_buttons_drive_the_same_actions(tmp_path):
    """Clicking the nav buttons is the user path to the same prev/next actions the wizard
    always had (delivery, not just existence)."""
    app = MenuApp()
    mk(tmp_path / 'proj')
    async with app.run_test(size=(80, 30)) as pilot:
        app.push_screen(DesignScreen())
        await pilot.pause()
        scr = app.screen
        first = scr.query_one('#page-title').render()
        await pilot.click('#actions-above Button#next')
        await pilot.pause()
        assert str(scr.query_one('#page-title').render()) != str(first), 'Next did not advance'
        await pilot.click('#actions-above Button#prev')
        await pilot.pause()
        assert str(scr.query_one('#page-title').render()) == str(first), 'Previous did not go back'