"""transcript.py — plain-text transcript with sections (= chapters, D1') and key-word markup.

Markup (decide-question 1, user-approved default): `# Section name` lines start a section —
under decision D1' a section IS a chapter (pages are derived at generate time, 6c),
blank lines separate paragraphs, `*word*` marks emphasis (key words). Output model (pinned):
  {"sections": [{"name": str, "char_start": int}],
   "words": [{"id": "w<index>", "text": str, "section": str, "emphasized": bool}]}
Word ids are index-based and stable across re-parse as long as the word sequence is unchanged
(a section rename never moves them). serialize() reproduces the exact markup (round-trip).
Malformed markup (`*unclosed`, `*` alone) raises naming the line number — never silently dropped.
"""
import re

SECTION_RE = re.compile(r'^#\s+(.+?)\s*$')
# 0.8.15: a WHOLE-LINE `[Chorus]` tag (lyrics-site format) is structure, not a sung word — it
# starts a section like `# Chorus`; repeats are numbered (Chorus, Chorus 2, …) instead of refused
TAG_RE = re.compile(r'^\s*\[([^\[\]\n]+)\]\s*$')
WORD_RE = re.compile(r'\*([^*\n]+)\*|([^\s*]+)')


def parse(text):
    if not text.strip():
        raise ValueError('transcript is empty')
    sections = []
    words = []
    section = 'default'
    pos = 0
    first_heading_line = None
    seen = {}
    nid = 0   # word id counter — NOT len(words): see the tag branch
    tag_words = {}
    for lineno, line in enumerate(text.splitlines(), 1):
        m = SECTION_RE.match(line)
        if m:
            section = m.group(1)
            if first_heading_line is None:
                first_heading_line = lineno
            if section in seen:  # Task 12: duplicate section names are refused, named
                raise ValueError(f'duplicate section name "{section}" on line {lineno} '
                                 f'(first on line {seen[section]})')
            seen[section] = lineno
            sections.append({'name': section, 'char_start': pos, 'line': lineno})
            pos += len(line) + 1
            continue
        t = TAG_RE.match(line)
        if t:
            section, n = t.group(1).strip(), 2
            while section in seen:
                section = f'{t.group(1).strip()} {n}'
                n += 1
            if first_heading_line is None:
                first_heading_line = lineno
            seen[section] = lineno
            sections.append({'name': section, 'char_start': pos, 'line': lineno, 'raw': line})
            # the tag's tokens were words before 0.8.15: keep consuming their ids, so every
            # later word keeps its id and AI-owned anchors (manifest word ids) never move
            for k in range(len(WORD_RE.findall(line))):
                tag_words[f'w{nid + k}'] = section   # an anchor on a former tag token = this section
            nid += len(WORD_RE.findall(line))
            pos += len(line) + 1
            continue
        for wm in WORD_RE.finditer(line):
            if wm.group(1) is not None:
                words.append({'id': f'w{nid}', 'text': wm.group(1),
                              'section': section, 'emphasized': True, 'line': lineno})
            else:
                words.append({'id': f'w{nid}', 'text': wm.group(2),
                              'section': section, 'emphasized': False, 'line': lineno})
            nid += 1
        pos += len(line) + 1
    # malformed markup check: any leftover '*' that is not part of a *word* pair
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = SECTION_RE.sub('', line)
        if '*' in WORD_RE.sub('', stripped):
            raise ValueError(f'malformed emphasis markup on line {lineno}: {line!r}')
    # Task 12: words before the first heading go into an 'Intro' section inserted first
    if first_heading_line is not None:
        pre = [w for w in words if w['line'] < first_heading_line]
        if pre:
            for w in pre:
                w['section'] = 'Intro'
            sections.insert(0, {'name': 'Intro', 'char_start': 0, 'line': pre[0]['line']})
    if not sections:
        sections.append({'name': 'default', 'char_start': 0})
    if not words:
        raise ValueError('transcript has no words')
    model: dict = {'sections': sections, 'words': words}
    if tag_words:
        model['tag_words'] = tag_words   # only when present: tag-free models stay byte-identical
    return model


def serialize(model):
    """Reproduce the markup byte-equal: `# name` section headers, original line breaks kept
    (each word carries its source line), `*...*` around emphasized words."""
    out = []
    cur_section = None
    cur_line = None
    sec_lines = {s['name']: s.get('line', 0) for s in model['sections']}
    sec_raw = {s['name']: s['raw'] for s in model['sections'] if 'raw' in s}   # `[Chorus]` as written
    for w in model['words']:
        if w['section'] != cur_section:
            cur_section = w['section']
            sec_line = sec_lines.get(cur_section, 0)
            if cur_line is not None:
                for _ in range(max(sec_line - cur_line - 1, 0)):
                    out.append('')
            out.append(sec_raw.get(cur_section, f'# {cur_section}'))
            cur_line = sec_line
        gap = w.get('line', 0) - cur_line
        for _ in range(max(gap, 0)):
            out.append('')
        cur_line = w.get('line', 0)
        text = f"*{w['text']}*" if w['emphasized'] else w['text']
        if out[-1] == '':
            out[-1] = text
        else:
            out[-1] = out[-1] + ' ' + text
    return '\n'.join(out) + '\n'


def load(path):
    """Any supported format (Task 15 / B4): load() = parse(to_markup(path)). The source
    file is never written; the freshness fingerprint keeps hashing its raw bytes."""
    from .transcript_formats import to_markup
    return parse(to_markup(path))


def save(path, model):
    with open(path, 'w') as f:
        f.write(serialize(model))


def rename_section(model, old, new):
    """Rename a section in the model (ids and words untouched)."""
    for s in model['sections']:
        if s['name'] == old:
            s['name'] = new
    for w in model['words']:
        if w['section'] == old:
            w['section'] = new
    return model
