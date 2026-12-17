"""playbook.py — render the menu-owned MOTION_GRAPHICS_PLAYBOOK.md into a project with live
facts (Task 22). Regenerated on every visit to the step and every Save inputs — hand edits are
overwritten on purpose."""
import os

from . import project as project_mod
from .util import load_json, read_text

TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates',
                        'motion_graphics_playbook.md')
OUT_NAME = 'MOTION_GRAPHICS_PLAYBOOK.md'


def _decisions_sections(p, chapter_names):
    """part 2 Task 7: (decisions_made, ask_only) for section 0 — the app's answers, and the
    skipped questions with the same option sets the wizard offers."""
    from . import decisions
    dec = p.get('decisions', {})
    made, ask = [], []
    skipped = set(decisions.skipped(p))
    for q in decisions.questions():
        if q.id in decisions.LEGACY_IDS:   # 0.10.0 Task 6: never ask or list legacy ids
            continue
        opts = q.options or tuple((c, c) for c in chapter_names)
        labels = {**decisions.LEGACY_LABELS.get(q.id, {}), **dict(opts)}
        if q.id in dec:
            v = dec[q.id]
            if isinstance(v, dict):
                made.append(f'- {q.title} — the user\'s own brief: "{v["other"]}"')
            elif isinstance(v, list):
                made.append(f'- {q.title} — {", ".join(v)}')
            elif q.multi:                       # legacy chapters given as free text
                made.append(f'- {q.title} — the user\'s own brief: "{v}"')
            else:
                line = f'- {q.title} — {labels.get(v, v)}'
                if q.id == 'style' and v in decisions.STYLE_SKILL_HINTS:
                    line += f' (skill hint: {decisions.STYLE_SKILL_HINTS[v]})'
                made.append(line)
        elif q.id in skipped:
            pick = 'pick any' if q.multi else 'pick one'
            if q.id == 'style':
                opt_txt = ' / '.join(f'{lbl} — {decisions.STYLE_SKILL_HINTS.get(pid, "built-ins")}'
                                     for pid, lbl in opts)
            else:
                opt_txt = ' / '.join(lbl for _id, lbl in opts)
            ask.append(f'- {q.title} (`{q.id}`, {pick}): ' + opt_txt + ' / something else')
    return ('\n'.join(made + decisions.defaulted_lines(p))
            or '(none yet — every question below is open)',
            '\n'.join(ask) or 'Nothing skipped — summarise the plan and ask for a go.')


_KEYWORDS_HOW = ('- Key words: add `"keywords": ["w12", ...]` (word ids from the scene table) to the '
                 'manifest\'s `"text"` key. A page then shows ONLY its key words; a page without one '
                 'shows no text (check-graphics names it). Pick the words that carry the meaning.')
_TAKEOVER_HOW = ('- Takeovers: add `"takeover": [{"from": "w88", "to": "w101"}]` to the manifest\'s '
                 '`"text"` key. The page\'s text is hidden from the first word\'s start to the last '
                 'word\'s end while your graphic carries the moment — use it for a chart, a big number '
                 'or a full-frame illustration, not for ordinary lines. Keep a span inside the scene it '
                 'belongs to; one that crosses pages hides the text on each page for the overlap.')


def _text_mode_section(p):
    """part 2 Task 7: section 10, rendered from decisions.text_mode (the Task 6 "text" key)."""
    v = p.get('decisions', {}).get('text_mode')
    shape = ('Shape: `"text": {...}` next to `"graphics"` in `ai_graphics/manifest.json`; word ids '
             'only, never seconds. `--check-graphics` validates the ids and warns when the mode '
             'has no picks yet (then full text renders).')
    if v == 'full':
        return ('Text mode: full text — every word renders. Write no "text" key; keep your graphics '
                'inside the keep-out zones so they never cover the text.')
    if v == 'keywords':
        return f'Text mode: key words only.\n{_KEYWORDS_HOW}\n{shape}'
    if v == 'takeover':
        return f'Text mode: full text with takeovers.\n{_TAKEOVER_HOW}\n{shape}'
    if v == 'keywords-takeover':
        return f'Text mode: key words plus takeovers.\n{_KEYWORDS_HOW}\n{_TAKEOVER_HOW}\n{shape}'
    lead = (f'Text mode: the user\'s own brief: "{v["other"]}" — map it onto the modes below.'
            if isinstance(v, dict) else
            'Text mode was skipped — ask it (section 0). Full text needs no "text" key; otherwise:')
    return f'{lead}\n{_KEYWORDS_HOW}\n{_TAKEOVER_HOW}\n{shape}'


_LOOKUP_HOW = ('search the web for popular 2D/3D motion-design skills/plugins, prefer high GitHub '
               'star counts, suggest 3–5 with stars and a one-line why, and install only what the '
               'user picks; save a memory in your own memory system if you have one. When the user '
               'names an earlier project\'s look, read that project\'s ai_graphics/skills.json and '
               'manifest.json (read-only).')


def _skills_section(p, known_skills):
    """0.10.0 Task 7, section 12 body: known skills from earlier projects + the two-consented
    look-up. The legacy 'skills' decision is ignored — the look-up always needs both consents."""
    lines = ['Skills used in earlier projects:', known_skills, '']
    lines.append('The skills look-up needs TWO consents:')
    lines.append('(a) Ask once: "May I look up skills that would suit this project?"')
    lines.append('(b) For each find, ask: "I found <skill> (<stars> ★). It needs <dependency>, '
                 'about <N> MB. Use it?" Nothing is installed without a yes to (b).')
    lines.append('Research: ' + _LOOKUP_HOW)
    lines.append('Compatibility: a skill or library is only proposed when it can run inside a '
                 'hyperframes page under section 7 (the seeked timeline, no requestAnimationFrame/'
                 'timers/unseeded random). Remotion and Motion Canvas are whole renderers of their '
                 'own — use them as technique references unless you can show they fit.')
    lines.append('Record every skill you install in `ai_graphics/skills.json` '
                 '([{"name", "source", "stars", "installed_via", "used_for"}]) — the app merges it '
                 'into the projects-wide skills-used.json on the next playbook write.')
    return '\n'.join(lines)


def write_playbook(project_dir):
    """Render the playbook into <project>/MOTION_GRAPHICS_PLAYBOOK.md; returns the path."""
    p = project_mod.load(project_dir)
    W, H = p['resolution']
    fps = p['fps']
    from .scheme import derive_palette, resolve_variant
    palette = derive_palette(resolve_variant(project_dir, p['variants'][0] if p['variants'] else 'default'))
    palette_table = '\n'.join(f'- `{k}`: `{v}`' for k, v in sorted(palette.items()))
    from . import fonts as fonts_mod
    try:
        roles = fonts_mod.resolve_role_map(project_dir, p.get('fonts', {}))
        fonts_table = '\n'.join(f'- `{role}`: {r["family"]} {r["weight"]}'
                                for role, r in roles.items())
    except Exception:
        fonts_table = '(font gate failed — save valid fonts in step 2 first)'
    scenes = []
    sp = os.path.join(project_dir, 'src', 'scenes.json')
    if os.path.isfile(sp):
        scenes = load_json(sp)
    tr_path = os.path.join(project_dir, 'transcript_model.json')
    words = load_json(tr_path)['words'] if os.path.isfile(tr_path) else []
    rows = []
    by_id = {w['id']: i for i, w in enumerate(words)}
    for s in scenes:
        if s.get('words') and s['words'][0] in by_id and s['words'][1] in by_id:
            # 0.8.3 (D1'): a paginated page — match words by the entry's [first, last] range
            i0, i1 = by_id[s['words'][0]], by_id[s['words'][1]]
            ws = words[i0:i1 + 1]
        else:
            # single-page scene, or a stale scenes.json whose word ids no longer exist
            ws = [w for w in words if w.get('section') == s['name']]
        first = ws[0]['id'] if ws else '-'
        last = ws[-1]['id'] if ws else '-'
        ch = s.get('chapter')
        root = s.get('root')
        label = (f"page `{s['name']}` of chapter `{ch}`" if ch and ch != s['name']
                 else f"section `{s['name']}`")
        if root and root != ch:
            label += f" (transcript chapter `{root}`)"
        rows.append(f"- `{s['file']}` — {label}: {s['start']:.2f}s–{s['end']:.2f}s "
                    f"({s['end'] - s['start']:.2f}s), first word `{first}`, last `{last}`")
    scene_table = '\n'.join(rows) or '(no scenes yet — save timings in step 3 first)'
    zones = project_mod.active_zones(p)
    by_scene = {}
    for z in zones:
        by_scene.setdefault(z['section'], []).append(z['rect'])
    zones_table = '\n'.join(f'- `{sec}`: {rects}' for sec, rects in by_scene.items()) or '(none)'
    try:
        from . import ai_layer
        entries = ai_layer.load_manifest(project_dir, words)
        manifest_entries = '\n'.join(f'- `{g["id"]}`: `{g["file"]}`, anchor {g["anchor"]}, '
                                     f'layer {g["layer"]}, sfx {len(g.get("sfx", []))} cue(s)'
                                     for g in entries) or '(none yet)'
    except Exception as e:
        manifest_entries = f'(manifest invalid: {e})'
    example_words = [w['id'] for w in words if w.get('section') == scenes[0]['name']] if scenes else []
    example_word = example_words[0] if example_words else (words[0]['id'] if words else 'w0')
    example_section = scenes[0]['name'] if scenes else 'Intro'
    chapter_names = (load_json(tr_path).get('sections', []) if os.path.isfile(tr_path) else [])
    decisions_made, ask_only = _decisions_sections(p, [s['name'] for s in chapter_names])
    from . import config, skills_registry
    root = config.projects_root()
    known = skills_registry.rebuild(root) if root else {}
    known_skills = ('\n'.join(f'- `{name}` (source: {e["source"]}) — used in: '
                              + ', '.join(f'`{q["project"]}`' for q in e.get('projects', []))
                              for name, e in sorted(known.items()))
                    or '(none yet — the first project to use a skill starts the list)')
    text = read_text(TEMPLATE)
    for key, val in {
        'project_name': p['name'], 'width': W, 'height': H, 'fps': fps, 'aspect': p['aspect'],
        'palette_table': palette_table, 'fonts_table': fonts_table, 'scene_table': scene_table,
        'zones_table': zones_table, 'project_dir': project_dir,
        'manifest_entries': manifest_entries, 'example_word': example_word,
        'example_section': example_section,
        'decisions_made': decisions_made, 'ask_only': ask_only,
        'text_mode_section': _text_mode_section(p),
        'skills_section': _skills_section(p, known_skills),
    }.items():
        text = text.replace('{' + key + '}', str(val))
    out = os.path.join(project_dir, OUT_NAME)
    with open(out, 'w') as f:
        f.write(text)
    return out
