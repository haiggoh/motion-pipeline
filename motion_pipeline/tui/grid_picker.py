"""GridPointPicker — the off-centre gradient center picker (0.10.0 Task 5).

A 4x4 lattice INCLUDING the frame border (i, j in 0..3 -> 16 points at (i/3, j/3) of the
drawn frame). Arrow keys move the highlight, Enter or a click posts Picked(i, j).
Drawn only while the gradient shape is 'radial-offset' (the colours screen shows/hides it).
"""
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

    def action_move(self, di: int, dj: int):
        self.i = min(3, max(0, self.i + di))
        self.j = min(3, max(0, self.j + dj))
        self.refresh()

    def action_pick(self):
        self.post_message(self.Picked(self.i, self.j))

    def _frame(self):
        w = max(10, self.size.width)
        h = max(4, self.size.height)
        fh = min(h - 1, max(2, int((w - 2) * 9 / 16)))   # frame fits the widget, 16:9
        fw = min(w - 1, max(4, int(fh * 16 / 9)))
        return (w - fw) // 2, (h - fh) // 2, fw, fh

    def render(self):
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

    def on_click(self, event):
        x0, y0, fw, fh = self._frame()
        ox, oy = event.offset
        self.i = min(3, max(0, round((ox - x0) / max(1, fw) * 3)))
        self.j = min(3, max(0, round((oy - y0) / max(1, fh) * 3)))
        self.post_message(self.Picked(self.i, self.j))
        self.refresh()
