"""The real render toolchain, found the way the APP finds it — for the slow real-render tests.

These tests used to check `shutil.which('hyperframes')`, but the app never puts hyperframes on
PATH (it lives in ~/.cache/motion-pipeline/toolchain): the tests skipped on every gate since
<= 0.8.6 while a real render of one style was broken (0.8.18 review, 2026-12-04).

`render_env_or_skip()` returns EXACTLY the environment a real render gets — render_cli.preflight()
(pinned hyperframes, node, ffmpeg, chrome) plus MP_PYTHON = this interpreter, as render_cli.render
sets it. It skips ONLY on render_cli.Missing (the toolchain is absent); anything else — a bad
MP_HYPERFRAMES, a resolver bug — fails loudly instead of skipping. preflight(), never
preflight_or_setup(): a test must not install anything.

Tests that call it carry @pytest.mark.real_render; conftest fails the session when such a test
skipped although the toolchain is present (a skip must never hide them again)."""
import sys

import pytest


def render_env_or_skip():
    from motion_pipeline import render_cli
    try:
        env, _lines = render_cli.preflight()
    except render_cli.Missing as e:
        pytest.skip(f'render toolchain missing (render_cli.preflight): {e}')
    env['MP_PYTHON'] = sys.executable
    return env


def toolchain_present():
    from motion_pipeline import render_cli
    try:
        render_cli.preflight()
        return True
    except render_cli.Missing:
        return False


def require_disk_or_skip(gb: float = 15.0):
    """0.9.6 Task 8: real renders need ~15 GB of intermediates (render_scene.sh's disk guard);
    below that, skip with the printed reason — the same contract as a missing toolchain, never
    a hard disk-guard failure (2026-12-04 gate flake)."""
    import shutil
    have = shutil.disk_usage('/').free / 1e9
    if have < gb:
        pytest.skip(f'needs {gb:.0f} GB free, have {have:.1f}')
