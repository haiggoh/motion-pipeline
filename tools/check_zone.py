#!/usr/bin/env python3
"""check_zone.py — generic keep-out-zone gate: no generated text block may intersect an
active zone rect (Task 9). Recomputes the layout from the project (same code path as the
generator) and checks every scene.

usage:
  check_zone.py --project DIR [--variant NAME]
exit 0 = all clear, 1 = offenders listed on stdout, 2 = bad args, 3 = project error.
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from motion_pipeline import generate, paginate, project, text_styles
from motion_pipeline.util import load_json


def main(argv=None):
    ap = argparse.ArgumentParser(add_help=True, description=__doc__.split('\n')[0],
                                 epilog=__doc__.split('\n', 2)[2],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--project', required=True)
    ap.add_argument('--variant', default='default')
    a = ap.parse_args(argv)

    p = project.load(a.project)
    _style_name = p.get('text_style', text_styles.DEFAULT)
    if _style_name not in text_styles.STYLES:
        raise ValueError(f"invalid text_style {_style_name!r} — want one of "
                         f"{sorted(text_styles.STYLES)} (key 'text_style')")
    style = text_styles.STYLES[_style_name]  # zone gate sees the style's real geometry
    import dataclasses
    style = dataclasses.replace(style, measure=generate.text_measurer(generate.project_roles(a.project, p)))
    tr = load_json(os.path.join(a.project, 'transcript_model.json'))
    W, H = p['resolution']
    from motion_pipeline.generate import ASPECT_FONT_SCALE
    font_px = int(H / 12 * ASPECT_FONT_SCALE.get(p['aspect'], 1.0))
    bad = 0
    taken = set()
    zones = project.active_zones(p)
    # part 2 Task 6: the gate checks the REDUCED layout a key-words page actually shows
    from motion_pipeline import ai_layer
    mode = generate.text_mode(p)
    picks = ai_layer.load_text_picks(a.project, tr['words'])
    for sec in tr['sections']:
        words = [w for w in tr['words'] if w['section'] == sec['name']]
        if not words:
            continue
        # 0.8.3 (D4): plan the SAME pages the generator plans (shared paginate.plan_pages)
        zs_c = [z for z in zones if z['section'] == sec['name']]
        try:
            pages = paginate.plan_pages(sec['name'], words, style, W, H, font_px, zs_c,
                                        p['aspect'], taken)
        except ValueError as e:
            print(f'OFFENDER scene={sec["name"]}: {e}')   # unfittable even paginated
            bad += 1
            continue
        for pg in pages:
            zs = zs_c + [z for z in zones if z['section'] == pg['name']]
            f_px = pg['font_px']
            line_h = int(f_px * 1.25)
            vis = generate.visible_words(pg['words'], mode, picks)
            if not vis:
                continue      # an empty key-words page has no text block to collide
            lines = style.layout(vis, max(8, int(W * 0.84 / (f_px * 0.52))), f_px,
                                 measure=style.measure)
            block = generate.text_block(style, lines, W, H, f_px, line_h, zs)   # what generate emits
            if block is None:
                print(f'OFFENDER scene={pg["name"]}: text does not fit the safe area clear of the zones')
                bad += 1
                continue
            for z in zs:
                if generate._rects_intersect(block, z['rect']):
                    print(f'OFFENDER scene={pg["name"]} block={block} zone={z}')
                    bad += 1
    if bad:
        return 1
    print('zones OK')
    return 0


if __name__ == '__main__':
    # 0.8.19: exit 1 means "offenders" only — a crash is exit 3, so render_scene.sh can tell them apart
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001 — top-level crash handler: ANY crash must map to exit 3
        import traceback
        traceback.print_exc()
        print(f'check_zone: crashed: {type(e).__name__}: {e}', file=sys.stderr)
        sys.exit(3)
