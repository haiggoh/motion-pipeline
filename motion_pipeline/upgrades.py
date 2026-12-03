"""upgrades.py — bring an older project up to date when it becomes the active project (part 2,
Part A). Only state written ONCE into a project needs a row here; anything the render step
regenerates (src/ pages, timing via align.ALIGN_VERSION) reaches old projects by itself.

Order is the contract: a byte-verified backup of the menu-owned files FIRST, then each pending
row, then the mp_version stamp. A row that raises restores the backup and leaves the stamp, so
the next open retries. ONLY run() raises the stamp: an ordinary project.save() never hides a
pending row. ai_graphics/, renders and audio are never copied, read or written.
"""
import datetime
import filecmp
import glob
import json
import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass

from . import font_index, fonts, generate, project, transcript

RELEASE = '0.8.17'   # the release the first rows ship in (re-check at ship: test pins <= VERSION)

BACKUP_ITEMS = ('project.json', 'transcript_model.json', 'timing.json', 'src', 'AGENTS.md',
                'MOTION_GRAPHICS_PLAYBOOK.md')   # + every scheme*.json (see _items)


@dataclass
class Step:
    version: str                         # introduced in
    id: str
    notice: str                          # one plain-language line for the user
    applies: Callable[[str, dict], bool]
    apply: Callable[[str, dict], None]


@dataclass
class Result:
    from_version: str
    to_version: str
    backup_dir: str | None
    applied: list                        # notices of the rows that ran
    error: str | None = None


def _fonts_target(pd, p):
    """The fonts block with every role on its face's REAL OS/2 weight (old saves held 400 where
    the face is Bold 700). Raises when a face cannot be resolved."""
    norm = fonts.normalise_fonts(p['fonts'], pd)
    resolved = fonts.resolve_role_map(pd, norm)
    roles = {}
    for role, r in norm['roles'].items():
        real = font_index.read_os2_weight(resolved[role]['file'], resolved[role]['index'])
        roles[role] = dict(r, weight=real or r['weight'])
    return {**p['fonts'], 'roles': roles}


def _fonts_applies(pd, p):
    if not p.get('fonts'):
        return False
    try:
        return _fonts_target(pd, p) != p['fonts']   # legacy shape, or a stored weight != real
    except (ValueError, TypeError, OSError):
        return False   # an unresolvable face is the render's font gate to report, not a row to retry


def _fonts_apply(pd, p):
    p['fonts'] = _fonts_target(pd, p)
    project.save(pd, p)


def _transcript_path(pd, p):
    return os.path.join(pd, p.get('transcript') or 'transcript.txt')


def _pages_applies(pd, p):
    return os.path.isfile(os.path.join(pd, 'src', 'scenes.json')) and os.path.isfile(_transcript_path(pd, p))


def _pages_apply(pd, p):
    # the model from the same source render_cli.prepare_inputs writes it from; never align here
    # (re-alignment is the render step's job — align.ALIGN_VERSION)
    with open(os.path.join(pd, 'transcript_model.json'), 'w') as f:
        json.dump(transcript.load(_transcript_path(pd, p)), f)
    generate.generate(pd, 'default')


STEPS = [
    Step(RELEASE, 'fonts-real-weight', "Fonts: each role now uses its face's real weight",
         _fonts_applies, _fonts_apply),
    Step(RELEASE, 'rebuild-pages', 'Chapters and pages rebuilt with the current splitter',
         _pages_applies, _pages_apply),
]


def pending(project_dir, p=None) -> list:
    p = project.load(project_dir) if p is None else p
    have = project.version_tuple(p.get('mp_version', '0.0.0'))
    return [s for s in STEPS if have < project.version_tuple(s.version) and s.applies(project_dir, p)]


def _items(project_dir):
    schemes = sorted(os.path.basename(x) for x in glob.glob(os.path.join(glob.escape(project_dir), 'scheme*.json')))
    return list(BACKUP_ITEMS) + schemes


def backup(project_dir, from_version) -> str:
    """Copy the menu-owned files to backups/pre-upgrade-<from>-<stamp>/ and byte-compare every
    copy; any mismatch removes the partial backup and raises OSError naming the file."""
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    dst = os.path.join(project_dir, 'backups', f'pre-upgrade-{from_version}-{stamp}')
    n = 2
    while os.path.exists(dst):
        dst = os.path.join(project_dir, 'backups', f'pre-upgrade-{from_version}-{stamp}-{n}')
        n += 1
    os.makedirs(dst)
    copied = []
    for item in _items(project_dir):
        src = os.path.join(project_dir, item)
        if os.path.isdir(src):
            rels = [os.path.relpath(os.path.join(r, f), project_dir) for r, _d, fs in os.walk(src) for f in fs]
        elif os.path.isfile(src):
            rels = [item]
        else:
            continue
        for rel in rels:
            os.makedirs(os.path.dirname(os.path.join(dst, rel)), exist_ok=True)
            shutil.copy2(os.path.join(project_dir, rel), os.path.join(dst, rel))
            copied.append(rel)
    filecmp.clear_cache()
    for rel in copied:
        if not filecmp.cmp(os.path.join(project_dir, rel), os.path.join(dst, rel), shallow=False):
            shutil.rmtree(dst, ignore_errors=True)   # our own just-made copy, never the project
            raise OSError(f'backup copy differs from the original: {rel}')
    return dst


def _restore(project_dir, backup_dir):
    """Put every menu-owned item back exactly as the backup holds it; one that did not exist
    before the upgrade is removed. Directories are replaced whole."""
    for item in sorted(set(_items(project_dir)) | set(_items(backup_dir))):
        here, saved = os.path.join(project_dir, item), os.path.join(backup_dir, item)
        if os.path.isdir(here):
            shutil.rmtree(here)
        elif os.path.exists(here):
            os.remove(here)
        if os.path.isdir(saved):
            shutil.copytree(saved, here)
        elif os.path.isfile(saved):
            shutil.copy2(saved, here)


def notice_lines(project_dir, result) -> list:
    """The user-facing notice — ONE text for the TUI dialog and the CLI's `upgrade:` lines."""
    try:
        name = project.load(project_dir)['name']
    except (ValueError, OSError):
        name = os.path.basename(os.path.normpath(project_dir))
    where = f'backups/{os.path.basename(result.backup_dir)}/' if result.backup_dir else ''
    if result.error:
        return [f'Upgrade of "{name}" failed and was undone: {result.error}.'
                + (f' Backup: {where}' if where else '')]
    return [f'Backed up to {where} — "{name}" upgraded to {result.to_version}:'] + \
        [f'• {n}' for n in result.applied]


def run(project_dir) -> Result | None:
    """Upgrade the project if it is older than this app. None when it is already current.
    project.load errors (ProjectTooNew, an invalid project) reach the caller unchanged."""
    p = project.load(project_dir)
    to = project.package_version()
    stamp = p.get('mp_version')
    if stamp == to:
        return None
    frm = stamp or 'unversioned'
    todo = pending(project_dir, p)
    if not todo:
        p['mp_version'] = to
        project.save(project_dir, p)
        return Result(frm, to, None, [])
    try:
        b = backup(project_dir, frm)
    except OSError as e:
        return Result(frm, to, None, [], error=f'backup failed, nothing was changed: {e}')
    applied = []
    try:
        for s in todo:
            s.apply(project_dir, project.load(project_dir))
            applied.append(s.notice)
        q = project.load(project_dir)
        q['mp_version'] = to
        project.save(project_dir, q)
    except Exception as e:  # noqa: BLE001 — deliberate: ANY row failure restores the backup and is shown
        _restore(project_dir, b)
        return Result(frm, to, b, [], error=f'{type(e).__name__}: {e}')
    return Result(frm, to, b, applied)
