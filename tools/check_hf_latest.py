#!/usr/bin/env python3
"""check_hf_latest.py — release gate: the pinned hyperframes must equal npm's latest.

Exit 0 when the lock's 'hyperframes' == `npm view hyperframes version`.
Exit 1 when the pin is behind (naming both versions), when npm is unreachable (cannot
verify is NOT a pass), or when MP_HF_PIN_HOLD is set but does not equal npm's latest exactly.
Exit 0 with a loud line when MP_HF_PIN_HOLD equals npm's latest exactly: the hold names the
one version being skipped and expires by itself when a newer one is published.

usage: check_hf_latest.py [--lock PATH] [--help]
  --lock PATH   lock file to read (default: versions.lock.json next to this script)
env:  MP_HF_PIN_HOLD   held-back npm version (see above)
exit: 0 ok · 1 behind / unverifiable / stale hold · 2 bad arguments
"""
import json
import os
import subprocess
import sys

DOC = (__doc__ or '').strip()


def main(argv):
    lock = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'versions.lock.json')
    args = list(argv)
    if '--help' in args or '-h' in args:
        print(DOC)
        return 0
    while args:
        a = args.pop(0)
        if a == '--lock' and args:
            lock = args.pop(0)
        else:
            print(f'unknown argument: {a}', file=sys.stderr)
            print(DOC, file=sys.stderr)
            return 2
    with open(lock) as f:
        pin = json.load(f)['hyperframes']
    r = None
    for _attempt in range(2):   # 0.8.15: one transient npm failure failed a ship — retry once
        try:
            r = subprocess.run(['npm', 'view', 'hyperframes', 'version'], capture_output=True,
                               text=True, timeout=30, check=False)
        except (OSError, subprocess.TimeoutExpired):
            r = None
        if r is not None and r.returncode == 0:
            break
    if r is None or r.returncode != 0:
        print(f'check_hf_latest: npm unreachable — cannot verify pin {pin} against npm '
              f'(exit 1)', file=sys.stderr)
        return 1
    latest = (r.stdout or '').strip().splitlines()[-1] if (r.stdout or '').strip() else ''
    hold = os.environ.get('MP_HF_PIN_HOLD')
    if hold:
        if hold == latest:
            print(f'check_hf_latest: MP_HF_PIN_HOLD={hold} == npm latest — hold honored '
                  f'(pin stays {pin}); expires when a newer version is published')
            return 0
        print(f'check_hf_latest: MP_HF_PIN_HOLD={hold} but npm latest is {latest} — '
              f'a hold must name the skipped version exactly (exit 1)', file=sys.stderr)
        return 1
    if pin != latest:
        print(f'check_hf_latest: pin {pin} is behind npm latest {latest} — bump '
              f'tools/versions.lock.json + package.json + package-lock.json (exit 1)',
              file=sys.stderr)
        return 1
    print(f'check_hf_latest: pin {pin} == npm latest')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
