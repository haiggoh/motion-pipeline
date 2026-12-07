"""Hover/highlight like csl (0.5.0 Task 1): soft-blue TEXT on the terminal's own background,
never a filled block. Asserts the COMPUTED style of the live rows — v0.4.x asserted CSS text
and shipped a selector (`.list-item:hover`) that matched nothing."""
import os

from textual.widgets import Label, ListView
from tui_probe import bg_is_default, fg_is_blue

from motion_pipeline import font_index
from motion_pipeline.font_index import BUNDLED_DIR
from motion_pipeline.tui.app import MenuApp

_MONT_BOLD = os.path.join(BUNDLED_DIR, 'Montserrat', 'Montserrat-Bold.ttf')


def _fast_scan(dirs=None, cache_path=None, progress=None, on_faces=None):
    # synthetic family list — enough rows for the hover assertions, no disk scan
    return [font_index.Face(family=('Inter' if i == 0 else 'Montserrat' if i == 1 else f'Fam{i}'),
                            style='Regular', weight=400, italic=False, path=_MONT_BOLD,
                            index=0, bundled=i < 2)
            for i in range(10)]


async def test_list_hover_and_highlight_recolour_text_only(tmp_path, monkeypatch):
    monkeypatch.setattr(font_index, 'scan', _fast_scan)  # Task 9: scan runs in a worker now
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        app.push_screen(app.SCREENS['fonts']())
        await pilot.pause()
        scr = app.screen
        for _ in range(200):  # wait for the background scan to fill the list
            await pilot.pause(0.05)
            if len(scr.query_one('#fonts', ListView).children) > 5:
                break
        lv = scr.query_one('#fonts', ListView)
        lv.focus(); lv.index = 0
        await pilot.pause()
        rows = list(lv.children)
        assert len(rows) > 5, 'font list did not fill from the scan'
        await pilot.hover(rows[2]); await pilot.pause()
        hi, hov, plain = rows[0], rows[2], rows[3]
        assert hov.has_class('-hovered') and hi.has_class('-highlight')  # the live classes exist
        for row, name in ((hi, 'highlight'), (hov, 'hover')):
            st = row.query_one(Label).rich_style
            assert bg_is_default(row.rich_style), f'{name} row paints a filled block: {row.rich_style}'
            assert fg_is_blue(st), f'{name} row text is not blue: {st}'
        assert hi.query_one(Label).rich_style.bold
        assert not fg_is_blue(plain.query_one(Label).rich_style)


async def test_clickables_request_finger_pointer_and_role_row_hovers(tmp_path, monkeypatch):
    """User 2026-11-30: every clickable spot asks the terminal for a pointing hand (OSC 22,
    Textual >= 7.4) — list rows, option menus and the fonts role rows; Buttons/Checkboxes ship
    their own. A role row also recolours its label on hover like every other clickable."""
    from textual.widgets import OptionList

    from motion_pipeline.tui.fonts_screen import RoleRow
    monkeypatch.setattr(font_index, 'scan', _fast_scan)
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        from motion_pipeline.tui.base import ActionMenu
        menu = app.screen.query(ActionMenu).first()
        seen = {True: 0, False: 0}
        for y in range(menu.size.height):  # every visible line: real action vs blank spacer
            await pilot.hover(menu, offset=(2, y)); await pilot.pause()
            idx = menu._mouse_hovering_over
            if idx is None:
                continue
            live = not menu.get_option_at_index(idx).disabled
            seen[live] += 1
            want = 'pointer' if live else 'default'
            assert app.screen._pointer_shape == want, f'line {y} (option {idx}, live={live})'
        assert seen[True] and seen[False], f'home menu lacks live rows or spacers: {seen}'
        app.push_screen(app.SCREENS['fonts']())
        await pilot.pause()
        scr = app.screen
        row = scr.query(RoleRow).first()
        label = row.query_one('.role-label')
        assert not fg_is_blue(label.rich_style), 'role label blue before hover (test is blind)'
        await pilot.hover(row); await pilot.pause()
        assert scr._pointer_shape == 'pointer', 'role row does not ask for the finger'
        assert fg_is_blue(label.rich_style), f'role row label not blue on hover: {label.rich_style}'
        await pilot.hover(scr.query_one('#font-search')); await pilot.pause()
        assert scr._pointer_shape != 'pointer', 'finger sticks after leaving the clickables'
        assert not fg_is_blue(label.rich_style), 'role row stays blue after the mouse left'
        lv = scr.query_one('#fonts', ListView)
        for _ in range(200):  # the font list fills from a background scan
            await pilot.pause(0.05)
            if len(lv.children) > 5:
                break
        await pilot.hover(list(lv.children)[1]); await pilot.pause()
        assert scr._pointer_shape == 'pointer', 'font list row does not ask for the finger'
