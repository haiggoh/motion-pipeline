"""ai_layer.py — the AI-owned zone of a project: ai_graphics/ (0.5.0 Task 4d).

An AI (or a human) adds extra motion graphics ONLY here, declared in
ai_graphics/manifest.json:

  {"graphics": [
     {"id": "spark", "file": "spark.html", "anchor": {"word": "w12"},      "layer": "above"},
     {"id": "pulse", "file": "pulse.js",   "anchor": {"section": "Intro"}, "layer": "below"}]}

  id      unique, lowercase letters/digits/-/_
  file    a file inside ai_graphics/: .html (a fragment placed on the page) or .js (a script
          loaded after the page's own script; it can read window.MP.timings / MP.anchors)
  anchor  exactly ONE of {"word": <word id>} or {"section": <section name>} — never seconds,
          so a new voiceover take re-times the graphic automatically
  layer   "above" (default) or "below" the generated text

The menu never writes here and its files never reference it; the generator only READS it
(copies listed files into src/ai_graphics/ and wires them into the matching section page).
"""
import json
import os
import re

DIR = 'ai_graphics'
MANIFEST = os.path.join(DIR, 'manifest.json')
_ID = re.compile(r'^[a-z0-9][a-z0-9_-]{0,63}$')
LAYERS = ('above', 'below')
# L1 helpers a declarative shape step may call (mp_lib.js). `random` is a PRNG factory, not a
# scene action — it stays out of the vocabulary (determinism rule).
SHAPE_TYPES = ('el', 'enter', 'exit', 'drawOn', 'float', 'inZone')
SNAPSHOT_DIR = os.path.join('scratch', 'ai_graphics-snapshots')   # NOT under scratch/ai-test:
SNAPSHOT_KEEP = 10                                                 # --clean-test-renders wipes that
_SNAP_NAME = re.compile(r'^\d{8}T\d{6}\.\d{6}Z$')


def _tree_digest(root):
    import hashlib
    h = hashlib.sha256()
    for dp, dns, fns in os.walk(root):
        dns.sort()
        for fn in sorted(fns):
            p = os.path.join(dp, fn)
            h.update(os.path.relpath(p, root).encode() + b'\0')
            if os.path.isfile(p):
                with open(p, 'rb') as f:
                    h.update(hashlib.sha256(f.read()).digest())
    return h.hexdigest()


def snapshot_ai_graphics(project_dir):
    """0.13 A13: copy ai_graphics/ to scratch/ai_graphics-snapshots/<UTC timestamp>/ unless it is
    byte-identical to the newest snapshot, keeping the newest 10 (only snapshot-named dirs inside
    that folder are ever deleted). Returns the new snapshot's path, or None."""
    import shutil
    import time
    src = os.path.join(project_dir, DIR)
    if not os.path.isdir(src):
        return None
    root = os.path.join(project_dir, SNAPSHOT_DIR)
    os.makedirs(root, exist_ok=True)
    names = sorted(n for n in os.listdir(root) if _SNAP_NAME.match(n)
                   and os.path.isdir(os.path.join(root, n)) and not os.path.islink(os.path.join(root, n)))
    if names and _tree_digest(os.path.join(root, names[-1])) == _tree_digest(src):
        return None
    t = time.time()
    name = time.strftime('%Y%m%dT%H%M%S', time.gmtime(t)) + f'.{int(t * 1e6) % 1000000:06d}Z'
    dst = os.path.join(root, name)
    shutil.copytree(src, dst, ignore_dangling_symlinks=True)
    for old in (names + [name])[:-SNAPSHOT_KEEP]:
        shutil.rmtree(os.path.join(root, old))
    return dst


def load_manifest(project_dir, words, extra_names=None):
    """Validated manifest entries ([] when there is no manifest). `words` = transcript model
    words (dicts with id + section) used to resolve word anchors to their section.
    `extra_names` = additional valid anchor names (0.8.3: generated PAGE names — validation
    accepts chapter AND page names; a chapter anchor resolves to its first page)."""
    path = os.path.join(project_dir, MANIFEST)
    if not os.path.isfile(path):
        return []
    # 0.8.15: read here — the one function every caller passes through — not passed by each of
    # them: former [tag] token ids, from the model written next to the manifest every render
    tag_words = {}
    mp = os.path.join(project_dir, 'transcript_model.json')
    if os.path.isfile(mp):
        with open(mp) as f:
            tag_words = json.load(f).get('tag_words') or {}
    with open(path) as f:
        try:
            m = json.load(f)
        except json.JSONDecodeError as e:
            raise ValueError(f'{MANIFEST}: not valid JSON ({e})') from e
    if not isinstance(m, dict) or not isinstance(m.get('graphics'), list):
        raise TypeError(f'{MANIFEST}: want {{"graphics": [...]}}')
    sections = {w['section'] for w in words} | set(extra_names or [])
    word_section = {w['id']: w['section'] for w in words}
    seen, out = set(), []
    for g in m['graphics']:
        gid = g.get('id') if isinstance(g, dict) else None
        where = f'{MANIFEST} entry {gid!r}'
        if not isinstance(gid, str) or not _ID.match(gid):
            raise ValueError(f'{where}: id must be lowercase letters/digits/-/_')
        if gid in seen:
            raise ValueError(f'{where}: duplicate id')
        seen.add(gid)
        fname = g.get('file')
        shapes = g.get('shapes')
        norm_shapes = []
        if (fname is None) == (shapes is None):
            raise ValueError(f'{where}: exactly one of "file" or "shapes" is required')
        if fname is not None:
            if not isinstance(fname, str) or os.path.isabs(fname) or '..' in fname.split('/'):
                raise ValueError(f'{where}: file must be a relative path inside {DIR}/')
            if not fname.endswith(('.html', '.js')):
                raise ValueError(f'{where}: file {fname!r} must be .html or .js')
            if not os.path.isfile(os.path.join(project_dir, DIR, fname)):
                raise ValueError(f'{where}: file {fname!r} not found in {DIR}/')
        else:
            if not isinstance(shapes, list) or not shapes:
                raise ValueError(f'{where}: shapes must be a non-empty list')
            for si, s in enumerate(shapes):
                swhere = f'{where} shape {si}'
                if not isinstance(s, dict):
                    raise TypeError(f'{swhere}: must be an object')
                stype = s.get('type')
                if stype not in SHAPE_TYPES:
                    raise ValueError(f'{swhere}: unknown shape type {stype!r} — want one of '
                                     f'{list(SHAPE_TYPES)} (L1 helpers in mp_lib.js)')
                at = s.get('at')
                if isinstance(at, str):
                    if at.startswith('#'):
                        if at[1:] not in sections:
                            raise ValueError(f'{swhere}: unknown section {at[1:]!r}')
                    elif at not in word_section:
                        raise ValueError(f'{swhere}: unknown word id {at!r}')
                elif isinstance(at, (int, float)) and not isinstance(at, bool):
                    at = float(at)
                else:
                    raise TypeError(f'{swhere}: at must be a word id, a "#section" or seconds, got {at!r}')
                props = s.get('props', {})
                if not isinstance(props, dict):
                    raise TypeError(f'{swhere}: props must be an object')
                anchor = s.get('anchor')
                if anchor is not None and not isinstance(anchor, str):
                    raise ValueError(f'{swhere}: anchor must be a string (element name)')
                step = {'type': stype, 'at': at, 'props': props}
                if anchor is not None:
                    step['anchor'] = anchor   # runShapes registers/looks up elements by it
                norm_shapes.append(step)
        anchor = g.get('anchor')
        if not isinstance(anchor, dict) or len(anchor) != 1 or set(anchor) - {'word', 'section'}:
            raise ValueError(f'{where}: anchor must have exactly one of "word" or "section"')
        if 'word' in anchor and anchor['word'] in tag_words:
            # 0.8.15: the id was a [tag] token before tags became sections — the anchor means
            # the start of that tag's section (AI-owned files are never rewritten by the app)
            section = tag_words[anchor['word']]
            element = f'card-{section}'
        elif 'word' in anchor:
            if anchor['word'] not in word_section:
                raise ValueError(f'{where}: unknown word id {anchor["word"]!r}')
            section, element = word_section[anchor['word']], f'el-{anchor["word"]}'
        else:
            # 0.8.15: before [lyric tags] became sections, a heading-less transcript had ONE
            # section 'default' (= the whole transcript). Anchors to it live in AI-owned files the
            # app never rewrites — so the name stays valid and covers every scene.
            legacy_all = anchor['section'] == 'default' and 'default' not in sections
            if anchor['section'] not in sections and not legacy_all:
                raise ValueError(f'{where}: unknown section {anchor["section"]!r}')
            section, element = anchor['section'], f'card-{anchor["section"]}'
        layer = g.get('layer', 'above')
        if layer not in LAYERS:
            raise ValueError(f'{where}: layer must be one of {list(LAYERS)}, got {layer!r}')
        # Task 15b (D4): optional per-graphic SFX cue list, validated here; timed in audio_mux
        sfx = g.get('sfx', [])
        if isinstance(sfx, dict):
            sfx = [sfx]  # a single object normalises to a one-item list
        if not isinstance(sfx, list):
            raise TypeError(f'{where}: sfx must be a list of cue objects')
        licences = _licence_files(project_dir)
        cues = []
        for ci, cue in enumerate(sfx):
            cwhere = f'{where} sfx cue {ci}'
            if not isinstance(cue, dict):
                raise TypeError(f'{cwhere}: cue must be an object')
            cf = cue.get('file')
            if not isinstance(cf, str) or os.path.isabs(cf) or '..' in cf.split('/'):
                raise ValueError(f'{cwhere}: file must be a relative path inside {DIR}/')
            if not cf.endswith(('.wav', '.aif', '.aiff', '.flac', '.mp3', '.m4a')):
                raise ValueError(f'{cwhere}: file {cf!r} must be .wav .aif .aiff .flac .mp3 .m4a')
            if not os.path.isfile(os.path.join(project_dir, DIR, cf)):
                raise ValueError(f'{cwhere}: file {cf!r} not found in {DIR}/')
            if cf not in licences:
                raise ValueError(f'{cwhere}: {cf!r} has no line in {DIR}/sfx/LICENSES.md '
                                 f'(<file> — <source/author> — <licence>)')
            off = cue.get('offset', 0.0)
            if not isinstance(off, (int, float)) or isinstance(off, bool) or not -5 <= off <= 30:
                raise ValueError(f'{cwhere}: offset must be -5..30 seconds, got {off!r}')
            gd = cue.get('gain_db', 0.0)
            if not isinstance(gd, (int, float)) or isinstance(gd, bool) or not -60 <= gd <= 12:
                raise ValueError(f'{cwhere}: gain_db must be -60..12, got {gd!r}')
            cue_at = cue.get('at')
            if cue_at is not None and (not isinstance(cue_at, str) or cue_at not in word_section):
                raise ValueError(f'{cwhere}: "at" must be a known word id, got {cue_at!r}')
            norm = {'file': cf, 'offset': float(off), 'gain_db': float(gd)}
            if cue_at is not None:
                norm['at'] = cue_at
            cues.append(norm)
        entry = {'id': gid, 'section': section, 'element': element,
                 'anchor': anchor, 'layer': layer, 'sfx': cues,
                 'all_sections': 'section' in anchor and anchor['section'] == 'default'
                                 and 'default' not in sections}
        if fname is not None:
            entry['file'] = fname
        else:
            entry['shapes'] = norm_shapes
        out.append(entry)
    return out


def load_text_picks(project_dir, words):
    """part 2 Task 6: the AI's text picks from the manifest's optional sibling key
      "text": {"keywords": ["w12", ...], "takeover": [{"from": "w88", "to": "w101"}]}
    -> {'keywords': set of ids, 'takeover': [(from_id, to_id), ...]} (both empty when absent).
    `words` = transcript model words, in transcript order. Overlapping spans are accepted."""
    out = {'keywords': set(), 'takeover': []}
    path = os.path.join(project_dir, MANIFEST)
    if not os.path.isfile(path):
        return out
    with open(path) as f:
        try:
            m = json.load(f)
        except json.JSONDecodeError as e:
            raise ValueError(f'{MANIFEST}: not valid JSON ({e})') from e
    t = m.get('text') if isinstance(m, dict) else None
    if t is None:
        return out
    if not isinstance(t, dict):
        raise ValueError(f'{MANIFEST} text: want {{"keywords": [...], "takeover": [...]}}')
    order = {w['id']: i for i, w in enumerate(words)}
    kw = t.get('keywords', [])
    if not isinstance(kw, list):
        raise ValueError(f'{MANIFEST} text.keywords: want a list of word ids')
    for wid in kw:
        if not isinstance(wid, str):   # a {"from","to"} span belongs in takeover, not here
            raise ValueError(f'{MANIFEST} text.keywords: want word id strings, got {wid!r}')
        if wid not in order:
            raise ValueError(f'{MANIFEST} text.keywords: unknown word id {wid!r}')
    out['keywords'] = set(kw)
    spans = t.get('takeover', [])
    if not isinstance(spans, list):
        raise ValueError(f'{MANIFEST} text.takeover: want a list of {{"from", "to"}} spans')
    for i, s in enumerate(spans):
        where = f'{MANIFEST} text.takeover[{i}]'
        if not isinstance(s, dict) or set(s) != {'from', 'to'}:
            raise ValueError(f'{where}: want {{"from": <word id>, "to": <word id>}}')
        for k in ('from', 'to'):
            if s[k] not in order:
                raise ValueError(f'{where}.{k}: unknown word id {s[k]!r}')
        if order[s['from']] > order[s['to']]:
            raise ValueError(f'{where}: "from" {s["from"]!r} comes after "to" {s["to"]!r} in the transcript')
        out['takeover'].append((s['from'], s['to']))
    return out


SFX_EXTS = ('.wav', '.aif', '.aiff', '.flac', '.mp3', '.m4a')


IMAGE_EXTS = ('.png', '.jpg', '.jpeg', '.webp', '.svg')


def _licence_names(path):
    """File names listed in a '<file> — <source> — <licence>' list (one per line, # comments)."""
    if not os.path.isfile(path):
        return set()
    out = set()
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#'):
                out.add(line.split('—')[0].strip())
    return out


def _licence_files(project_dir):
    """File names listed in ai_graphics/sfx/LICENSES.md."""
    return _licence_names(os.path.join(project_dir, DIR, 'sfx', 'LICENSES.md'))


def image_licence_problems(project_dir):
    """0.13 Task 5 (D12/D20): every ai_graphics/images/*.{png,jpg,jpeg,webp,svg} needs a line in
    ai_graphics/images/LICENSES.md ('<file> — <source/author> — <licence>'). Returns problem
    strings for --check-graphics (exit 1); never raises."""
    idir = os.path.join(project_dir, DIR, 'images')
    if not os.path.isdir(idir):
        return []
    have = _licence_names(os.path.join(idir, 'LICENSES.md'))
    return [f'images/{f} has no line in ai_graphics/images/LICENSES.md '
            f'(<file> — <source/author> — <licence>)'
            for f in sorted(os.listdir(idir)) if f.endswith(IMAGE_EXTS) and f not in have]


def cue_absolute_time(cue, anchor, times, scenes=None, section=None):
    """0.13 Task 6: a cue's absolute time. A cue's own "at" word start + offset wins (a retimed
    word carries its cue); without it the graphic's anchor (word or section start) + offset,
    exactly as before. `times` = timing words {id: {"start", ...}}; `scenes` =
    {name: scene dict} from src/scenes.json for page/chapter/topic anchors."""
    at = cue.get('at')
    if at is not None:
        if at not in times:
            raise ValueError(f'sfx cue "at" {at!r} is not a timed word')
        t0 = times[at]['start']
    elif 'word' in anchor and anchor['word'] in times:
        t0 = times[anchor['word']]['start']
    elif scenes and section in scenes:
        t0 = scenes[section]['start']
    else:
        t0 = 0.0
    return t0 + float(cue.get('offset', 0.0))
