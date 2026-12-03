"""exports.py — input fingerprint, versioned export discovery, keep-both rename (0.8.13).

A render's target folder is renders/<variant> or renders/<variant>_v<N>. When the latest
folder holds masters made from a DIFFERENT input fingerprint, the caller offers Overwrite /
Keep both; keep_both() versions the old folder (retroactive _v1 when unversioned) and its
files, so nothing is ever deleted or mixed
(plan 2026-12-01-motion-pipeline-0.8.13-export-versioning.md).
"""
import hashlib
import json
import os
import re
from typing import NamedTuple

PKG_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# human label per fingerprint component; unknown project:<key> falls back to the bare key
_LABELS = (
    ('resolution', 'resolution'), ('aspect', 'aspect ratio'), ('fps', 'frame rate'),
    ('text_style', 'text animation'), ('zones', 'keep-out zones'), ('fonts', 'fonts'),
    ('master_qpmax', 'master quality'),
    ('tree:fonts', 'fonts'), ('tree:ai_graphics', 'motion graphics'),
    ('tree:src', 'motion graphics'), ('file:scheme.json', 'colour scheme'),
    ('file:timing.json', 'timing / transcript'),
    ('file:transcript_model.json', 'timing / transcript'),
    ('vo', 'voice-over'), ('vo_file', 'voice-over'),
    ('hyperframes', 'render toolchain'), ('app_version', 'motion-pipeline version'),
)


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _hash_file(path: str) -> str:
    with open(path, 'rb') as f:
        return _hash(f.read())


def _tree_hash(project_dir: str, *subs: str, exclude=None) -> str:
    """sha256 over (relpath, file-hash) of every file under project_dir/<sub>, sorted; '' when absent."""
    h = hashlib.sha256()
    seen = False
    for sub in subs:
        base = os.path.join(project_dir, sub)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames.sort()
            for fn in sorted(filenames):
                rel = os.path.join(sub, os.path.relpath(os.path.join(dirpath, fn), base))
                if exclude and exclude(rel):
                    continue
                seen = True
                h.update(rel.encode('utf-8', 'surrogateescape'))
                h.update(b'\0')
                h.update(_hash_file(os.path.join(dirpath, fn)).encode())
                h.update(b'\0')
    return h.hexdigest() if seen else ''


def _generated_src(rel: str) -> bool:
    """src/ entries the generator rewrites on every run: scene pages, scenes.json,
    element_ids.json, and the copied fonts/ + ai_graphics/ trees (those two are hashed
    at the project root instead, so a generate never moves the fingerprint)."""
    base = os.path.basename(rel)
    return (base in ('scenes.json', 'element_ids.json')
            or re.fullmatch(r'scene_\d+.*\.html', base) is not None
            or rel.startswith(('src/fonts/', 'src/ai_graphics/')))


def fingerprint(project_dir: str) -> dict:
    """sha256 per input component — everything a render's look is derived from."""
    from . import render_cli   # lazy: render_cli's callers import this module lazily too
    with open(os.path.join(project_dir, 'project.json')) as f:
        pj = json.load(f)
    fp = {}
    for k in sorted(pj):
        if k == 'name':
            continue
        fp[f'project:{k}'] = _hash(json.dumps(pj[k], sort_keys=True, default=str).encode())
    vo = pj.get('vo')
    vo_path = os.path.join(project_dir, vo) if (vo and not os.path.isabs(vo)) else vo
    if vo_path and os.path.isfile(vo_path):
        fp['vo_file'] = _hash_file(vo_path)   # content hash: an mtime touch is not a change
    else:
        fp['vo_file'] = ''
    for name in ('transcript_model.json', 'timing.json', 'scheme.json'):
        path = os.path.join(project_dir, name)
        fp[f'file:{name}'] = _hash_file(path) if os.path.isfile(path) else ''
    fp['tree:src'] = _tree_hash(project_dir, 'src', exclude=_generated_src)
    fp['tree:fonts'] = _tree_hash(project_dir, 'fonts')
    fp['tree:ai_graphics'] = _tree_hash(project_dir, 'ai_graphics')
    from . import project as pm   # lazy, as elsewhere in this module
    fp['app_version'] = pm.package_version()   # one VERSION reader (part 2 Task 1)
    fp['hyperframes'] = render_cli.hf_pin()
    return fp


def changes(old, new) -> list:
    """Deduped human labels for every component that differs, in new's first-seen order.
    old=None (a pre-0.8.13 render carries no fingerprint) -> ['rendered before 0.8.13']."""
    if old is None:
        return ['rendered before 0.8.13']
    labels = dict(_LABELS)
    out = []
    for k, v in new.items():
        if old.get(k) == v:
            continue
        if k.startswith('project:'):
            label = labels.get(k[len('project:'):], k[len('project:'):])
        else:
            label = labels.get(k, k)
        if label not in out:
            out.append(label)
    return out


class ExportState(NamedTuple):
    dir: str
    version: int | None
    has_masters: bool
    changed: list


def latest(project_dir, variant):
    """(dir, version): highest renders/<variant>_v<N>, else renders/<variant> with version None."""
    base = os.path.join(project_dir, 'renders')
    best: tuple[int, str] | None = None
    if os.path.isdir(base):
        pat = re.compile(re.escape(variant) + r'_v(\d+)$')
        for name in os.listdir(base):
            m = pat.fullmatch(name)
            if m and os.path.isdir(os.path.join(base, name)):
                n = int(m.group(1))
                if best is None or n > best[0]:
                    best = (n, os.path.join(base, name))
    if best is not None:
        return best[1], best[0]
    return os.path.join(base, variant), None


def suffix(version):
    return '' if version is None else f'_v{version}'


def state(project_dir, variant) -> ExportState:
    """The current export folder: masters = *.mov in it; changed compares its render_info.json
    'fingerprint' with the project's fingerprint — [] when the folder holds no masters."""
    d, version = latest(project_dir, variant)
    has_masters = os.path.isdir(d) and any(f.endswith('.mov') for f in os.listdir(d))
    changed = []
    if has_masters:
        old = None
        info_path = os.path.join(d, 'render_info.json')
        if os.path.isfile(info_path):
            with open(info_path) as f:
                old = json.load(f).get('fingerprint')
        changed = changes(old, fingerprint(project_dir))
    return ExportState(d, version, has_masters, changed)


def _atomic_json(path, obj):
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(obj, f, indent=2)
        f.write('\n')
    os.replace(tmp, path)


def keep_both(project_dir, variant):
    """Version the latest export dir (retroactive _v1 when unversioned); return
    (fresh empty renders/<variant>_v<N+1>, '_v<N+1>') for the new render. Never deletes."""
    from . import project as pm
    from . import render_cli
    base = os.path.join(project_dir, 'renders')
    d, version = latest(project_dir, variant)
    if version is None:
        version = 1
        os.rename(d, os.path.join(base, f'{variant}_v1'))
        d = os.path.join(base, f'{variant}_v1')
        _version_dir_contents(d, variant, '_v1')
    new_suf = f'_v{version + 1}'
    new_dir = os.path.join(base, f'{variant}{new_suf}')
    os.makedirs(new_dir, exist_ok=True)
    render_cli._write_sequence(project_dir, pm.load(project_dir), d, variant, suffix=f'_v{version}')
    return new_dir, new_suf


def _version_dir_contents(d, variant, suf):
    """Rename an export dir's files in place to carry `suf` and rewrite its JSON sidecars."""
    for fn in sorted(os.listdir(d)):
        path = os.path.join(d, fn)
        if not os.path.isfile(path):
            continue
        if fn.endswith('.mov'):
            os.rename(path, path[:-4] + suf + '.mov')
        elif fn in (f'{variant}_preview.mp4', f'{variant}_full.mov', f'{variant}_sequence.xml'):
            os.rename(path, os.path.join(d, f'{variant}{suf}_{fn[len(variant) + 1:]}'))
    tl = os.path.join(d, 'timeline.json')
    if os.path.isfile(tl):
        with open(tl) as f:
            data = json.load(f)
        for e in data:
            if str(e.get('file', '')).endswith('.mov'):
                e['file'] = e['file'][:-4] + suf + '.mov'
        _atomic_json(tl, data)
    info = os.path.join(d, 'render_info.json')
    if os.path.isfile(info):
        with open(info) as f:
            j = json.load(f)
        if isinstance(j.get('parts'), list):
            j['parts'] = [p + suf if isinstance(p, str) else p for p in j['parts']]
        _atomic_json(info, j)


def _dir_size(path):
    total = 0
    for dirpath, _dirs, files in os.walk(path):
        for fn in files:
            total += os.path.getsize(os.path.join(dirpath, fn))
    return total


def test_render_dirs(project_dir):
    """(dir, bytes) for every non-empty scratch/test-render/* plus scratch/bg-test and
    scratch/ai-test — the only dirs the delete-test-renders protocol may remove (Task 2b)."""
    out = []
    scratch = os.path.join(project_dir, 'scratch')
    tr = os.path.join(scratch, 'test-render')
    if os.path.isdir(tr):
        for name in sorted(os.listdir(tr)):
            p = os.path.join(tr, name)
            if os.path.isdir(p) and not os.path.islink(p):
                s = _dir_size(p)
                if s > 0:
                    out.append((p, s))
    for name in ('bg-test', 'ai-test'):
        p = os.path.join(scratch, name)
        if os.path.isdir(p):
            s = _dir_size(p)
            if s > 0:
                out.append((p, s))
    return out


def delete_test_renders(project_dir):
    """rmtree exactly the dirs test_render_dirs() returns; each is verified (realpath) to live
    under <project>/scratch/ first — a symlink pointing outside is refused, not followed."""
    import shutil
    scratch = os.path.realpath(os.path.join(project_dir, 'scratch'))
    removed = []
    for d, _size in test_render_dirs(project_dir):
        if not os.path.realpath(d).startswith(scratch + os.sep):
            continue
        shutil.rmtree(d)
        removed.append(d)
    return removed
