"""project.py — project folder model + validation (Task 5).

A project lives in projects/<name>/:
  project.json   {name, aspect, resolution:[w,h], fps, variants:[schemeName,...],
                  fonts:{family,roles}, transcript, vo, zones:[...]}
  scheme.json per variant (Task 2), transcript.txt (Task 6), audio/vo.* (Task 7),
  timing.json (G5 shape), fonts/ (gitignored client fonts), src/ (generated pages),
  ai_graphics/ (never written by the generator), renders/ (output)

Set-but-invalid settings fail loudly naming the key (user's global rule).
"""
import json
import os
import re

from . import text_styles
from .config import PKG_ROOT

ASPECTS = {'16:9': (1920, 1080), '9:16': (1080, 1920), '1:1': (1080, 1080), '4:5': (1080, 1350)}
# sizes offered per aspect (menu dropdown); ASPECTS holds each aspect's default
RESOLUTIONS = {
    '16:9': ((1280, 720), (1920, 1080), (2560, 1440), (3840, 2160)),
    '9:16': ((720, 1280), (1080, 1920), (2160, 3840)),
    '1:1': ((720, 720), (1080, 1080), (2160, 2160)),
    '4:5': ((864, 1080), (1080, 1350), (2160, 2700)),
}
FPS_CHOICES = (25, 30, 50, 60)
REQUIRED_KEYS = ('name', 'aspect', 'resolution', 'fps', 'variants')
# every key the menu owns in project.json. Anything else is refused by validate(): AI
# additions belong in ai_graphics/ (ai_layer.py), never in the menu's files (0.5.0 Task 4d).
OWNED_KEYS = REQUIRED_KEYS + ('zones', 'fonts', 'transcript', 'vo', 'graphics', 'wpm', 'language',
                             'aligner', 'full_master', 'text_style',
                             'master_qpmax',   # 0.8.14: render-screen master quality
                             'mp_version',     # part 2: the app version that last upgraded it
                             'decisions')      # part 2 Part B: in-app design decisions
VERSION_RE = re.compile(r'^\d+\.\d+\.\d+$')


class ProjectTooNew(ValueError):
    """project.json was made by a NEWER motion-pipeline than this one."""


def package_version():
    """The app's VERSION file (repo root / brew libexec) — the one reader of it."""
    with open(os.path.join(PKG_ROOT, 'VERSION')) as f:
        return f.read().strip()


def version_tuple(s):
    if not isinstance(s, str) or not VERSION_RE.match(s):
        raise ValueError(f"invalid mp_version {s!r} — want 'X.Y.Z' (key 'mp_version')")
    return tuple(int(n) for n in s.split('.'))


AGENTS_TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates', 'project_AGENTS.md')


def resolution_for(aspect, resolution=None):
    """Resolution [w, h] for an aspect: the aspect's default, or `resolution` if it is one of
    RESOLUTIONS[aspect] (refused loudly otherwise). ONE aspect -> resolution wiring:
    default_project() and the project screen's Save format both read this."""
    base = ASPECTS.get(aspect)
    if base is None:
        raise ValueError(f'invalid aspect {aspect!r} (want one of {sorted(ASPECTS)})')
    if resolution is None:
        return list(base)
    if tuple(resolution) not in RESOLUTIONS[aspect]:
        raise ValueError(f'resolution {list(resolution)} is not offered for {aspect} '
                         f'(want one of {[list(r) for r in RESOLUTIONS[aspect]]})')
    return list(resolution)


def default_project(name, aspect='16:9', fps=60, resolution=None):
    return {'name': name, 'aspect': aspect, 'resolution': resolution_for(aspect, resolution),
            'fps': fps, 'variants': ['default'], 'zones': [], 'fonts': {},
            'transcript': 'transcript.txt', 'vo': None, 'wpm': 140, 'language': 'auto',
            'aligner': 'auto', 'full_master': False, 'text_style': text_styles.DEFAULT,
            'mp_version': package_version()}


def validate(p):
    if not isinstance(p, dict):
        raise TypeError('project.json must be a JSON object')
    for k in REQUIRED_KEYS:
        if k not in p:
            raise ValueError(f'project.json missing key {k!r}')
    foreign = sorted(set(p) - set(OWNED_KEYS))
    if foreign:
        raise ValueError(f'project.json has keys the menu does not own: {foreign} — additions '
                         'belong in ai_graphics/ (see AGENTS.md); move them there, the menu '
                         'will not rewrite this file while they are present')
    if 'decisions' in p:
        from . import decisions
        decisions.validate_decisions(p['decisions'])
    if p['aspect'] not in ASPECTS:
        raise ValueError(f"invalid aspect {p['aspect']!r} (want one of {sorted(ASPECTS)})")
    w, h = p['resolution']
    ar = {'16:9': (16, 9), '9:16': (9, 16), '1:1': (1, 1), '4:5': (4, 5)}[p['aspect']]
    if w * ar[1] != h * ar[0]:
        raise ValueError(f"invalid resolution {p['resolution']} for aspect {p['aspect']} "
                         f"(want {ar[0]}:{ar[1]}, e.g. {[list(r) for r in RESOLUTIONS[p['aspect']]]})")
    if p['fps'] not in FPS_CHOICES:
        raise ValueError(f"invalid fps {p['fps']!r} (want one of {list(FPS_CHOICES)})")
    if 'wpm' in p:
        wpm = p['wpm']
        if not isinstance(wpm, int) or isinstance(wpm, bool) or not 60 <= wpm <= 300:
            raise ValueError(f"invalid wpm {wpm!r} — want an integer 60–300 (key 'wpm')")
    if 'language' in p and p['language'] not in ('de', 'en', 'auto'):
        raise ValueError(f"invalid language {p['language']!r} — want 'de', 'en' or 'auto' (key 'language')")
    if 'aligner' in p and p['aligner'] not in ('auto', 'classical', 'whisper', 'whisper-medium'):
        raise ValueError(f"invalid aligner {p['aligner']!r} — want 'auto', 'classical', 'whisper' or "
                         f"'whisper-medium' (key 'aligner')")
    if 'full_master' in p and not isinstance(p['full_master'], bool):
        raise ValueError(f"invalid full_master {p['full_master']!r} — want true/false (key 'full_master')")
    if 'text_style' in p and p['text_style'] not in text_styles.STYLES:
        raise ValueError(f"invalid text_style {p['text_style']!r} — want one of "
                         f"{sorted(text_styles.STYLES)} (key 'text_style')")
    if 'mp_version' in p:
        version_tuple(p['mp_version'])   # raises naming the key
    if not isinstance(p['variants'], list) or not p['variants']:
        raise ValueError("invalid variants: want a non-empty list of scheme names")
    for z in p.get('zones', []):
        for k in ('section', 'rect'):
            if k not in z:
                raise ValueError(f"zone missing key {k!r}: {z}")
        if len(z['rect']) != 4:
            raise ValueError(f"zone rect must be [x,y,w,h]: {z['rect']}")
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in z['rect']):
            raise ValueError(f"zone rect must be integers x,y,w,h: {z['rect']}")
        zx, zy, zw, zh = z['rect']
        if zx < 0 or zy < 0 or zw <= 0 or zh <= 0:
            raise ValueError(f"zone rect must have x,y >= 0 and w,h > 0: {z['rect']}")
        if 'aspect' in z and z['aspect'] not in ASPECTS:
            raise ValueError(f"invalid zone aspect {z['aspect']!r} (want one of {sorted(ASPECTS)})")
        if z.get('aspect', p['aspect']) == p['aspect']:  # only ACTIVE zones must fit this frame
            fw, fh = p['resolution']
            if zx + zw > fw or zy + zh > fh:
                raise ValueError(f"zone rect {z['rect']} is outside the {fw}×{fh} frame")
    return p


def active_zones(p):
    """Zones active for p's aspect (P1): a zone with no `aspect` (legacy project) means the
    project's aspect. Inactive-aspect zones stay on disk, just unused."""
    return [z for z in p.get('zones', []) if z.get('aspect', p['aspect']) == p['aspect']]


def check_section(project_dir, p, section):
    """(error, muted_note): a readable transcript pins the section names; without one the
    section is accepted with a muted note (the zone is anchored by name, checked at render).
    Moved here from ZonesScreen (0.10.0 Task 3) so the CLI checks the same names."""
    if not section:
        return 'section must not be empty', None
    tpath = os.path.join(project_dir, p.get('transcript', 'transcript.txt'))
    if not os.path.isfile(tpath):
        return None, 'transcript not readable — section not checked'
    from . import transcript as transcript_mod
    try:
        model = transcript_mod.load(tpath)
    except (ValueError, OSError):
        return None, 'transcript not readable — section not checked'
    names = [s['name'] for s in model['sections']]
    sp = os.path.join(project_dir, 'src', 'scenes.json')
    if os.path.isfile(sp):
        # 0.8.3: generated page / topic-chapter names are valid zone anchors too
        with open(sp) as f:
            for s in json.load(f):
                names.append(s['name'])
                for key in ('chapter', 'root'):
                    if s.get(key):
                        names.append(s[key])
    if section not in names:
        return f"unknown section {section!r} — transcript has {names}", None
    return None, None


def set_zone(p, section, rect):
    """Add/update the keep-out zone anchored to `section`; returns p. Raises ValueError naming
    the problem on an empty section, a malformed rect, or a rect outside the frame (0.10.0
    Task 3: the ONE writer behind ZonesScreen and the CLI — project.json stays menu/CLI-owned)."""
    if not section:
        raise ValueError('section must not be empty')
    if len(rect) != 4:
        raise ValueError(f'zone rect must be [x,y,w,h]: {rect}')
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in rect):
        raise ValueError(f'zone rect must be integers x,y,w,h: {rect}')
    zx, zy, zw, zh = rect
    if zx < 0 or zy < 0 or zw <= 0 or zh <= 0:
        raise ValueError(f'zone rect must have x,y >= 0 and w,h > 0: {rect}')
    fw, fh = p['resolution']
    if zx + zw > fw or zy + zh > fh:
        raise ValueError(f'zone rect {list(rect)} is outside the {fw}×{fh} frame')
    zones = [z for z in p.get('zones', []) if z['section'] != section]
    zones.append({'section': section, 'rect': list(rect), 'aspect': p['aspect']})
    p['zones'] = zones
    return p


def clear_zones(p, section=None):
    """Remove the zone anchored to `section`, or every zone when section is None; returns p."""
    if section is None:
        p['zones'] = []
    else:
        p['zones'] = [z for z in p.get('zones', []) if z['section'] != section]
    return p


def chapter_page_counts(project_dir):
    """(n_chapters, n_pages, source) for the TUI (0.8.3 D1'): chapters from
    transcript_model.json; pages + source from src/scenes.json after a generate — source
    'topic' when D7 topic chapters are present, else 'heading'. Pages/source are None before
    the first generate."""
    chapters = None
    tmp = os.path.join(project_dir, 'transcript_model.json')
    if os.path.isfile(tmp):
        with open(tmp) as f:
            chapters = len(json.load(f).get('sections', []))
    pages = source = None
    sp = os.path.join(project_dir, 'src', 'scenes.json')
    if os.path.isfile(sp):
        with open(sp) as f:
            scenes = json.load(f)
        pages = len(scenes)
        source = ('topic' if any(s.get('chapter') and s['chapter'] != s.get('root', s['name'])
                                 for s in scenes) else 'heading')
    return chapters, pages, source


def project_dir(root, name):
    return os.path.join(root, 'projects', name)


def load(project_path):
    """project_path = projects/<name> dir or its project.json; returns validated dict."""
    pj = project_path if project_path.endswith('project.json') else os.path.join(project_path, 'project.json')
    if not os.path.isfile(pj):
        raise ValueError(f'no project.json at {pj}')
    with open(pj) as f:
        p = json.load(f)
    # BEFORE validate(): a newer app's keys would otherwise hit the foreign-key error, which
    # wrongly says they belong in ai_graphics/ (spec "Newer project")
    if isinstance(p, dict) and 'mp_version' in p:
        mine = package_version()
        if version_tuple(p['mp_version']) > version_tuple(mine):
            name = p.get('name') or os.path.basename(os.path.dirname(os.path.abspath(pj)))
            raise ProjectTooNew(f'"{name}" was made with motion-pipeline {p["mp_version"]} (this app '
                                f'is {mine}) — update this app: brew update && brew upgrade motion-pipeline')
    return validate(p)


def save(project_path, p):
    validate(p)
    pj = project_path if project_path.endswith('project.json') else os.path.join(project_path, 'project.json')
    os.makedirs(os.path.dirname(pj), exist_ok=True)
    tmp = pj + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(p, f, indent=2)
        f.write('\n')
    os.replace(tmp, pj)
    write_agents_md(os.path.dirname(pj))


def write_agents_md(project_path):
    """(Re)write the project's AGENTS.md — the three-zone contract for anyone (AI or human)
    adding graphics. Written on EVERY save, so it is current for every project."""
    with open(AGENTS_TEMPLATE) as f:
        text = f.read()
    with open(os.path.join(project_path, 'AGENTS.md'), 'w') as f:
        f.write(text)
