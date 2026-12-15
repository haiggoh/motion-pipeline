#!/usr/bin/env python3
"""check_hf_latest.py — release gate: the pinned hyperframes must track npm's latest.

SOFTENED 0.11.6 (user 2026-12-15): the 0.11.5 ship failed TWICE because npm published a patch
version while the ~13-minute gate ran (pin 0.10.45, npm latest 0.10.46), and one earlier ship
died on a single `npm unreachable` under load average ~12. So the gate now tolerates a pin
1-2 patch versions behind inside the SAME major.minor (loud line, exit 0), and treats npm
being unreachable as a loud NOT VERIFIED pass rather than a killed release.

Exit 0 when the lock's 'hyperframes' == `npm view hyperframes version`.
Exit 0 with a loud line when the pin is 1-2 patch versions behind within the same major.minor
(the line names both versions and says to bump, so the "bump the pin per release" habit is
still nudged), and when npm is unreachable (NOT VERIFIED, naming the pin).
Exit 1 when the pin is 3+ patches behind, when there is any minor or major gap, when the pin
is AHEAD of npm latest (a typo or a local build), when either version is not three dotted
numbers (a prerelease tag cannot be compared — fail closed), or when MP_HF_PIN_HOLD is set
but does not equal npm's latest exactly.
Exit 0 with a loud line when MP_HF_PIN_HOLD equals npm's latest exactly: the hold names the
one version being skipped and expires by itself when a newer one is published.

usage: check_hf_latest.py [--lock PATH] [--help]
  --lock PATH   lock file to read (default: versions.lock.json next to this script)
env:  MP_HF_PIN_HOLD   held-back npm version (see above)
exit: 0 ok · 1 too far behind / minor gap / pin ahead / unparseable / stale hold · 2 bad args
"""
import json
import os
import subprocess
import sys

DOC = (__doc__ or '').strip()

# 0.11.6 (user): how far behind npm latest a pin may sit and still pass. A NUMBER, not a
# release count — npm's `latest` gives no release list, and 0.10.44 -> 0.10.46 is two
# numbers whether or not a version was skipped between them. Three or more still fails.
MAX_PATCH_BEHIND = 2


def parse_version(text):
    """'0.10.46' -> (0, 10, 46). None when not exactly three dotted decimal numbers, so a
    prerelease tag ('0.10.46-beta.1') or a malformed value can never compare as equal."""
    parts = (text or '').strip().split('.')
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    return tuple(int(p) for p in parts)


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
        # 0.11.6 (user): a third-party network hiccup must not cost a 13-minute release. It is
        # NEVER silent — the ship log carries this line, naming the pin that went unverified.
        print(f'check_hf_latest: npm unreachable — pin {pin} NOT VERIFIED against npm latest; '
              f'passing (a network hiccup must not fail the release)')
        return 0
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
    pv, lv = parse_version(pin), parse_version(latest)
    if pv is None or lv is None:
        print(f'check_hf_latest: cannot compare pin {pin!r} with npm latest {latest!r} — '
              f'expected three dotted numbers; a prerelease tag is uncomparable (exit 1)',
              file=sys.stderr)
        return 1
    if pv > lv:
        print(f'check_hf_latest: pin {pin} is AHEAD of npm latest {latest} — not a released '
              f'version; fix tools/versions.lock.json + package.json (exit 1)', file=sys.stderr)
        return 1
    if pv == lv:
        print(f'check_hf_latest: pin {pin} == npm latest')
        return 0
    if pv[:2] != lv[:2]:
        print(f'check_hf_latest: pin {pin} is behind npm latest {latest} by a minor or major '
              f'gap — bump tools/versions.lock.json + package.json + package-lock.json '
              f'(exit 1)', file=sys.stderr)
        return 1
    gap = lv[2] - pv[2]
    if gap > MAX_PATCH_BEHIND:
        print(f'check_hf_latest: pin {pin} is {gap} patch versions behind npm latest {latest} '
              f'(tolerance {MAX_PATCH_BEHIND}) — bump tools/versions.lock.json + package.json '
              f'+ package-lock.json (exit 1)', file=sys.stderr)
        return 1
    print(f'check_hf_latest: pin {pin} is {gap} patch version(s) behind npm latest {latest} — '
          f'within the {MAX_PATCH_BEHIND}-patch tolerance, passing; bump the pin next release')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
