#!/usr/bin/env python3
"""check_ffmpeg_latest.py — release gate: the pinned static ffmpeg fallback must be the newest
release AND downloadable.

Resolves render_cli.FFMPEG_LATEST_URL (a redirect to .../arm64/<build>/ffmpeg.zip) and compares
<build> with render_cli.FFMPEG_BUILD; GET-checks (1 byte) both pinned downloads (ffmpeg, ffprobe).
Exit 0 when the pin is the latest build and both pinned downloads answer 200/206.
Exit 1 when the pin is behind (naming both), a pinned download is dead, the source is
unreachable (cannot verify is NOT a pass), or MP_FFMPEG_PIN_HOLD is set but does not equal the
latest version exactly. Exit 0 with a loud line when MP_FFMPEG_PIN_HOLD equals the latest version:
the hold names the one version being skipped and expires when a newer one is published.

usage: check_ffmpeg_latest.py [--help]
env:  MP_FFMPEG_PIN_HOLD   held-back latest version, e.g. 9.2 (see above)
exit: 0 ok · 1 behind / dead / unverifiable / stale hold · 2 bad arguments
"""
import os
import re
import subprocess
import sys

DOC = (__doc__ or '').strip()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _curl(*args):
    """-> stdout of a 1-byte ranged GET (curl -s -r 0-0 ... -w '%{http_code} %{redirect_url}'),
    or None when curl fails. Measured 2026-12-02: the server's HEAD answers flip 307/404 while GET
    stays steady — a gate must not fail a ship on a HEAD hiccup, so GET, and one retry."""
    out = None
    for _attempt in range(2):
        try:
            r = subprocess.run(['curl', '-s', '-r', '0-0', '-o', '/dev/null', '-w',
                                '%{http_code} %{redirect_url}', *args],
                               capture_output=True, text=True, timeout=30, check=False)
        except (OSError, subprocess.TimeoutExpired):
            continue
        out = r.stdout if r.returncode == 0 else None
        if out and out.split(' ')[0] in ('200', '206', '301', '302', '307', '308'):
            return out
    return out


def main(argv):
    if '--help' in argv or '-h' in argv:
        print(DOC)
        return 0
    if argv:
        print(f'unknown argument: {argv[0]}\n{DOC}', file=sys.stderr)
        return 2
    from motion_pipeline import render_cli as rc
    out = _curl(rc.FFMPEG_LATEST_URL)
    m = re.search(r'/arm64/(\d+_([\d.]+))/', out or '')
    if not m:
        print(f'check_ffmpeg_latest: cannot resolve {rc.FFMPEG_LATEST_URL} ({out!r}) — cannot verify '
              f'pin {rc.FFMPEG_PIN} (exit 1)', file=sys.stderr)
        return 1
    build, latest = m.group(1), m.group(2)
    for tool in rc.FFMPEG_SHA256:
        url = rc.FFMPEG_STATIC_URL.format(build=rc.FFMPEG_BUILD, tool=tool)
        got = (_curl('-L', url) or '').split(' ')[0]
        if got not in ('200', '206'):
            print(f'check_ffmpeg_latest: pinned {tool} download is dead ({got or "unreachable"}): {url} '
                  f'— the fallback for Macs without Homebrew ffmpeg would fail (exit 1)', file=sys.stderr)
            return 1
    hold = os.environ.get('MP_FFMPEG_PIN_HOLD')
    if build != rc.FFMPEG_BUILD:
        if hold == latest:
            print(f'check_ffmpeg_latest: MP_FFMPEG_PIN_HOLD={hold} == latest — hold honored (pin stays '
                  f'{rc.FFMPEG_PIN}); expires when a newer version is published')
            return 0
        why = f'MP_FFMPEG_PIN_HOLD={hold} does not name it' if hold else 'bump it'
        print(f'check_ffmpeg_latest: pin {rc.FFMPEG_PIN} ({rc.FFMPEG_BUILD}) is behind latest {latest} '
              f'({build}) — {why}: FFMPEG_PIN/FFMPEG_BUILD/FFMPEG_SHA256 in render_cli.py (exit 1)',
              file=sys.stderr)
        return 1
    print(f'check_ffmpeg_latest: pin {rc.FFMPEG_PIN} ({build}) == latest, both downloads answer 200')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
