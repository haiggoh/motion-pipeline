"""gradient_preview.py — a Python port of background.gradient_fn_js, for the colours screen's
rough preview (0.12 D7). Same formulas as the emitted JS (tests compare them through node), so
the preview cannot drift from the render; the render's glow is left out (a ROUGH preview)."""
import math

from . import scheme as scheme_mod


def gradient_t(shape, center, x, y, aspect):
    """Stop position t in [0, 1] (0 = background 1) at x, y in 0..1 — gradT(X, Y) in Python."""
    def clamp(v):
        return min(max(v, 0.0), 1.0)
    if shape == 'solid':
        return 0.0
    if shape == 'vertical':
        return clamp(1 - y)
    if shape == 'diagonal':
        return clamp((x + 1 - y) / 2)
    if shape in ('radial', 'radial-offset'):
        cx, cy = (0.5, 0.5) if shape == 'radial' else (center[0] / 3, center[1] / 3)
        md = math.hypot(max(cx, 1 - cx) * aspect, max(cy, 1 - cy))
        return clamp(1 - math.hypot((x - cx) * aspect, y - cy) / md)
    return clamp(x)   # horizontal, and the default (no gradient key)


def cell_colours(scheme, cols, rows, aspect=16 / 9):
    """Hex per cell [row][col] of the composed background: cell (c, r) samples the frame at
    (c / (cols-1), r / (rows-1)), so the border cells sit exactly on the 4x4 lattice."""
    g = scheme.get('gradient') or {}
    shape = g.get('shape', 'horizontal')
    if shape == 'solid':
        c = scheme['background_dark' if g.get('background') == 1 else 'background_light']
        stops = (c, c)
    else:
        stops = (scheme['background_dark'], scheme['background_light'])
    center = tuple(g['center']) if 'center' in g else None
    return [[scheme_mod.mix(stops[0], stops[1],
                            gradient_t(shape, center, c / max(1, cols - 1), r / max(1, rows - 1), aspect))
             for c in range(cols)] for r in range(rows)]
