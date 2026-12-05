#!/usr/bin/env python3
"""bg_only_site.py — stage a scene's site WITHOUT its AI graphics, one frame long (0.8.19).

usage: bg_only_site.py --site DIR --out DIR --fps N

Copies the staged site DIR to OUT, then in OUT/index.html:
  - removes every <script ... data-ai-id="..."> (a .js graphic builds its own DOM — the user's
    bg-motion.js draws particles + rings — so hiding the tag is not enough, spike 2026-12-05),
  - hides the .ai-graphic layers (HTML fragments and shapes are drawn inside them),
  - sets the composition's data-duration to ONE frame (1/fps s; hyperframes honours it: 3.8 s).
render_scene.sh's chroma gate renders that page and measures the app's OWN background in scenes
whose AI graphics draw over the gate's strip.
exit: 0 staged, 2 bad arguments, 3 no index.html / no data-duration / no </head> to inject into.
"""
import argparse
import math
import os
import re
import shutil
import sys

AI_SCRIPT = re.compile(r'<script\b[^>]*\bdata-ai-id="[^"]*"[^>]*>.*?</script>\s*', re.DOTALL)
DURATION = re.compile(r'(data-duration=")[0-9.]+(")')
# the composition root generate.py emits (generate.py:588): <div id="root" data-composition-id=...>
ROOT_TAG = re.compile(r'<div\b(?=[^>]*\bid="root")(?=[^>]*\bdata-composition-id=")[^>]*>')
HIDE = '<style>.ai-graphic{display:none!important}</style>'


def stage(site, out, fps):
    html_path = os.path.join(site, 'index.html')
    if not os.path.isfile(html_path):
        return f'no index.html in {site}'
    with open(html_path, encoding='utf-8') as f:
        html = f.read()
    # rounded UP: 1/30 s at 3 decimals is 0.033 = 0.99 frames (QC 2026-12-05)
    one = math.ceil(1000 / fps) / 1000
    # 0.9.0 (deferred minor M-b): rewrite the ROOT's data-duration only — count=1 on the whole
    # file hit the first match anywhere (a comment, an AI fragment); those stay untouched
    m = ROOT_TAG.search(html)
    if not m:
        return 'no composition root (id="root" data-composition-id) in index.html — cannot render one frame'
    tag, n = DURATION.subn(lambda mm: f'{mm.group(1)}{one:.3f}{mm.group(2)}', m.group(0), count=1)
    if n != 1:
        return 'no data-duration on the composition root — cannot render one frame'
    html = html[:m.start()] + tag + html[m.end():]
    if '</head>' not in html:
        return 'no </head> to inject the layer-hiding style into'
    html = AI_SCRIPT.sub('', html).replace('</head>', HIDE + '</head>', 1)
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(site, out)
    with open(os.path.join(out, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(html)
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0],
                                 epilog=__doc__.split('\n', 2)[2],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--site', required=True, help='staged site dir (render_scene.sh work_<scene>/site)')
    ap.add_argument('--out', required=True, help='where to write the background-only copy')
    ap.add_argument('--fps', required=True, type=int, help="the project's fps (one frame = 1/fps s)")
    a = ap.parse_args(argv)
    if a.fps <= 0:
        ap.error('--fps must be positive')
    err = stage(a.site, a.out, a.fps)
    if err:
        print(f'bg_only_site: {err}', file=sys.stderr)
        return 3
    return 0


if __name__ == '__main__':
    sys.exit(main())
