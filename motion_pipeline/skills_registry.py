"""skills_registry.py — per-project ai_graphics/skills.json and the projects-wide
skills-used.json, rebuilt on every playbook write (part 2 Task 8). The app owns the global
file; the AI writes only inside ai_graphics/."""
import json
import os
import sys

from .util import load_json

SKILLS_FILE = os.path.join('ai_graphics', 'skills.json')
GLOBAL_FILE = 'skills-used.json'


def load_project_skills(project_dir):
    """ai_graphics/skills.json: a list of objects with string "name" and "source" (stars,
    installed_via, used_for optional). Absent -> []; malformed -> ValueError naming the file."""
    path = os.path.join(project_dir, SKILLS_FILE)
    if not os.path.isfile(path):
        return []
    try:
        data = load_json(path)
    except (ValueError, OSError) as e:
        raise ValueError(f'{SKILLS_FILE}: unreadable: {e}')
    ok = (isinstance(data, list)
          and all(isinstance(s, dict) and isinstance(s.get('name'), str)
                  and isinstance(s.get('source'), str) for s in data))
    if not ok:
        raise ValueError(f'{SKILLS_FILE}: want a list of objects with string "name" and "source"')
    return data


def rebuild(projects_root):
    """Rebuild <projects_root>/skills-used.json from every project's ai_graphics/skills.json and
    return it. Each CURRENT project's entries come from its skills.json; entries of projects no
    longer on disk are KEPT (the list outlives a deleted project). A malformed skills.json is
    skipped with a warning, never fatal. Atomic write (.tmp + os.replace)."""
    path = os.path.join(projects_root, GLOBAL_FILE)
    old = {}
    if os.path.isfile(path):
        try:
            d = load_json(path)
            old = d if isinstance(d, dict) else {}
        except (ValueError, OSError):
            old = {}
    out = {}

    def add(name, source, proj, used_for):
        e = out.setdefault(name, {'source': source, 'projects': []})
        e['projects'] = [q for q in e['projects'] if q.get('project') != proj]
        e['projects'].append({'project': proj, 'used_for': used_for})

    def on_disk(proj):
        return os.path.isdir(os.path.join(projects_root, proj))

    for name, e in old.items():                        # keep deleted projects' entries
        if not isinstance(e, dict):
            continue
        for q in e.get('projects', []):
            if isinstance(q, dict) and q.get('project') and not on_disk(q['project']):
                add(name, e.get('source', ''), q['project'], q.get('used_for', ''))
    if os.path.isdir(projects_root):
        for entry in sorted(os.listdir(projects_root)):
            pd = os.path.join(projects_root, entry)
            if not os.path.isdir(pd) or not os.path.isfile(os.path.join(pd, 'project.json')):
                continue
            try:
                for s in load_project_skills(pd):
                    add(s['name'], s['source'], entry, s.get('used_for', ''))
            except ValueError as e:
                print(f'skills-used rebuild: skipping {entry}: {e}', file=sys.stderr)
    for e in out.values():
        e['projects'].sort(key=lambda q: q['project'])
    text = json.dumps(out, indent=2) + '\n'
    try:   # 0.9.1: runs on every playbook write — leave an unchanged file alone (backup/Finder noise)
        with open(path, encoding='utf-8') as f:
            if f.read() == text:
                return out
    except OSError:
        pass
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(text)
    os.replace(tmp, path)
    return out
