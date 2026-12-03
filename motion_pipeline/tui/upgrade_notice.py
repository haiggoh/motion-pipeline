"""upgrade_notice.py — the one-button dialog after an older project was upgraded (part 2 Task 3).
It only informs: the backup already exists, so there is nothing to decide (spec: No gate)."""
from typing import ClassVar

from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Static

from .. import upgrades


class UpgradeNoticeScreen(ModalScreen):
    """Same overlay ids as ExportChoiceScreen (app-level CSS). merge 0.8.16: derive from its
    _ChoiceModal base (arrow keys + safe focus) — one button here, so AUTO_FOCUS is set directly."""
    AUTO_FOCUS = '#btn-ok'
    BINDINGS: ClassVar[list] = [Binding('escape', 'ok', 'OK', show=False)]

    def __init__(self, project_dir, result):
        super().__init__()
        self.project_dir, self.result = project_dir, result

    def compose(self):
        lines = upgrades.notice_lines(self.project_dir, self.result)
        with Vertical(id='overlay-box'):
            yield Static('Upgrade failed' if self.result.error else 'Project upgraded', id='overlay-title')
            yield Static('\n'.join(lines), id='overlay-text')
            with Horizontal(id='overlay-buttons'):
                yield Button('OK', id='btn-ok')

    def on_button_pressed(self, event):
        self.dismiss(None)

    def action_ok(self):
        self.dismiss(None)
