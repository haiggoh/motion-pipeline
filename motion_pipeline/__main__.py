"""motion_pipeline CLI entry point — launches the interactive project menu (Textual TUI).

usage: python3 -m motion_pipeline [--help] [--version] [--check-render] [--setup-render]
       [--check-graphics DIR]
       [--render-test DIR [--section NAME] [--from S] [--to E] [--draft] [--dry-run] [--stills LIST]]
       [--set-zone DIR --section NAME --rect x,y,w,h | --clear-zones DIR [--section NAME]]
  (no args)           launch the interactive menu
  --help              print this usage, exit 0
  --version           print the package version, exit 0
  --check-render      report the render toolchain (hyperframes, node, ffmpeg, chrome); exit 3 if missing
  --setup-render      install the render toolchain into ~/.cache/motion-pipeline (outside the package)
  --dry-run           with --setup-render: print the commands, run nothing;
                      with --render-test: print the plan, run nothing
  --check-graphics    validate ai_graphics manifest + SFX + licences; exit 0 ok / 1 problems / 3 project error
  --render-test       render one scene span into <project>/scratch/ai-test/ (Task 22)
  --set-zone          set/update a keep-out zone in project DIR; exit 2 on an invalid value
                      (unknown section, rect outside the frame), project.json unchanged
  --clear-zones       remove one zone (--section) or all zones from project DIR
  anything else: usage on stderr, exit 2
"""
import argparse
import sys

from . import __version__

USAGE = __doc__


def _parse_rect(s):
    try:
        return [int(v) for v in s.split(',')]
    except ValueError:
        raise ValueError(f'invalid rect {s!r} — want x,y,w,h (frame pixels)')


def _zones_cli(a):
    """0.10.0 Task 3: the sanctioned writer for keep-out zones — project.json stays
    menu/CLI-owned (project_AGENTS.md), so the AI sets zones here, never by editing the file."""
    from . import project
    d = a.set_zone or a.clear_zones
    if a.set_zone and (a.section is None or a.rect is None):
        print('motion-pipeline: --set-zone needs --section NAME and --rect x,y,w,h', file=sys.stderr)
        return 2
    try:
        p = project.load(d)
        if a.set_zone:
            err, _ = project.check_section(d, p, a.section)
            if err:
                raise ValueError(err)
            project.set_zone(p, a.section, _parse_rect(a.rect))
        else:
            project.clear_zones(p, a.section)
    except (ValueError, OSError) as e:
        print(f'motion-pipeline: {e}', file=sys.stderr)
        return 2
    # save() re-validates; a raise here would be a bug (set_zone checked already) — let it
    # traceback loudly rather than masquerading as a clean exit 2
    project.save(d, p)
    if a.set_zone:
        print(f'set zone for {a.section!r}: {a.rect} in {d}')
    else:
        print(f"cleared {'zone ' + repr(a.section) if a.section else 'all zones'} in {d}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog='motion_pipeline', description='motion_pipeline — no-code motion-graphics render pipeline',
                                 epilog=USAGE, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--version', action='version', version=f'motion_pipeline {__version__}')
    ap.add_argument('--check-render', action='store_true', help='report the render toolchain')
    ap.add_argument('--setup-render', action='store_true', help='install the render toolchain')
    ap.add_argument('--dry-run', action='store_true', help='with --setup-render: print the commands, run nothing; with --render-test: print the plan, run nothing')
    ap.add_argument('--check-graphics', metavar='DIR',
                    help='validate ai_graphics manifest + SFX + licences; exit 0 ok / 1 problems / 3 project error')
    ap.add_argument('--render-test', metavar='DIR', help='render one scene span into <project>/scratch/ai-test/')
    ap.add_argument('--section', help='with --render-test: section name')
    ap.add_argument('--from', dest='from_s', type=float, help='with --render-test: span start (s)')
    ap.add_argument('--to', dest='to_s', type=float, help='with --render-test: span end (s)')
    ap.add_argument('--draft', action='store_true', help='with --render-test: draft quality')
    ap.add_argument('--stills', metavar='LIST',
                    help='with --render-test: comma-separated word ids and/or seconds — one still '
                         'each at the word start + 0.25 s (clamped to the word end)')
    ap.add_argument('--set-zone', metavar='DIR',
                    help='set/update the keep-out zone for --section at --rect x,y,w,h in project DIR')
    ap.add_argument('--rect', help='with --set-zone: rect x,y,w,h in frame pixels')
    ap.add_argument('--clear-zones', metavar='DIR',
                    help='remove the keep-out zone for --section in project DIR, or all zones without --section')
    a = ap.parse_args(argv)
    if a.stills and not a.render_test:
        ap.error('--stills needs --render-test')   # 0.13.1: else --stills alone would open the TUI
    if a.set_zone or a.clear_zones:
        return _zones_cli(a)
    if a.check_graphics or a.render_test:
        from . import render_cli
        args = []
        if a.check_graphics:
            args += ['--check-graphics', a.check_graphics]
        if a.render_test:
            args += ['--render-test', a.render_test]
            for flag, val in (('--section', a.section), ('--from', a.from_s), ('--to', a.to_s)):
                if val is not None:
                    args += [flag, str(val)]
            if a.draft:
                args.append('--draft')
            if a.stills:
                args += ['--stills', a.stills]
            if a.dry_run:
                args.append('--dry-run')
        return render_cli.main(args)
    if a.check_render or a.setup_render:
        from . import render_cli
        if a.check_render:
            return render_cli.main(['--check'])
        return render_cli.main(['--setup', '--dry-run'] if a.dry_run else ['--setup'])
    from .tui.app import MenuApp
    MenuApp().run()
    return 0


if __name__ == '__main__':
    sys.exit(main())
