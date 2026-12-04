"""The real render toolchain, found the way the APP finds it — for the slow real-render tests.

These tests used to check `shutil.which('hyperframes')`, but the app never puts hyperframes on
PATH (it lives in ~/.cache/motion-pipeline/toolchain): the tests skipped on every gate since
<= 0.8.6 while a real render of one style was broken (0.8.18 review, 2026-12-04).
`render_env_or_skip()` skips ONLY when `render_cli.find_hyperframes()` itself finds nothing, and
otherwise returns the environment render_cli gives render_scene.sh (test_sample_e2e's pattern)."""
import os
import sys

import pytest
from projfix import ROOT


def render_env_or_skip():
    from motion_pipeline import render_cli
    try:
        hf = render_cli.find_hyperframes()
    except Exception as e:          # the resolver's own reason, never a silent PATH miss
        pytest.skip(f'render toolchain not found by render_cli.find_hyperframes(): {e}')
    env = dict(os.environ)
    env['PATH'] = f"{ROOT}/.venv/bin:{os.path.dirname(hf)}:{ROOT}/node_modules/.bin:{env['PATH']}"
    env['MP_PYTHON'] = sys.executable   # as render_cli does — never the PATH python3 (may lack PIL)
    return env
