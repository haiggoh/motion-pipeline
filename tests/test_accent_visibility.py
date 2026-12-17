"""0.13.0 Task 7b (D25): accent visibility — an accent can be readable yet invisible (it exists
to stand out). One warning per (accent | highlight_bar) × background under contrast 1.5,
worded for the colours screen; a warning, never a Save blocker."""
import os

import pytest
from textual.widgets import Input, Static

from motion_pipeline import scheme as scheme_mod


def _scheme(**kw):
    s = {'name': 't', 'background_dark': '#102030', 'background_light': '#204060',
         'accent': '#ffb400', 'text': '#f5f7ff'}
    s.update(kw)
    return s


def test_white_accent_on_solid_white_warns_once():
    s = _scheme(background_dark='#ffffff', background_light='#ffffff', accent='#ffffff',
                gradient={'shape': 'solid', 'background': 1})
    ws = scheme_mod.accent_visibility(s)
    assert ws == [('accent #ffffff is nearly invisible on background 1 (#ffffff) — '
                   'pick a colour that stands out')], ws


def test_cyan_accent_on_white_is_visible():
    s = _scheme(background_dark='#ffffff', background_light='#ffffff', accent='#00becc',
                gradient={'shape': 'solid', 'background': 2})
    assert scheme_mod.accent_visibility(s) == []


def test_gradient_checks_both_stops():
    # only bg 1 fails → one warning; only bg 2 fails → one warning for background 2
    one = _scheme(background_dark='#ffffff', background_light='#000000', accent='#ffffff')
    assert scheme_mod.accent_visibility(one) == [(
        'accent #ffffff is nearly invisible on background 1 (#ffffff) — '
        'pick a colour that stands out')]
    flipped = _scheme(background_dark='#000000', background_light='#ffffff', accent='#ffffff')
    assert scheme_mod.accent_visibility(flipped) == [(
        'accent #ffffff is nearly invisible on background 2 (#ffffff) — '
        'pick a colour that stands out')]
    both = _scheme(background_dark='#ffffff', background_light='#ffffff', accent='#ffffff')
    assert len(scheme_mod.accent_visibility(both)) == 2


def test_highlight_bar_is_checked_too():
    s = _scheme(background_dark='#ffffff', background_light='#ffffff', accent='#ffb400',
                gradient={'shape': 'solid', 'background': 1}, highlight_bar='#ffffff')
    ws = scheme_mod.accent_visibility(s)
    assert ws == [('highlight_bar #ffffff is nearly invisible on background 1 (#ffffff) — '
                   'pick a colour that stands out')], ws


def test_backgrounds_argument_overrides_the_default():
    s = _scheme(background_dark='#ffffff', background_light='#ffffff', accent='#ffffff')
    assert len(scheme_mod.accent_visibility(s, backgrounds=['background_light'])) == 1


@pytest.mark.asyncio
async def test_accent_warning_renders_on_the_colours_screen(tmp_path):
    from motion_pipeline.tui.app import MenuApp
    app = MenuApp()
    app.project_dir = str(tmp_path)
    async with app.run_test(size=(80, 40)) as pilot:   # the brief's acceptance size
        app.push_screen(app.SCREENS['colours']())
        await pilot.pause()
        scr = app.screen
        for k, v in (('background_dark', 'ffffff'), ('background_light', 'ffffff'),
                     ('accent', 'ffffff'), ('text', '102030')):
            scr.query_one(f'#{k}', Input).value = v   # the hex field is bare; the '#' lives in the label
        await pilot.pause()
        err = scr.query_one('#error', Static)
        body = str(err.render())
        assert 'accent #ffffff is nearly invisible on background 1' in body, body
        assert 'on background 2' in body, body                # the gradient checks both stops
        # the warning sits on screen inside the screen's geometry (the 0.4.0 lesson: a widget
        # that exists proves nothing about what the user sees)
        assert err.region.x + err.region.width <= scr.size.width
        assert err.region.y + err.region.height <= scr.size.height
        shots = os.path.join(os.environ.get('SDD_SHOTS', '/tmp'), 'shots-t7b')
        os.makedirs(shots, exist_ok=True)
        await pilot.pause()                                  # capture the painted frame, not the pre-paint one
        app.save_screenshot(os.path.join(shots, 'accent-warning-80x40.svg'))