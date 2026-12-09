"""0.10.0 Task 5: GridPointPicker (radial-offset center choice) — 4x4 lattice including
the frame border (16 points, i,j in 0..3), arrows move, Enter/click posts Picked(i, j)."""
import pytest
from textual.app import App, ComposeResult
from textual.widgets import Static

from motion_pipeline.tui.grid_picker import GridPointPicker


class _PickerApp(App):
    def __init__(self):
        super().__init__()
        self.picked = []

    def compose(self) -> ComposeResult:
        yield Static('pick')
        yield GridPointPicker(id='picker')

    def on_grid_point_picker_picked(self, event) -> None:
        self.picked.append((event.i, event.j))


@pytest.mark.asyncio
async def test_grid_picker_16_points_keys_and_pick():
    app = _PickerApp()
    async with app.run_test(size=(80, 24)) as pilot:
        pk = app.query_one('#picker', GridPointPicker)
        assert pk.point_count == 16, pk.point_count          # 4x4 incl. border
        assert (pk.i, pk.j) == (0, 0)
        await pilot.press('right', 'down')
        await pilot.pause()
        assert (pk.i, pk.j) == (1, 1), (pk.i, pk.j)
        await pilot.press('enter')
        await pilot.pause()
        assert app.picked == [(1, 1)], app.picked


@pytest.mark.asyncio
async def test_grid_picker_click_posts_point():
    app = _PickerApp()
    async with app.run_test(size=(80, 24)) as pilot:
        pk = app.query_one('#picker', GridPointPicker)
        pk.focus()
        await pilot.pause()
        await pilot.click('#picker', offset=(77, 22))       # bottom-right inside the widget (78 wide: scrollbar)
        await pilot.pause()
        assert app.picked and app.picked[-1] == (3, 3), app.picked
