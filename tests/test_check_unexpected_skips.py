"""Gate helper tools/check_unexpected_skips.py (portability check (q)).

The gate must fail on any SKIPPED/XFAIL line except the two per-machine probes (paths supplied
per machine via MP_TAP_FORMULA / MP_PG_DRAWSVG, never hardcoded). test_unexpected_skip_fails
is the planted positive: a skip for a NEW reason must exit 1 — a green run that never saw a
red one proves nothing.
"""
import os
import subprocess
import sys

from projfix import ROOT

TOOL = os.path.join(ROOT, 'tools', 'check_unexpected_skips.py')

EXPECTED_LINES = [
    'SKIPPED [1] tests/test_brew_launcher.py:40: MP_TAP_FORMULA not set — formula-launcher test skipped (printed)',
    'SKIPPED [1] tests/test_page_api.py:188: reference DrawSVG copy not configured (set MP_PG_DRAWSVG=<path>)',
]


def _run(lines):
    return subprocess.run([sys.executable, TOOL], input='\n'.join(lines) + '\n',
                          capture_output=True, text=True)


def test_expected_per_machine_skips_pass_clean():
    r = _run(EXPECTED_LINES + ['552 passed, 2 skipped in 90.00s'])
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout == '', r.stdout


def test_unexpected_skip_fails_and_is_printed():
    r = _run(EXPECTED_LINES + ['SKIPPED [1] tests/test_render_cli.py:108: hyperframes render toolchain not installed'])
    assert r.returncode == 1, r.stdout + r.stderr
    assert 'hyperframes render toolchain not installed' in r.stdout


def test_xfail_line_fails():
    r = _run(['XFAIL tests/test_y.py:2: known broken on this machine'])
    assert r.returncode == 1 and 'XFAIL' in r.stdout


def test_help_and_unknown_flag_contract():
    assert subprocess.run([sys.executable, TOOL, '--help'], capture_output=True).returncode == 0
    r = subprocess.run([sys.executable, TOOL, '--bogus'], capture_output=True, text=True)
    assert r.returncode == 2 and 'Usage:' in r.stderr
