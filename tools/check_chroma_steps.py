#!/usr/bin/env python3
"""check_chroma_steps.py — 10-bit-pipeline gate: no chroma staircase on a background strip.

usage:
  check_chroma_steps.py --video M.mp4 --frame N --strip x0,x1,y0,y1 [--max-step 2.0]

Decodes frame N of VIDEO as yuv422p10le, reads the Cb plane (4:2:2: half width, full height),
takes the interquartile mean over the strip's rows y0..y1 (full-res coordinates; Cb columns are x/2;
small objects in a few rows, e.g. background particles, are ignored — 0.8.15) and prints:
  - max |neighbour step| between adjacent averaged Cb columns, in 10-bit codes
  - the % of averaged samples that are multiples of 4 (the 8-bit-derived staircase signature)
exit 0 when max step <= --max-step or the background is achromatic (Cb and Cr exactly neutral,
varying luma: a grey scheme has no chroma to staircase), 1 when it exceeds it OR the Cb strip is
perfectly flat otherwise (nothing painted or nothing Cb can measure, 0.8.14), 2 on bad arguments,
3 on decode error.
Strips per part live in tools/mac/chroma_strips.json {part: [{frame, strip}]} (part-local frames,
background-only rectangles — each confirmed by viewing a still when it was picked).
"""
import argparse
import subprocess
import sys
from typing import NoReturn

import numpy as np


def die(msg, code) -> NoReturn:
    print(f"check_chroma_steps: {msg}", file=sys.stderr)
    sys.exit(code)


def ffprobe_dims(video):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "csv=p=0", video],
        capture_output=True, text=True, check=False)
    if r.returncode != 0:
        die(f"ffprobe failed for {video}: {r.stderr.strip()}", 3)
    try:
        w, h = (int(x) for x in r.stdout.strip().split(","))
    except ValueError:
        die(f"cannot parse dimensions from ffprobe: {r.stdout!r}", 3)
    if w <= 0 or h <= 0 or w % 2:
        die(f"bad dimensions {w}x{h}", 3)
    return w, h


def decode_planes(video, frame, w, h):
    """Frame N as yuv422p10le -> (Y, Cb as float64, Cr); Y is full width, Cb/Cr half width."""
    vf = f"trim=start_frame={frame}:end_frame={frame + 1},setpts=PTS-STARTPTS"
    r = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", video, "-vf", vf, "-f", "rawvideo",
         "-pix_fmt", "yuv422p10le", "-"],
        capture_output=True, check=False)
    expect = (w * h + 2 * (w // 2) * h) * 2
    if r.returncode != 0 or len(r.stdout) != expect:
        die(f"decode failed for {video} frame {frame} (rc={r.returncode}, {len(r.stdout)} bytes, want {expect}): {r.stderr.decode(errors='replace').strip()}", 3)
    ysz, csz = w * h, (w // 2) * h
    y = np.frombuffer(r.stdout, dtype="<u2", count=ysz).reshape(h, w)
    cb = np.frombuffer(r.stdout, dtype="<u2", count=csz, offset=ysz * 2).reshape(h, w // 2)
    cr = np.frombuffer(r.stdout, dtype="<u2", count=csz, offset=(ysz + csz) * 2).reshape(h, w // 2)
    return y, cb.astype(np.float64), cr


def main():
    ap = argparse.ArgumentParser(add_help=True, description="Chroma-staircase gate on a Cb strip (see module docstring).")
    ap.add_argument("--video", required=True)
    ap.add_argument("--frame", type=int, required=True)
    ap.add_argument("--strip", required=True, help="x0,x1,y0,y1 in full-res coordinates")
    ap.add_argument("--max-step", type=float, default=2.0, help="fail when max |neighbour step| exceeds this (10-bit codes)")
    try:
        args = ap.parse_args()
    except SystemExit as e:
        sys.exit(2 if e.code not in (0,) else 0)
    try:
        x0, x1, y0, y1 = (int(v) for v in args.strip.split(","))
    except ValueError:
        die(f"bad --strip {args.strip!r} (want x0,x1,y0,y1)", 2)
    if not (0 <= x0 < x1) or not (0 <= y0 < y1):
        die(f"bad --strip {args.strip!r} (need 0 <= x0 < x1 and 0 <= y0 < y1)", 2)

    w, h = ffprobe_dims(args.video)
    if x1 > w or y1 > h:
        die(f"strip {args.strip} outside frame {w}x{h}", 2)
    y, cb, cr = decode_planes(args.video, args.frame, w, h)
    cx0, cx1, cy0, cy1 = x0 // 2, x1 // 2, y0, y1
    if cx1 - cx0 < 2:
        die(f"strip {args.strip} narrower than 2 Cb columns", 2)
    # 0.8.15: interquartile mean per column (drop the top/bottom quarter of rows): a staircase runs
    # through EVERY row and survives it; a small object in a few rows — e.g. a particle crossing
    # the strip (full render, scene 10: mean 2.77, IQM 1.04 lossless) — does not. (That particle
    # was drawn by the project's AI layer; scenes with AI graphics are now skipped by the caller.)
    # Measured: real encode banding reads HIGHER on it (2.70 vs mean 2.26).
    s = np.sort(cb[cy0:cy1, cx0:cx1].astype(float), axis=0)
    q = s.shape[0] // 4
    prof = s[q:s.shape[0] - q].mean(axis=0)
    steps = np.abs(np.diff(prof))
    max_step = float(steps.max())
    neutral = 512  # 10-bit limited-range zero chroma
    if ((cb[cy0:cy1, cx0:cx1] == neutral).all() and (cr[cy0:cy1, cx0:cx1] == neutral).all()
            and np.ptp(y[y0:y1, x0:x1]) > 0):
        # mp-chroma-gate-bw: a painted grey background (R=G=B, e.g. a #000->#fff scheme) has Cb AND
        # Cr exactly neutral — no chroma, so no chroma staircase is possible (a flat Cb alone could
        # still hide a Cr staircase). Varying luma shows it was painted.
        print(f"strip x{x0}-{x1} y{y0}-{y1} at frame {args.frame}: neutral Cb and Cr, varying luma — achromatic background")
        print("PASS: achromatic background, no chroma to staircase")
        sys.exit(0)
    if np.ptp(cb[cy0:cy1, cx0:cx1]) == 0:
        # 0.8.14: a painted, dithered background is never perfectly flat — a flat strip (Cb AND
        # luma) means the frame showed no background (frame 0 used to be transparent = black), so
        # nothing was measured; passing it hid a real staircase for weeks
        print(f"strip x{x0}-{x1} y{y0}-{y1} at frame {args.frame}: perfectly flat Cb — nothing to measure")
        print("FAIL: nothing to measure (no background painted in the strip)")
        sys.exit(1)
    mod4 = float(100.0 * np.mean(np.round(prof) % 4 == 0))
    verdict = "PASS" if max_step <= args.max_step else "FAIL"
    print(f"strip x{x0}-{x1} y{y0}-{y1} at frame {args.frame}: {cx1 - cx0} Cb cols x {cy1 - cy0} rows")
    print(f"max |neighbour step|: {max_step:.2f} (10-bit codes, threshold {args.max_step})   samples%4==0: {mod4:.1f}%")
    print(f"{verdict}: {'no staircase' if max_step <= args.max_step else f'staircase {max_step:.2f} > {args.max_step}'}")
    sys.exit(0 if max_step <= args.max_step else 1)


if __name__ == "__main__":
    main()
