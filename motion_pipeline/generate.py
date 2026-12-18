"""generate.py — deterministic kinetic-typography generator (Task 8, design G6).

Consumes a project dir: project.json, scheme.json (per variant), timing.json (Task 7),
transcript model, font role map (Task 3), zones. Writes ONLY under src/ (never
ai_graphics/): one HTML page per section with GSAP masked slide-up reveals on word
onsets, dimming of the spoken line as the next lands, emphasis words in a heavier
weight, and a unit-heading card per section. Layout is computed HERE in Python
(line breaking + DE/EN hyphenation, font sizes per aspect, boxes), emitted as
absolutely-positioned DOM. All times anchor to word ids / section names (data
attributes + embedded timing JSON keyed by id) — a re-take only changes times.
Also writes src/element_ids.json (stable published ids for the AI layer).
"""
import html
import itertools
import json
import os

from . import paginate
from .util import load_json, read_text

ASPECT_FONT_SCALE = {'16:9': 1.0, '9:16': 0.62, '1:1': 0.72, '4:5': 0.68}
VOWELS = 'aeiouyäöü'


def _syllable_points(word):
    """Vowel-group boundaries (for hyphenation). German umlauts included."""
    pts = []
    prev_v = False
    for i, ch in enumerate(word.lower()):
        v = ch in VOWELS
        if v and not prev_v and i > 0:
            pts.append(i)
        prev_v = v
    return pts


def hyphenate(word, max_chars):
    """Split a long word with '-' at syllable boundaries (DE/EN) until every piece fits
    max_chars — 0.8.16: it split ONCE, so a remainder longer than a line overflowed the frame."""
    if len(word) <= max_chars or max_chars <= 1:   # <= 1: no room for a char + '-' (would recurse forever)
        return [word]
    pts = _syllable_points(word)
    pts = [p for p in pts if p <= max_chars - 1]  # leave room for the '-'
    p = pts[-1] if pts else max_chars - 1
    return [word[:p] + '-'] + hyphenate(word[p:], max_chars)


def layout_lines(words, max_chars_per_line, font_px, char_w=0.52, measure=None):
    """Greedy line breaking with hyphenation. Returns list of lines; each line is a list
    of (word, emphasized). With `measure` (text -> em width of the project's real fonts,
    0.8.16) pieces and the joining space are costed by their REAL width, not len x 0.52."""
    lines = []
    cur = []
    cur_w = 0
    max_w = max_chars_per_line * font_px * char_w
    gap = measure(' ') * font_px if measure else font_px * char_w * 0.3
    for w in words:
        text = w['text']
        budget = max_chars_per_line
        if measure and text:
            # piece budget in THIS word's real chars: a wide font fits fewer chars per line
            budget = max(2, int(max_w / (measure(text) / len(text) * font_px)))
        pieces = hyphenate(text, min(max_chars_per_line, budget))
        for k, piece in enumerate(pieces):
            pw = measure(piece) * font_px if measure else len(piece) * font_px * char_w
            if cur and cur_w + pw > max_w:
                lines.append(cur)
                cur = []
                cur_w = 0
            cur.append((w, piece, k))  # Task 12: k = piece index within the word
            cur_w += pw + gap
    if cur:
        lines.append(cur)
    return lines


def _rects_intersect(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and ax + aw > bx and ay < by + bh and ay + ah > by


SAFE_MARGIN = 0.05   # 0.8.16 (user): text keeps 5% of W / of H clear of every frame edge


def safe_rect(W, H):
    """(x, y, w, h) of the area text must stay inside: SAFE_MARGIN off each edge."""
    mx, my = round(W * SAFE_MARGIN), round(H * SAFE_MARGIN)
    return mx, my, W - 2 * mx, H - 2 * my


def _line_w(ln, font_px, measure=None):
    """Width of one layout line as the page renders it: spans joined by one space."""
    if measure:
        return (sum(measure(p) for _, p, _ in ln) + measure(' ') * max(0, len(ln) - 1)) * font_px
    # estimate: the same costing layout_lines uses (a joining space = 0.3 char), so the box never
    # rejects a line the layout accepted
    return (len(''.join(p for _, p, _ in ln)) + 0.3 * max(0, len(ln) - 1)) * font_px * 0.52


def _block_box(lines, W, font_px, line_h, measure=None):
    block_w = max((_line_w(ln, font_px, measure) for ln in lines), default=font_px * 0.52)
    return int(W * 0.08), int(block_w), len(lines) * line_h


def project_roles(project_path, pj):
    """The role map generate embeds: the bundled-Montserrat fallback (ABSOLUTE package paths —
    the bare map's refs only work when CWD is the repo root, 0.8.1 crash fix) or the font gate."""
    from .fonts import font_gate, resolve_role_map
    if not (pj.get('fonts') or {}):
        return resolve_role_map(project_path, {'family': 'Montserrat'})
    return font_gate(project_path, pj)


def text_measurer(roles, faces_for=('body', 'emphasis')):
    """text -> width in em, the max over the faces generate embeds for `faces_for` (body text
    may be emphasised; cards use the headline face); None when no face can be opened, so
    callers keep the 0.52 estimate."""
    from PIL import ImageFont
    faces = []
    for role in faces_for:
        r = roles.get(role)
        try:
            faces.append(ImageFont.truetype(r['file'], 100, index=r.get('index', 0)))
        except (OSError, TypeError, KeyError, ValueError):
            continue
    if not faces:
        return None
    cache = {}

    def measure(text):
        if text not in cache:
            cache[text] = max(f.getlength(text) for f in faces) / 100
        return cache[text]
    return measure


def _block_y(lines, W, H, font_px, line_h, zones, bleed=False, measure=None):
    """First candidate y whose block is clear of the zones AND (unless the style bleeds) wholly
    inside safe_rect; None when there is none. 0.8.16: the old check only compared the block's
    HEIGHT with 0.9*H and then placed it at 0.55*H, so a tall block ran off the frame bottom."""
    x, block_w, block_h = _block_box(lines, W, font_px, line_h, measure)
    sx, sy, sw, sh = safe_rect(W, H)
    candidates = [int(H * 0.55), int(H * 0.30), int(H * 0.70), int(H * 0.15)]
    if not bleed:
        candidates += [sy, sy + sh - block_h]   # safe top, bottom-aligned: tall blocks still fit
    for y in candidates:
        if bleed:
            if block_h > 0.9 * H:
                return None
        elif not (x >= sx and y >= sy and x + block_w <= sx + sw and y + block_h <= sy + sh):
            continue
        if not any(_rects_intersect((x, y, block_w, block_h), z['rect']) for z in zones):
            return y
    return None


def section_slug(name: str, taken: set) -> str:
    """NFKD-fold to ASCII, lowercase, [^a-z0-9]+ -> '-', trimmed; empty -> 'section';
    collisions get -2, -3. (Task 12)"""
    import re as _re
    import unicodedata
    s = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode().lower()
    s = _re.sub(r'[^a-z0-9]+', '-', s).strip('-') or 'section'
    if s not in taken:
        return s
    i = 2
    while f'{s}-{i}' in taken:
        i += 1
    return f'{s}-{i}'


def page_spans(timing, pages, fps, tail=1.6):
    """[{"index","name","slug","start","end","chapter","words","font_px","paginated"}] over the
    planned pages (0.8.3 pagination, D1'): scene 0 starts at 0.0, scene k at its first timed
    word's start; each scene ends where the next starts; the last ends at the last word's end +
    tail; all frame-aligned (P3). A non-paginated page keeps the chapter's name (D2)."""
    times = {w['id']: w for w in timing['words']}
    abs_end = max((times[w['id']]['end'] for pg in pages for w in pg['words'] if w['id'] in times),
                  default=0.0)
    spans = []
    for pg in pages:
        ws = [w for w in pg['words'] if w['id'] in times]
        if not ws:
            continue
        start = 0.0 if not spans else times[ws[0]['id']]['start']
        spans.append({'index': len(spans), 'name': pg['name'], 'slug': pg['slug'], 'start': start,
                      'chapter': pg['chapter'], 'topic': pg.get('topic', pg['chapter']),
                      'words': pg['words'], 'font_px': pg['font_px'],
                      'paginated': pg['paginated']})
    out = []
    for k, s in enumerate(spans):
        end = spans[k + 1]['start'] if k + 1 < len(spans) else abs_end + tail
        out.append({'index': s['index'], 'name': s['name'], 'slug': s['slug'],
                    'start': round(s['start'] * fps) / fps, 'end': round(end * fps) / fps,
                    'chapter': s['chapter'], 'topic': s['topic'], 'words': s['words'],
                    'font_px': s['font_px'], 'paginated': s['paginated']})
    return out


def fit_lines(style, lines):
    """The lines the frame must hold at once: all of them, or — for a one-at-a-time style whose
    words share one slot — only the widest (0.8.16)."""
    if getattr(style, 'one_at_a_time', False) and lines:
        m = getattr(style, 'measure', None)
        return [max(lines, key=lambda ln: _line_w(ln, 1, m))]
    return lines


def text_block(style, lines, W, H, font_px, line_h, zones):
    """(x, y, w, h) of the planned text block — the ONE placement generate emits and paginate /
    tools/check_zone.py check — or None when it cannot fit. A one-at-a-time style gets a single
    full-safe-width slot (vertically centred when clear of the zones) for its widest word."""
    fl = fit_lines(style, lines)
    m = getattr(style, 'measure', None)   # the project's real font widths, bound by generate
    if not getattr(style, 'one_at_a_time', False):
        y = _block_y(fl, W, H, font_px, line_h, zones, style.bleed, m)
        if y is None:
            return None
        x, bw, bh = _block_box(fl, W, font_px, line_h, m)
        return x, y, bw, bh
    sx, sy, sw, sh = safe_rect(W, H)
    # one word at a time: each word gets its own font size (word_font_px), so the slot only has
    # to fit its HEIGHT — a long word shrinks itself, never the chapter (final review, 0.8.16)
    for y in (sy + (sh - line_h) // 2, int(H * 0.55), int(H * 0.30), int(H * 0.70),
              int(H * 0.15), sy, sy + sh - line_h):
        if sy <= y <= sy + sh - line_h and \
                not any(_rects_intersect((sx, y, sw, line_h), z['rect']) for z in zones):
            return sx, y, sw, line_h
    return None


def word_font_px(ln, font_px, slot_w, measure=None):
    """A one-at-a-time word's own font size: the base size, shrunk only if THIS word is wider
    than the slot."""
    return min(font_px, int(font_px * slot_w / max(1.0, _line_w(ln, font_px, measure))))


def card_font_px(name, W, H, measure=None):
    """The section card's font size: H/8, shrunk so the name's measured width fits the safe
    width (it overflowed at 9:16 — 'Zusammenfassung' was 2416 px in a 1080 px frame)."""
    base = int(H / 8)
    if not measure or not name:
        return base
    return min(base, int(safe_rect(W, H)[2] / max(measure(name), 1e-6)))


def _avoids_zones(lines, W, H, font_px, line_h, zones, bleed=False):
    """True when some candidate y puts the text block inside the safe area (0.8.16) and clear of
    the zones. A style that deliberately bleeds keeps the legacy height-only check."""
    return _block_y(lines, W, H, font_px, line_h, zones, bleed) is not None


KEYWORD_MODES = ('keywords', 'keywords-takeover')
TAKEOVER_MODES = ('takeover', 'keywords-takeover', 'none')


def text_mode(pj):
    """The renderer's mode: decisions.effective_text_mode (0.13.0 D8/D19 — text × density)."""
    from .decisions import effective_text_mode
    return effective_text_mode(pj)


def visible_words(words, mode, picks):
    """part 2 Task 6: the words a page SHOWS — only the key words in a key-words mode with a
    non-empty keyword set, else all of them. generate and tools/check_zone.py both lay out this."""
    if mode in KEYWORD_MODES and picks['keywords']:
        return [w for w in words if w['id'] in picks['keywords']]
    return words


def takeover_js(mode, picks, times, start, end, card_id=None):
    """Positional tl.set lines hiding the page's text lines for each takeover span's overlap with
    this page [start, end) (absolute seconds); overlapping spans union. visibility, not opacity:
    the styles reveal lines/spans by opacity, which a takeover must not overwrite.
    'none' (D19 "No text"): one span over the whole page whatever the picks, plus the page's
    heading card."""
    if mode not in TAKEOVER_MODES:
        return []
    sel = "document.querySelectorAll('.line')"
    if mode == 'none':
        out = [f"tl.set({sel}, {{visibility: 'hidden'}}, 0.000);"]   # never re-shown (no flash at the cut)
        if card_id:
            out.append(f"tl.set(document.getElementById('{card_id}'), {{visibility: 'hidden'}}, 0.000);")
        return out
    spans = sorted((max(times[a]['start'], start) - start, min(times[b]['end'], end) - start)
                   for a, b in picks['takeover']
                   if times[a]['start'] < end and times[b]['end'] > start)
    merged = []
    for h, s in spans:
        if merged and h <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], s)
        else:
            merged.append([h, s])
    return [ln for h, s in merged for ln in (
        f"tl.set({sel}, {{visibility: 'hidden'}}, {h:.3f});",
        f"tl.set({sel}, {{visibility: 'visible'}}, {s:.3f});")]


def generate(project_path, variant='default', max_seconds=None):
    """Generate src/ for one project+variant (the variant's colour overlay applied to the base
    scheme — scheme.resolve_variant). Returns the list of written files."""
    from .scheme import resolve_variant
    from . import ai_layer
    ai_layer.snapshot_ai_graphics(project_path)   # 0.13 A13 (quiet: the TUI calls this in-process)
    pj = load_json(os.path.join(project_path, 'project.json'))
    from . import text_styles
    _style_name = pj.get('text_style', text_styles.DEFAULT)
    if _style_name not in text_styles.STYLES:
        raise ValueError(f"invalid text_style {_style_name!r} — want one of "
                         f"{sorted(text_styles.STYLES)} (key 'text_style')")
    style = text_styles.STYLES[_style_name]
    style_css = style.css
    tween_js = style.tween_js()
    scheme = resolve_variant(project_path, variant)
    timing = load_json(os.path.join(project_path, 'timing.json'))
    tr = load_json(os.path.join(project_path, 'transcript_model.json'))
    W, H = pj['resolution']
    aspect = pj['aspect']
    from . import audio_mux  # Task 22: sfx cue list for the page API
    from .background import background_js
    from .scheme import derive_palette
    palette = derive_palette(scheme)
    bg_js = background_js(palette, W, H)
    if not (pj.get('fonts') or {}):
        # 2026-11-22 user report: a project without a font config must not hard-error at render —
        # fall back to a bundled family with a note; the fonts screen still guides the choice.
        print('note: project.json has no fonts config — using bundled Montserrat '
              '(pick fonts in step 2)', flush=True)
    roles = project_roles(project_path, pj)
    # 0.8.16: plan with the REAL widths of the faces this page embeds (paginate, text_block)
    import dataclasses
    style = dataclasses.replace(style, measure=text_measurer(roles))
    card_measure = text_measurer(roles, ('headline',))   # section cards are set in the headline face
    font_px = int(H / 12 * ASPECT_FONT_SCALE.get(aspect, 1.0))
    from .project import active_zones
    zones = active_zones(pj)
    out_dir = os.path.join(project_path, 'src')
    os.makedirs(out_dir, exist_ok=True)
    # Task 11: embed each role's face into src/fonts/ and alias it mp-<role> (P6)
    import shutil as _sh_fonts

    # lazy: font_index imports Pillow, and tools/check_zone.py imports this module under a
    # plain python3 without Pillow (0.8.3 gate regression when this import sat at the top)
    from . import font_index
    fonts_out = os.path.join(out_dir, 'fonts')
    os.makedirs(fonts_out, exist_ok=True)
    face_css = []
    fonts_js = []
    for role in ('headline', 'label', 'body', 'emphasis'):
        r = roles[role]
        base = os.path.basename(r['file'])
        if font_index.is_collection(r['file']):
            # 0.8.3: @font-face cannot pick a face inside a .ttc — stage the chosen face alone
            stem = os.path.splitext(base)[0]
            ext = font_index.face_extension(r['file'], r.get('index', 0))
            dst_name = f"{role}-{stem}-{r.get('index', 0)}{ext}"
            font_index.extract_face(r['file'], r.get('index', 0), os.path.join(fonts_out, dst_name))
        else:
            dst_name = f'{role}-{base}'
            _sh_fonts.copy(r['file'], os.path.join(fonts_out, dst_name))
        face_css.append(f"@font-face{{font-family:'mp-{role}';src:url('fonts/{dst_name}');"
                        f"font-weight:{r['weight']};font-style:normal}}")
        fonts_js.append({'role': role, 'w': r['weight'], 'file': f'fonts/{dst_name}'})
        r['css_file'] = f'fonts/{dst_name}'
    font_css = '\n'.join(face_css)
    fonts_js_s = json.dumps(fonts_js)
    element_ids = {}
    written = []
    # Task 12 scene model: scenes.json drives the render order; pages are scene_<NN>_<slug>.html
    # with scene-relative timings, a registered paused timeline and dimming.
    # 0.8.3 (D1'/D4): pages are planned per chapter by the SHARED paginate.plan_pages —
    # tools/check_zone.py plans the same pages, so the zone gate sees what the renderer emits.
    times = {w['id']: w for w in timing['words']}
    taken = set()
    all_pages = []
    for sec in tr['sections']:
        ws = [w for w in tr['words'] if w['section'] == sec['name']]
        if not ws:
            continue
        zs_c = [z for z in zones if z['section'] == sec['name']]
        all_pages.extend(paginate.plan_pages(sec['name'], ws, style, W, H, font_px, zs_c,
                                             aspect, taken))
    # 6d (D7): topic chapters only for the single heading-less 'default' chapter with >= 3 pages
    heading_less = len(tr['sections']) == 1 and tr['sections'][0]['name'] == 'default'
    if heading_less:
        def_pages = [pg for pg in all_pages if pg['paginated']]
        if len(def_pages) >= 3:
            for pg, topic in zip(def_pages, paginate.topic_chapters('default', def_pages)):
                pg['topic'] = topic
    scenes = page_spans(timing, all_pages, pj['fps'])
    if max_seconds is not None:  # test_frames mode: cap every scene (render_cli passes 60/fps)
        scenes = [dict(s, end=min(s['end'], s['start'] + max_seconds)) for s in scenes]
    scenes_json = []
    for i, s in enumerate(scenes):
        e = {'index': s['index'], 'name': s['name'], 'slug': s['slug'], 'start': s['start'],
             'end': s['end'], 'file': f"scene_{i:02d}_{s['slug']}.html"}
        if s['paginated']:
            # D1': a paginated chapter's page records its chapter + word-id range;
            # 6d: 'chapter' is the topic chapter (D7), 'root' the transcript chapter
            e['chapter'] = s['topic']
            e['root'] = s['chapter']
            e['words'] = [s['words'][0]['id'], s['words'][-1]['id']]
        scenes_json.append(e)
    with open(os.path.join(out_dir, 'scenes.json'), 'w') as f:
        json.dump(scenes_json, f, indent=2)
        f.write('\n')
    written.append('src/scenes.json')
    # AI-owned layer (ai_layer.py): validated BEFORE anything is written, copied into
    # src/ai_graphics/ (src/ is ours to rebuild; ai_graphics/ itself is only ever read)
    import shutil as _sh

    from . import ai_layer
    # pages are valid anchor names too (D1': validation accepts chapter AND page names)
    ai = ai_layer.load_manifest(project_path, tr['words'],
                                extra_names=[s['name'] for s in scenes]
                                + [s['topic'] for s in scenes] + [s['chapter'] for s in scenes])
    mode = text_mode(pj)
    picks = ai_layer.load_text_picks(project_path, tr['words'])
    ai_out = os.path.join(out_dir, 'ai_graphics')
    _sh.rmtree(ai_out, ignore_errors=True)
    for g in ai:
        if not g.get('file'):
            continue  # declarative shapes entry: nothing to copy
        dst = os.path.join(ai_out, g['file'])
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        _sh.copy2(os.path.join(project_path, ai_layer.DIR, g['file']), dst)
    graphics_html = ''
    for g in pj.get('graphics', []):
        if g == 'globe':
            import shutil
            gdir = os.path.join(os.path.dirname(__file__), 'graphics')
            for f in ('globe.js', 'land-110m.js'):
                shutil.copy(os.path.join(gdir, f), os.path.join(out_dir, f))
            written.extend([f'src/{f}' for f in ('globe.js', 'land-110m.js')])
            R = int(min(W, H) * 0.30)
            graphics_html += (
                '<div id="globe"></div>\n'
                f'<script src="land-110m.js"></script><script src="globe.js"></script>\n'
                f'<script>const G = GLOBE.create({{cx: {int(W * 0.78)}, cy: {int(H * 0.30)}, R: {R}, '
                f"colors: {{ocean0: '{palette['background_light']}', ocean1: '{palette['background_dark']}', "
                f"land: '{palette['particle_colour']}', coast: '{palette['label_tint']}'}}}}); "
                'document.getElementById("globe").appendChild(G.el); '
                'const gt = () => G.draw(tl.time() * 12); gt(); '   # 0.8.14: timeline time, painted now
                'if (window.gsap && gsap.ticker) { gsap.ticker.add(gt); }</script>\n')
    for sp in scenes:
        sec_name = sp['name']
        first_scene = sp is scenes[0]   # 0.9.1 Task 12: the opening scene renders no heading card
        chapter = sp['chapter']
        slug = sp['slug']
        start, end = sp['start'], sp['end']
        words = sp['words']
        rel = {w['id']: {'start': times[w['id']]['start'] - start,
                         'end': times[w['id']]['end'] - start} for w in words}
        vis = visible_words(words, mode, picks)   # key-words mode: the page shows only these
        if style.one_at_a_time:
            # each word hides when the next starts (stable sort: of two words sharing a start the
            # later one in the transcript wins, the earlier gets out <= start and never shows)
            order = sorted((w['id'] for w in vis), key=lambda i: rel[i]['start'])
            for a, b in itertools.pairwise(order):
                rel[a]['out'] = rel[b]['start']
        # D1': a chapter's zones apply to all its pages (topic- and page-named zones too)
        topic = sp['topic']
        zs = [z for z in zones if z['section'] in (chapter, topic, sec_name)]
        # fit: the page's planned font — the legacy shrink-loop result for a single-page
        # chapter (D2 byte-identity), the base font for a paginated page; plan_pages
        # already guaranteed the fit, this is the safety net that keeps the error named
        f_px = sp['font_px']
        lines = style.layout(vis, max(8, int(W * 0.84 / (f_px * 0.52))), f_px,
                             measure=style.measure) if vis else []
        lh = int(f_px * 1.25)
        # a key-words page without a key word renders an empty text block (check-graphics names it)
        tb = text_block(style, lines, W, H, f_px, lh, zs) if lines else (0, 0, 0, 0)
        if tb is None:
            raise ValueError(f'section "{sec_name}" does not fit one frame at {aspect} — '
                             'split it with a # heading or move the zone')
        x, y, block_w, _block_h = tb
        # DOM: one absolutely positioned line per layout line; words html-escaped; hyphenation
        # piece k>0 gets id el-<id>-<k+1>; element_ids maps the word id to the FIRST piece id
        line_html = []
        letter_off = {}
        for li, ln in enumerate(lines):
            spans = []
            for w, piece, k in ln:
                emph = ' class="emph"' if w['emphasized'] else ''
                pid = f'el-{w["id"]}' if k == 0 else f'el-{w["id"]}-{k + 1}'
                element_ids.setdefault(w['id'], pid)
                if style.granularity == 'letter':
                    # letter spans keep data-id = word id (AI anchors stay word-addressed)
                    # plus data-k = letter index within the word
                    off = letter_off.get(w['id'], 0)
                    # one entry per WORD piece: its letters adjacent, the words space-joined below
                    spans.append(''.join(f'<span id="{pid}-L{off + j}" data-id="{w["id"]}" '
                                         f'data-k="{off + j}"{emph}>{html.escape(ch)}</span>'
                                         for j, ch in enumerate(piece)))
                    letter_off[w['id']] = off + len(piece)
                else:
                    spans.append(f'<span id="{pid}" data-id="{w["id"]}"{emph}>{html.escape(piece)}</span>')
            sep = ' '
            if style.one_at_a_time:   # every word in the same centred slot (text_block)
                pos = f'left:{x}px;top:{y}px;width:{block_w}px;text-align:center;'
            else:
                pos = f'left:{x}px;top:{y + li * lh}px;'
            fs = word_font_px(ln, f_px, block_w, style.measure) if style.one_at_a_time else f_px
            line_html.append(f'<div class="line" data-line="{li}" style="{pos}'
                             f'font-size:{fs}px">{sep.join(spans)}</div>')
        card_id = f'card-{slug}'  # ids only from slugs (Task 12) — never the raw section name
        element_ids[sec_name] = card_id
        if sp['paginated']:
            # chapter/topic -> their first page's card (D1')
            element_ids.setdefault(chapter, card_id)
            element_ids.setdefault(topic, card_id)
        tj = json.dumps({w['id']: rel[w['id']] for w in words})  # scene-relative (Task 12)
        duration = end - start
        # D1': chapter/topic-anchored graphics render on every page of the chapter
        mine = [g for g in ai if g.get('all_sections') or g['section'] in (sec_name, chapter, topic)]
        ai_html = ''.join(
            f'<div class="ai-graphic ai-{g["layer"]}" data-ai-id="{g["id"]}" data-anchor="{g["element"]}">'
            + (read_text(os.path.join(project_path, ai_layer.DIR, g['file']))
               if (g.get('file') or '').endswith('.html') else '')
            + '</div>\n'
            for g in mine if (g.get('file') or '').endswith('.html') or 'shapes' in g)
        ai_js = ''.join(
            (f'<script src="ai_graphics/{g["file"]}" data-ai-id="{g["id"]}" '
             f'data-anchor="{g["element"]}"></script>\n')
            if (g.get('file') or '').endswith('.js') else
            (f'<script data-ai-id="{g["id"]}" data-anchor="{g["element"]}">\n'
             # 0.8.5 (L0): the page's own tweens are positional now, so no arming wrapper —
             # run the shapes directly; MP and the timeline are defined above
             f'MP.runShapes({json.dumps(g["shapes"])}, '
             f'{{ layer: document.querySelector(\'[data-ai-id="{g["id"]}"]\'), '
             f'sceneName: {sec_name!r} }});\n'
             f'</script>\n')
            for g in mine if (g.get('file') or '').endswith('.js') or 'shapes' in g)
        layers = sorted({g['layer'] for g in mine
                         if (g.get('file') or '').endswith('.html') or 'shapes' in g})
        ai_css = ('.ai-graphic{position:absolute;inset:0;pointer-events:none}\n' if layers else '') + \
            ''.join(f".ai-{lyr}{{z-index:{1 if lyr == 'below' else 3}}}\n" for lyr in layers)
        ai_anchors = json.dumps({g['id']: {'element': g['element'], 'layer': g['layer'],
                                           **({'start': rel[g['anchor']['word']]['start']}
                                              if 'word' in g['anchor']
                                              and g['anchor']['word'] in rel else {})}
                                for g in mine})
        # Task 22 page-API data (scene-relative). D1': SECTIONS maps page names AND chapter
        # names (a chapter/topic resolves to its FIRST page's start)
        smap = {}
        for s2 in scenes_json:
            smap[s2['name']] = round(s2['start'] - start, 3)
            for key in ('chapter', 'root'):
                ch = s2.get(key)
                if ch is not None and ch not in smap:
                    smap[ch] = round(s2['start'] - start, 3)
        sections_js = json.dumps(smap)
        sec_name_js = sec_name
        palette_js = json.dumps(palette)
        fonts_js2 = json.dumps({r: f'mp-{r}' for r in ('headline', 'label', 'body', 'emphasis')})
        zones_js = json.dumps([[z['rect'][0], z['rect'][1], z['rect'][2], z['rect'][3]] for z in zs])
        sfx_js = json.dumps([{'file': os.path.basename(c['file']), 'time': round(c['time'] - start, 3),
                              'gain_db': c['gain_db'], 'graphic': c['graphic']}
                             for c in audio_mux.sfx_cues(project_path, timing, tr)
                             if start <= c['time'] < end])
        # dimming (README "dimming as the next lands"): every line except the last dims its
        # spans at the NEXT line's first word start
        dim_js = []
        for li in range(len(lines) - 1):
            t0 = rel[lines[li + 1][0][0]['id']]['start']
            dim_js.append(f"tl.to(document.querySelectorAll('.line[data-line=\"{li}\"] span'), "
                          f"{{color: '{palette['secondary_text']}', duration: 0.3}}, {t0:.3f});")
        dim_js += takeover_js(mode, picks, times, start, end, card_id)   # nothing outside takeover modes
        dim_js_s = '\n'.join(dim_js)
        # 0.9.1 Tasks 10+12: later scenes fade the heading card in/out and keep the lyric lines
        # hidden exactly while the card is up; the first scene emits no card tweens at all
        card_js = '' if first_scene else (
            "tl.to(card, {duration: 0.6, opacity: 1, ease: 'power2.out'}, 0);\n"
            "tl.to(card, {duration: 0.4, opacity: 0, ease: 'power2.in'}, 1.2);\n"
            "tl.set(lines, {opacity: 0}, 0);\n"
            "tl.to(lines, {opacity: 1, duration: 0.2}, 1.6);\n")
        # 0.11.5 (user): the heading card shows a title only when the TRANSCRIPT carries real
        # chapter markers. A heading-less transcript (one 'default' section — the topic chapters
        # are a graphics-zone grouping device, not titles) renders an empty card: 'default' or
        # 'default 2' on screen was the wrong call. Projects WITH markers (e.g. the P&G cube
        # project) keep their cards exactly as before.
        card_name = '' if heading_less else sec_name
        page = f"""<!doctype html><html><head><meta charset="utf-8"><style>
{font_css}
body{{margin:0;width:{W}px;height:{H}px;overflow:hidden;
font-family:'mp-body';color:{palette['text']}}}
#root{{position:absolute;width:{W}px;height:{H}px;overflow:hidden}}
#bg{{position:absolute;inset:0}}
.line{{position:absolute;z-index:2;font-weight:{roles['body']['weight']};white-space:nowrap;
overflow:hidden;height:{lh}px}}
{ai_css}{style_css}
.line span.emph{{font-family:'mp-emphasis';font-weight:{roles['emphasis']['weight']};color:{palette['accent']}}}
.card{{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;
font-family:'mp-headline';font-size:{card_font_px(sec_name, W, H, card_measure)}px;font-weight:{roles['headline']['weight']};color:{palette['text']};
background:transparent;opacity:0}}
#lines{{position:absolute;inset:0}}
</style></head><body>
<div id="root" data-composition-id="{slug}" data-width="{W}" data-height="{H}" data-fps="{pj['fps']}" data-duration="{duration:.3f}">
<canvas id="bg" width="{W}" height="{H}"></canvas>
<div id="{card_id}" class="card">{'' if first_scene else html.escape(card_name)}</div>
{ai_html}
<div id="lines">
{chr(10).join(line_html)}
</div>
</div>
<script src="gsap.min.js"></script>
<script src="DrawSVGPlugin.min.js"></script>
{graphics_html}
<script>
// Task 22 page API: defined BEFORE any ai_graphics script loads; mp_lib.js loads AFTER it
// (its IIFE reads window.MP immediately — loading it before MP logs MP_LIB_NO_MP)
const tl = gsap.timeline({{paused: true}});
window.__timelines = window.__timelines || {{}};   // hyperframes does not predefine it
window.__timelines['{slug}'] = tl;
const T = {tj};
const SECTIONS = {sections_js};
window.MP = {{
  tl, timings: T, anchors: {ai_anchors},
  at(ref, offset) {{ offset = offset || 0;
    if (typeof ref === 'number') return ref + offset;
    if (ref[0] === '#') return (SECTIONS[ref.slice(1)] != null ? SECTIONS[ref.slice(1)] : 0) + offset;
    const w = T[ref]; return (w ? w.start : 0) + offset; }},
  scene: {{name: {sec_name_js!r}, slug: {slug!r}, start: {start}, end: {end}, duration: {duration:.3f}}},
  frame: {{W: {W}, H: {H}, fps: {pj['fps']}, aspect: {aspect!r}}},
  palette: {palette_js},
  fonts: {fonts_js2},
  zones: {zones_js},
  sfx: {sfx_js},
  random: null  // set by mp_lib.js
}};
</script>
<script src="mp_lib.js"></script>
{ai_js}
<script>
(async () => {{
  // Task 11 font gate: every role's face must load before the timeline is built;
  // on failure log MP_FONT_MISSING (render_scene.sh greps it -> exit 5) and do NOT register
  for (const f of {fonts_js_s}) {{
    let loaded = [];
    try {{ loaded = await document.fonts.load(`${{f.w}} 16px mp-${{f.role}}`); }} catch (e) {{}}
    if (!loaded.length) {{ console.error(`MP_FONT_MISSING ${{f.role}} ${{f.file}}`); return; }}
  }}
{bg_js}
const card = document.getElementById('{card_id}');
const lines = document.getElementById('lines');
{card_js}
{tween_js}
{dim_js_s}
}})();
</script>
</body></html>
"""
        name = scenes_json[sp['index']]['file']
        with open(os.path.join(out_dir, name), 'w') as f:
            f.write(page)
        written.append(os.path.join('src', name))
    with open(os.path.join(out_dir, 'element_ids.json'), 'w') as f:
        json.dump(element_ids, f, indent=2)
        f.write('\n')
    written.append('src/element_ids.json')
    # 0.8.15: scene pages are generated-only (project AGENTS.md: 'never edit'); pages a previous
    # layout wrote and this one did not (the user's project: 130 pages for 58 scenes) go away
    current = {s['file'] for s in scenes_json}
    for f in os.listdir(out_dir):
        if f.startswith('scene_') and f.endswith('.html') and f not in current:
            os.remove(os.path.join(out_dir, f))
    return written
