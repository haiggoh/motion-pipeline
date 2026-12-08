"""0.8.16 (user 2026-12-02): text must stay inside the frame with a 5% safety margin on every
edge. Root cause of the overflowing renders: _avoids_zones/text_block's placement only checked
`block height <= 0.9*H` and then placed the block at y=0.55*H — its bottom was never compared
with the frame (nor its right edge), so a tall one-word-per-line column ran off the bottom."""
import pytest

from motion_pipeline import generate, paginate, text_styles

W, H = 1920, 1080
SX, SY, SW, SH = 96, 54, 1728, 972          # 5% of W / of H on each edge


def _word(i, text='word'):
    return {'id': f'w{i}', 'text': text, 'emphasized': False, 'section': 'default'}


def _lines(n, text='word'):
    return [[(_word(i, text), text, 0)] for i in range(n)]


def _inside(x, y, w, h):
    return x >= SX and y >= SY and x + w <= SX + SW and y + h <= SY + SH


def _block_w(lines, f_px):
    return int(max(len(''.join(p for _, p, _ in ln)) for ln in lines) * f_px * 0.52)


def test_safe_rect_is_five_percent_on_each_edge():
    assert generate.SAFE_MARGIN == 0.05
    assert generate.safe_rect(W, H) == (SX, SY, SW, SH)


def test_place_text_block_is_gone():
    """0.9.6 Task 5.1 pin: the dead legacy placer must stay deleted (re-adding it is green
    otherwise — nothing references the name)."""
    assert not hasattr(generate, 'place_text_block')


def test_tall_block_is_placed_inside_the_safe_area_not_at_mid_height():
    """11 lines x 75 px = 825 px: the old code accepted it (<= 0.9H) and put it at y=594,
    bottom 1419 px — far below the 1080 px frame."""
    f_px, lh = 60, 75
    lines = _lines(11)
    assert generate._avoids_zones(lines, W, H, f_px, lh, [])
    x, y, _bw, _bh = generate.text_block(text_styles.STYLES['slide-up'], lines, W, H, f_px, lh, [])
    assert _inside(x, y, _block_w(lines, f_px), len(lines) * lh), (x, y)


def test_block_taller_than_the_safe_area_does_not_fit():
    f_px, lh = 60, 75
    assert not generate._avoids_zones(_lines(13), W, H, f_px, lh, [])   # 975 px > 972


def test_line_wider_than_the_safe_area_does_not_fit():
    f_px, lh = 60, 75
    lines = [[(_word(0, 'x' * 60), 'x' * 60, 0)]]                         # 1872 px wide
    assert not generate._avoids_zones(lines, W, H, f_px, lh, [])


def test_zone_fallback_never_places_text_above_the_safe_top():
    """Review focus 3: the old 'above the first zone' fallback returned max(0, z_y - h - 10)."""
    f_px, lh = 60, 75
    lines = _lines(4)
    zones = [{'rect': [0, 120, W, H - 120], 'section': 'default'}]
    res = generate.text_block(text_styles.STYLES['slide-up'], lines, W, H, f_px, lh, zones)
    assert res is None or res[1] >= SY, res   # never above the safe top (None = refuse)


def test_bleed_style_may_leave_the_safe_area():
    f_px, lh = 60, 75
    lines = [[(_word(0, 'x' * 60), 'x' * 60, 0)]]
    assert generate._avoids_zones(lines, W, H, f_px, lh, [], bleed=True)
    assert text_styles.TextStyle.__dataclass_fields__['bleed'].default is False
    assert not any(s.bleed for s in text_styles.STYLES.values())   # no shipped style bleeds


@pytest.mark.parametrize('style_name', sorted(text_styles.STYLES))
def test_planned_pages_stay_inside_the_safe_area(style_name):
    """Every style: a 40-word chapter is planned (shrunk or paginated) so that each page's
    block — as generate will place it — lies inside the safe rect."""
    style = text_styles.STYLES[style_name]
    words = [_word(i, f'word{i}') for i in range(40)]
    pages = paginate.plan_pages('default', words, style, W, H, 72, [], '16:9', set())
    for pg in pages:
        f_px = pg['font_px']
        lines = style.layout(pg['words'], max(8, int(W * 0.84 / (f_px * 0.52))), f_px)
        lh = int(f_px * 1.25)
        tb = generate.text_block(style, lines, W, H, f_px, lh, [])   # the placement generate emits
        assert tb is not None and _inside(*tb), (style_name, pg['name'], tb)


def test_one_long_word_at_4_5_shrinks_instead_of_overflowing():
    """Review focus 1: a 40-char compound at 1080x1350 (4:5)."""
    w, h = 1080, 1350
    style = text_styles.STYLES['slide-up']
    word = 'Donaudampfschifffahrtsgesellschaftskapitän'
    pages = paginate.plan_pages('default', [_word(0, word)], style, w, h, 72, [], '4:5', set())
    f_px = pages[0]['font_px']
    lines = style.layout(pages[0]['words'], max(8, int(w * 0.84 / (f_px * 0.52))), f_px)
    x, y, _bw, _bh = generate.text_block(style, lines, w, h, f_px, int(f_px * 1.25), [])
    sx, sy, sw, sh = generate.safe_rect(w, h)
    assert x + _block_w(lines, f_px) <= sx + sw, (f_px, x)


@pytest.mark.parametrize('n', [35, 70, 144])
def test_hyphenation_splits_until_every_piece_fits_the_line(n):
    """hyphenate() split a long word ONCE, so a 144-char word left a 113-char piece on a
    34-char line (right edge at x=5441 px in a 1920 px frame)."""
    word = ('Donaudampfschifffahrtsgesellschaftskapitänsmütze' * 3)[:n]
    pieces = generate.hyphenate(word, 34)
    assert all(len(p) <= 34 for p in pieces), [len(p) for p in pieces]
    assert ''.join(p.rstrip('-') for p in pieces) == word          # nothing lost or duplicated
    assert all(p.endswith('-') for p in pieces[:-1]) and not pieces[-1].endswith('-')


def test_measured_layout_hyphenates_wide_words_to_fit_the_line():
    """With real font widths a 34-char piece of wide letters is wider than a 34-char budget
    costed at 0.52 em; shrinking the font only RAISED the char budget, so the word never fit
    (test_scenes long-word case). Pieces must fit the line by their measured width."""
    measure = lambda t: 0.62 * len(t)                          # a font 19% wider than 0.52
    word = {'id': 'w0', 'text': 'Donaudampfschifffahrtsgesellschaftskapitänsmütze' * 3, 'emphasized': False}
    f_px, max_chars = 90, 34
    lines = generate.layout_lines([word], max_chars, f_px, measure=measure)
    budget = max_chars * f_px * 0.52
    assert all(generate._line_w(ln, f_px, measure) <= budget + 0.5 for ln in lines), \
        [round(generate._line_w(ln, f_px, measure)) for ln in lines]


def test_hyphenate_terminates_for_tiny_budgets():
    """Review (Nemotron, 2026-12-03): max_chars <= 1 cut at p=0 and recursed forever."""
    assert generate.hyphenate('ab', 1) == ['ab']
    assert generate.hyphenate('abc', 0) == ['abc']


def test_estimated_line_width_counts_the_joining_spaces():
    """Review: without real font metrics the box ignored the spaces the page renders between
    spans, while layout_lines costs each at 0.3 char — the two must agree."""
    ln = [({'id': f'w{i}'}, 'aa', 0) for i in range(20)]
    assert generate._line_w(ln, 60) == pytest.approx((40 + 0.3 * 19) * 60 * 0.52)
