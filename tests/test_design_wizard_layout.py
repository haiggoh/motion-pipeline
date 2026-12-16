"""0.12 D3: the design wizard shows exactly ONE empty line between its prev/next row and the
question title, at every height (measured 0.11.7 at 80x62: the nav row stretched to 35 rows)."""
import pytest

from motion_pipeline.tui.app import MenuApp


@pytest.mark.asyncio
@pytest.mark.parametrize('size', [(80, 24), (80, 40), (80, 62)])
async def test_one_blank_line_between_nav_and_question(tmp_path, size):
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=size) as pilot:
        app.push_screen(app.SCREENS['design']())
        await pilot.pause()
        scr = app.screen
        nav = scr.query_one('#actions-above').region
        title = scr.query_one('#page-title').region
        # measure from the DRAWN buttons: a stretched nav container swallows the gap and still
        # ends one row above the title (M1: the 0.11 stretch then read as a 1-row gap)
        buttons_bottom = max(b.region.bottom for b in scr.query('#actions-above Button'))
        assert nav.height == 1, f'{size}: nav row stretched to {nav.height} rows'
        assert title.height > 0 and title.y - buttons_bottom == 1, \
            f'{size}: buttons end at {buttons_bottom}, title at {title.y}'
