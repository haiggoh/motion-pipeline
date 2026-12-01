#!/usr/bin/env python3
"""check_unexpected_skips.py — classify `pytest -q -ra` output read from stdin.

Prints every SKIPPED/XFAIL summary line whose reason is NOT one of the EXPECTED per-machine
probes below, and exits 1 if any such line exists, 0 otherwise. tools/test_portability.sh
check (q) pipes the fast suite's output through this, so a test that stops running for a NEW
reason fails the gate, while the two optional per-machine probes may skip: their paths come
from MP_TAP_FORMULA / MP_PG_DRAWSVG, supplied per machine and never hardcoded.

Usage:
  pytest tests -q -ra ... | python3 tools/check_unexpected_skips.py   (exit 1 = unexpected skip)
  python3 tools/check_unexpected_skips.py --help                      this text, exit 0
  any other argument -> usage on stderr, exit 2
"""
import sys

DOC = (__doc__ or '').strip()

# A SKIPPED/XFAIL line is expected only if its reason contains one of these (per-machine probes).
EXPECTED_REASONS = (
    'MP_TAP_FORMULA not set',                 # tests/test_brew_launcher.py — local tap formula path
    'reference DrawSVG copy not configured',  # tests/test_page_api.py — MP_PG_DRAWSVG reference copy
)


def unexpected(lines):
    out = []
    for line in lines:
        if line.startswith(('SKIPPED', 'XFAIL')) and \
                not any(reason in line for reason in EXPECTED_REASONS):
            out.append(line.rstrip('\n'))
    return out


def main(argv):
    args = argv[1:]
    if '--help' in args or '-h' in args:
        print(DOC)
        return 0
    for a in args:
        print(f'unknown argument: {a}', file=sys.stderr)
        print(DOC, file=sys.stderr)
        return 2
    bad = unexpected(sys.stdin)
    for line in bad:
        print(line)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
