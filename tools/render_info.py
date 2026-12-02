#!/usr/bin/env python3
"""render_info.py — the render_info.json beside each revision's masters (renders/<rev>/<colour>/).

usage:
  render_info.py start  --dir DIR --rev ID --colour C --parts "A B" --arm ARM --hf VERSION
                        --intermediate TAG --content ABS_PATH [--node VERSION]
        write/refresh the file at the start of a render; keeps 'started' while that run is unfinished
        (verify still empty), keeps an earlier 'finished'
  render_info.py finish --dir DIR --verify VERIFIED|FAILED [--verify-only]
        stamp 'finished' + 'verify'; with --verify-only only 'verify' + 'verified_at' (the render time stays)
        (no-op with a note if the file does not exist)
exit: 0 ok, 2 bad arguments
(0.8.13: the 'check' resume-refusal subcommand is deleted — nothing is ever resumed, so a stale
 render_info.json no longer blocks a render; versioned exports live in motion_pipeline/exports.py)
"""
import argparse
import datetime
import json
import os
import subprocess
import sys

NAME = 'render_info.json'


def now():
    return datetime.datetime.now().replace(microsecond=0).isoformat()


def git(*args, cwd):
    r = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True, check=False)
    return r.stdout.strip() if r.returncode == 0 else None


def read(d):
    p = os.path.join(d, NAME)
    try:
        with open(p) as f:
            return json.load(f)
    except FileNotFoundError:
        return None


def write(d, info):
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(d, NAME + '.tmp')
    with open(tmp, 'w') as f:
        json.dump(info, f, indent=2)
        f.write('\n')
    os.replace(tmp, os.path.join(d, NAME))


def main(argv=None):
    doc = __doc__ or ''
    ap = argparse.ArgumentParser(prog='render_info.py', description=doc.split('\n')[0],
                                 epilog=doc.split('\n', 2)[2], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('start')
    f = sub.add_parser('finish')
    for p in (s, f):
        p.add_argument('--dir', required=True)
    s.add_argument('--rev', required=True)
    s.add_argument('--arm', required=True)
    s.add_argument('--hf', required=True)
    s.add_argument('--intermediate', required=True,
                   help='intermediate format tag, e.g. ffv1-bgr0 (10-bit pipeline)')
    s.add_argument('--colour', required=True)
    s.add_argument('--parts', required=True)
    s.add_argument('--content', required=True)
    s.add_argument('--node', default='')
    s.add_argument('--container', default='')   # Task 15: 'mov'
    s.add_argument('--audio', default='')       # Task 15: 'vo+sfx'
    s.add_argument('--scenes', default='')      # Task 15: json list of scene spans, for remux checks
    f.add_argument('--verify', required=True, choices=('VERIFIED', 'FAILED'))
    f.add_argument('--verify-only', action='store_true')
    a = ap.parse_args(argv)

    old = read(a.dir)
    if a.cmd == 'start':
        top = git('rev-parse', '--show-toplevel', cwd=a.content)
        rel = os.path.relpath(a.content, top) if top else None
        info = dict(old or {})
        info.update(rev=a.rev, colour=a.colour, parts=a.parts.split(), hf_arm=a.arm, hf_version=a.hf,
                    intermediate=a.intermediate,
                    node=a.node, container=a.container or None, audio=a.audio or None,
                    scenes=json.loads(a.scenes) if a.scenes else None,
                    pipeline_commit=git('rev-parse', 'HEAD', cwd=a.content),
                    content_tree=git('rev-parse', f'HEAD:{rel}', cwd=a.content) if rel else None,
                    dirty=bool(git('status', '--porcelain', '--', '.', cwd=a.content)),
                    started=(old['started'] if old and old.get('started') and old.get('verify') is None else now()),
                    verify=None)   # one run = one start: render_all calls start before every part
        write(a.dir, info)
        return 0
    if old is None:
        print(f'render_info: no {NAME} in {a.dir}; verify result not recorded')
        return 0
    if a.verify_only:
        old.update(verify=a.verify, verified_at=now())
    else:
        old.update(finished=now(), verify=a.verify)
    write(a.dir, old)
    return 0


if __name__ == '__main__':
    sys.exit(main())
