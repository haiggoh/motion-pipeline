"""GridPointPicker — the off-centre gradient center picker (0.10.0 Task 5), and since 0.12 (D7)
the colours screen's always-visible rough PREVIEW.

A 4x4 lattice INCLUDING the frame border (i, j in 0..3 -> 16 points at (i/3, j/3) of the
drawn frame). Arrow keys move the highlight, Enter or a click posts Picked(i, j). With a scheme
set (set_scheme), the frame's cells are painted with the composed background, a "VO text"
sample in the text colour and a ◆ in the accent; the grid points show only for radial-offset.
"""
from rich.text import Text
from textual.binding import Binding
from textual.message import Message
from textual.widget import Widget


class GridPointPicker(Widget):
    can_focus = True

    class Picked(Message):
        def __init__(self, i: int, j: int):
            super().__init__()
            self.i = i
            self.j = j

    BINDINGS = [
        Binding('up', 'move(0,-1)', show=False),
        Binding('down', 'move(0,1)', show=False),
        Binding('left', 'move(-1,0)', show=False),
        Binding('right', 'move(1,0)', show=False),
        Binding('enter', 'pick', show=False),
    ]

    def __init__(self, id=None):
        super().__init__(id=id)
        self.i = 0
        self.j = 0
        self.point_count = 16   # 4x4 incl. the border
        self._scheme = None

    def set_scheme(self, scheme):
        """Paint the preview from this scheme (colours + optional 'gradient')."""
        self._scheme = scheme
        self.refresh()

    def point_cell(self, i, j):
        """The widget cell (x, y) of lattice point (i, j) — shared by drawing and hit tests."""
        x0, y0, fw, fh = self._frame()
        return x0 + round(i / 3 * fw), y0 + round(j / 3 * fh)

    def action_move(self, di: int, dj: int):
        self.i = min(3, max(0, self.i + di))
        self.j = min(3, max(0, self.j + dj))
        self.refresh()

    def action_pick(self):
        self.post_message(self.Picked(self.i, self.j))

    def _frame(self):
        w = max(10, self.size.width)
        h = max(4, self.size.height)
        # 16:9 on screen: a terminal cell is about twice as tall as wide, hence 32/9 cells
        fh = min(h - 1, max(2, int((w - 2) * 9 / 32)))
        fw = min(w - 1, max(4, int(fh * 32 / 9)))
        return (w - fw) // 2, (h - fh) // 2, fw, fh

    def render(self):
        if self._scheme is not None:
            return self._render_preview()
        w = max(10, self.size.width)
        h = max(4, self.size.height)
        x0, y0, fw, fh = self._frame()
        grid = [[' '] * w for _ in range(h)]
        for x in range(x0, x0 + fw + 1):
            if 0 <= x < w:
                grid[y0][x] = '-'
                grid[y0 + fh][x] = '-'
        for y in range(y0, y0 + fh + 1):
            if 0 <= y < h:
                grid[y][x0] = '|'
                grid[y][x0 + fw] = '|'
        for j in range(4):
            for i in range(4):
                px = x0 + round(i / 3 * fw)
                py = y0 + round(j / 3 * fh)
                if 0 <= px < w and 0 <= py < h:
                    grid[py][px] = '●' if (i, j) == (self.i, self.j) else '○'
        return '\n'.join(''.join(row) for row in grid)

    def _render_preview(self):
        from .. import gradient_preview
        s = self._scheme
        g = dict(s.get('gradient') or {})
        offset = g.get('shape') == 'radial-offset'
        if offset:
            g['center'] = [self.i, self.j]   # the preview follows the highlight, not only the pick
        w, h = max(10, self.size.width), max(4, self.size.height)
        x0, y0, fw, fh = self._frame()
        bg = gradient_preview.cell_colours(dict(s, gradient=g) if g else s, fw + 1, fh + 1)
        fg = {}   # (x, y) -> (char, colour) drawn over the background
        sample = [(ch, s['text']) for ch in 'VO text'] + [(' ', s['text']), ('◆', s['accent'])]
        sx, sy = x0 + (fw + 1 - len(sample)) // 2, y0 + fh // 2
        for k, cell in enumerate(sample):
            fg[(sx + k, sy)] = cell
        if offset:
            for j in range(4):
                for i in range(4):
                    fg[self.point_cell(i, j)] = ('●' if (i, j) == (self.i, self.j) else '○', s['text'])
        out = Text()
        for y in range(h):
            for x in range(w):
                inside = x0 <= x <= x0 + fw and y0 <= y <= y0 + fh
                ch, col = fg.get((x, y), (' ', None))
                style = (f'{col} ' if col else '') + (f'on {bg[y - y0][x - x0]}' if inside else '')
                out.append(ch if inside else ' ', style=style or None)
            if y < h - 1:
                out.append('\n')
        return out

    def on_click(self, event):
        x0, y0, fw, fh = self._frame()
        ox, oy = event.offset
        self.i = min(3, max(0, round((ox - x0) / max(1, fw) * 3)))
        self.j = min(3, max(0, round((oy - y0) / max(1, fh) * 3)))
        self.post_message(self.Picked(self.i, self.j))
        self.refresh()
