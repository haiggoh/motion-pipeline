"""scheme.py — colour scheme model + OKLab derivation (Task 2).

A scheme file is JSON: {"name": str, "background_dark": hex, "background_light": hex,
"accent": hex, "text": hex} — the "few main colours" (G3). derive_palette() fills the
derived roles (Palette keys are pinned in the plan's "Pinned interfaces"):
  secondary_text, label_tint, particle_colour, highlight_bar, gradient_stops
Derivation rules (documented per G3):
  gradient_stops  = [background_dark, background_light]
  particle_colour = accent
  highlight_bar   = accent
  label_tint      = mix(accent, background_dark, 0.35)   (in OKLab)
  secondary_text  = mix(text, background_dark, 0.30)     (dimmed body text)
  particle_colour = mix(accent, background_dark, 0.60)   (dots stay close to the background
                                                         chroma — a full-accent dot edge would
                                                         band in the chroma gate, measured)
Contrast floors (fail loudly, naming the pair): text on background_dark >= 4.5:1,
accent on background_dark >= 3.0:1 (WCAG relative luminance).
"""
import json
import os

INPUT_KEYS = ('name', 'background_dark', 'background_light', 'accent', 'text')
PALETTE_KEYS = ('background_dark', 'background_light', 'accent', 'text',
                'secondary_text', 'label_tint', 'particle_colour', 'highlight_bar',
                'gradient_stops')
CONTRAST_TEXT = 4.5
CONTRAST_ACCENT = 3.0

GRADIENT_SHAPES = ('horizontal', 'vertical', 'diagonal', 'radial', 'radial-offset', 'solid')
# 0.12 D4: the UI names the two stored background keys by number — nothing enforces which is darker
BG_LABEL = {'background_dark': 'background 1', 'background_light': 'background 2'}


def _hex_to_srgb(h):
    h = h.lstrip('#')
    if len(h) != 6 or any(c not in '0123456789abcdefABCDEF' for c in h):
        raise ValueError(f'invalid hex colour {h!r} (want #rrggbb)')
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def normalise_hex(h):
    """Canonical '#rrggbb'. Accepts the user-friendly bare 6-hex ('ffffff'), '#rrggbb', and
    the 3-digit short form ('fff'/'#FfF' -> each digit doubled, '#ffffff'); anything else
    raises ValueError naming the input. ONE place where the two parsers' disagreement (ours
    lstrip's '#', Textual's Color.parse requires it) is resolved — callers hand the result
    to anything that parses colours."""
    h = str(h).strip().lstrip('#')
    ok = '0123456789abcdefABCDEF'
    if len(h) == 6 and all(c in ok for c in h):
        return '#' + h.lower()
    if len(h) == 3 and all(c in ok for c in h):     # short form: fff -> #ffffff (B1)
        return '#' + ''.join(c * 2 for c in h.lower())
    raise ValueError(f"invalid hex colour {str(h)!r} (want #rrggbb, e.g. #ff6a00)")


def hex_to_hsl(h):
    """#rrggbb -> (h 0-360, s 0-100, l 0-100)."""
    import colorsys
    r, g, b = _hex_to_srgb(h)
    hh, ll, ss = colorsys.rgb_to_hls(r, g, b)
    return (round(hh * 360), round(ss * 100), round(ll * 100))


def hsl_to_hex(h, s, l):
    """(h 0-360, s 0-100, l 0-100) -> #rrggbb. Raises on out-of-range."""
    import colorsys
    h = float(h) % 360
    s = min(max(float(s), 0.0), 100.0) / 100.0
    li = min(max(float(l), 0.0), 100.0) / 100.0
    r, g, b = colorsys.hls_to_rgb(h / 360.0, li, s)
    return _srgb_to_hex((r, g, b))


def _srgb_to_hex(rgb):
    return '#' + ''.join(f'{round(min(max(c, 0.0), 1.0) * 255):02x}' for c in rgb)


def _srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(c):
    return c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def srgb_to_oklab(rgb):
    r, g, b = (_srgb_to_linear(c) for c in rgb)
    lc = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l_, m_, s_ = lc ** (1 / 3), m ** (1 / 3), s ** (1 / 3)
    return (0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
            1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
            0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_)


def oklab_to_srgb(L, a, b):
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    lc, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    r = +4.0767416621 * lc - 3.3077115913 * m + 0.2309699292 * s
    g = -1.2684380046 * lc + 2.6097574011 * m - 0.3413193965 * s
    b2 = -0.0041960863 * lc - 0.7034186147 * m + 1.7076147010 * s
    return tuple(_linear_to_srgb(c) for c in (r, g, b2))


def mix(hex_a, hex_b, t):
    """Mix two hex colours at t (0=a, 1=b) in OKLab; returns hex."""
    la = srgb_to_oklab(_hex_to_srgb(hex_a))
    lb = srgb_to_oklab(_hex_to_srgb(hex_b))
    return _srgb_to_hex(oklab_to_srgb(*(la[i] + (lb[i] - la[i]) * t for i in range(3))))


def _luminance(rgb):
    r, g, b = (_srgb_to_linear(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(hex_a, hex_b):
    la = _luminance(_hex_to_srgb(hex_a))
    lb = _luminance(_hex_to_srgb(hex_b))
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def validate_scheme(scheme):
    if not isinstance(scheme, dict):
        raise TypeError('scheme must be a JSON object')
    for k in INPUT_KEYS:
        if k not in scheme:
            raise ValueError(f'scheme missing key {k!r}')
    for k in INPUT_KEYS[1:]:
        _hex_to_srgb(scheme[k])  # raises on invalid hex
    if 'contrast_override' in scheme and not isinstance(scheme['contrast_override'], bool):
        raise ValueError(f'contrast_override must be true or false, '
                         f'got {scheme["contrast_override"]!r}')
    if 'gradient' in scheme:   # 0.10.0 Task 5: optional shape key on the base scheme
        g = scheme['gradient']
        if not isinstance(g, dict) or g.get('shape') not in GRADIENT_SHAPES:
            raise ValueError(f'gradient.shape must be one of {GRADIENT_SHAPES}, got {g!r}')
        if g['shape'] == 'solid':   # 0.12 D6: one background colour everywhere
            b = g.get('background')
            if set(g) != {'shape', 'background'} or isinstance(b, bool) or b not in (1, 2):
                raise ValueError(f'gradient "solid" needs background 1 or 2 and nothing else, got {g!r}')
        elif 'background' in g:
            raise ValueError(f'gradient.background is only valid for solid, got {g!r}')
        if g['shape'] == 'radial-offset':
            c = g.get('center')
            if not (isinstance(c, list) and len(c) == 2
                    and all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 3 for v in c)):
                raise ValueError(f'gradient.center must be [i, j] with i, j in 0..3, got {c!r}')
        elif 'center' in g:
            raise ValueError(f'gradient.center is only valid for radial-offset, got {g!r}')
    return scheme


_PAIRS = (('text', 'text', CONTRAST_TEXT), ('accent', 'accent', CONTRAST_ACCENT))


def text_backgrounds(scheme):
    """The background keys the text actually sits on (0.12 D5): the solid shape's one colour,
    else BOTH — text can land anywhere on the gradient."""
    g = scheme.get('gradient') or {}
    if g.get('shape') == 'solid':
        return ['background_dark' if g.get('background') == 1 else 'background_light']
    return ['background_dark', 'background_light']


def contrast_failures(scheme, backgrounds=None):
    """The contrast pairs (spec B1, 0.12 D5): [] when all pass, else one dict per failing pair
    {'role', 'fg_key', 'bg_key', 'ratio', 'floor'}; backgrounds defaults to text_backgrounds()."""
    out = []
    for bg_key in backgrounds or text_backgrounds(scheme):
        bg = scheme.get(bg_key)
        for role, fg_key, floor in _PAIRS:
            fg = scheme.get(fg_key)
            if not fg or not bg:
                continue
            c = contrast(fg, bg)
            if c < floor:
                out.append({'role': role, 'fg_key': fg_key, 'bg_key': bg_key,
                            'ratio': c, 'floor': floor})
    return out


def describe_failure(scheme, d):
    return (f"contrast {d['role']} on {BG_LABEL[d['bg_key']]} is {d['ratio']:.2f}:1 "
            f"< {d['floor']}:1 ({scheme[d['fg_key']]} on {scheme[d['bg_key']]})")


VISIBLE_FLOOR = 1.5
ACCENT_ROLES = ('accent', 'highlight_bar')


def accent_visibility(scheme, backgrounds=None):
    """0.13 Task 7b (D25): one warning per (accent | highlight_bar) × background whose contrast
    ratio is under VISIBLE_FLOOR — an accent can pass the READ floor yet be invisible (its job
    is to stand out). backgrounds follows D5/D6 (default: text_backgrounds); [] when all pass.
    A warning, never a Save blocker."""
    out = []
    for bg_key in backgrounds or text_backgrounds(scheme):
        bg = scheme.get(bg_key)
        for key in ACCENT_ROLES:
            fg = scheme.get(key)
            if not fg or not bg:
                continue
            if contrast(fg, bg) < VISIBLE_FLOOR:
                out.append(f'{key} {fg} is nearly invisible on {BG_LABEL[bg_key]} ({bg}) — '
                           'pick a colour that stands out')
    return out


def refuse_unsafe_save(scheme):
    """Save is strict (0.12): ANY failing pair refuses unless contrast_override is true."""
    failures = contrast_failures(scheme)
    if failures and scheme.get('contrast_override') is not True:
        raise ValueError(describe_failure(scheme, failures[0]) + ' — raise contrast or change '
                         'that background (or Save anyway)')


def _oklab_L(hexv):
    return srgb_to_oklab(_hex_to_srgb(hexv))[0]


def _shift_L(hexv, dL):
    """Move a colour's OKLab lightness by dL, hue/chroma kept, clipped to the sRGB gamut."""
    L, a, b = srgb_to_oklab(_hex_to_srgb(hexv))
    return _srgb_to_hex(oklab_to_srgb(L + dL, a, b))


def _search_dL(hexv, direction, reaches):
    """Smallest |dL| >= 0 in the given direction (+1/-1) with _shift_L(hexv, d*|dL|) reaching
    the predicate; None when even |dL|=1 does not. Binary search on |dL| (monotonic)."""
    if reaches(_shift_L(hexv, direction * 1.0)):
        lo, hi = 0.0, 1.0
        for _ in range(40):
            mid = (lo + hi) / 2
            if reaches(_shift_L(hexv, direction * mid)):
                hi = mid
            else:
                lo = mid
        return hi
    return None


def suggest_contrast_fix(scheme):
    """Smallest-change contrast fix (spec B1, user: 'smallest change wins'). For each failing
    pair the candidates move the FOREGROUND's or background_dark's OKLab L in whichever
    direction increases contrast, keeping hue/chroma; the smallest |dL| whose application
    leaves EVERY pair passing wins. Returns a list of {'key', 'old', 'new'} (empty when
    nothing fails or no candidate works); when both pairs fail, one background_dark move
    that fixes both is preferred over two sequential moves."""
    failures = contrast_failures(scheme)
    if not failures:
        return []
    margin = 0.05

    def all_pass(target):
        """EVERY pair over ITS OWN floor (+margin) — one fix must not break another pair."""
        return all(contrast(target[fg_key], target[bg_key]) >= floor + margin
                   for bg_key in text_backgrounds(target) for _r, fg_key, floor in _PAIRS)

    def passing(target):
        return {(bg_key, fg_key) for bg_key in text_backgrounds(target)
                for _r, fg_key, floor in _PAIRS
                if contrast(target[fg_key], target[bg_key]) >= floor + margin}

    def best_move(target, key, direction, pair):
        """Smallest |dL| moving target[key] in the given direction so `pair` passes and no
        pair that passes now breaks (with one failure that is: every pair passes)."""
        keep = passing(target) | {pair}
        return _search_dL(target[key], direction,
                          lambda new_hex: keep <= passing(dict(target, **{key: new_hex})))

    def pair_candidates(target, fg_key, bg_key):
        """(key, direction, dL) options for one failing pair: move the fg or ITS bg, in the
        direction that increases contrast (bg tried both ways)."""
        out = []
        fg, bg = target[fg_key], target[bg_key]
        lighter_fg = _oklab_L(fg) > _oklab_L(bg)
        for d in ((1, -1) if lighter_fg else (-1, 1)):
            mv = best_move(target, bg_key, d, (bg_key, fg_key))
            if mv is not None:
                out.append((bg_key, d, mv))
            mv = best_move(target, fg_key, d, (bg_key, fg_key))
            if mv is not None:
                out.append((fg_key, d, mv))
        return out

    if len(failures) == 1:
        d = failures[0]
        cands = pair_candidates(scheme, d['fg_key'], d['bg_key'])
        if not cands:
            return []
        key, direction, dL = min(cands, key=lambda c: c[2])
        return [{'key': key, 'old': scheme[key], 'new': _shift_L(scheme[key], direction * dL)}]

    # several pairs fail: prefer ONE move of a failing background that fixes them all
    for bg_key in dict.fromkeys(d['bg_key'] for d in failures):
        bg = scheme[bg_key]
        lighter_text = _oklab_L(scheme['text']) > _oklab_L(bg)
        for d in ((-1, 1) if lighter_text else (1, -1)):
            def all_pass_with(new_bg, bg_key=bg_key):
                return all_pass(dict(scheme, **{bg_key: new_bg}))
            dL = _search_dL(bg, d, all_pass_with)
            if dL is not None:
                return [{'key': bg_key, 'old': bg, 'new': _shift_L(bg, d * dL)}]
    # sequential: fix the worst pair first against the WORKING scheme, then the rest
    working = dict(scheme)
    changes = []
    for _ in range(len(failures)):
        remaining = contrast_failures(working)
        if not remaining:
            return changes
        remaining.sort(key=lambda d: d['ratio'])
        d = remaining[0]
        cands = pair_candidates(working, d['fg_key'], d['bg_key'])
        if not cands:
            return []
        key, direction, dL = min(cands, key=lambda c: c[2])
        changes.append({'key': key, 'old': working[key], 'new': _shift_L(working[key], direction * dL)})
        working[key] = changes[-1]['new']
    return changes if not contrast_failures(working) else []


def derive_palette(scheme, warn=None):
    """scheme (validated) -> Palette dict with exactly PALETTE_KEYS. Render is lenient (0.12):
    a failing pair on background 1 raises unless contrast_override is true (the 0.11 rule);
    every other failure is passed to warn (default: stderr) and the palette is built anyway,
    so a 0.11.x scheme whose text fails on background 2 keeps rendering. Save is strict:
    refuse_unsafe_save()."""
    validate_scheme(scheme)
    dark, light, accent, text = (scheme[k] for k in INPUT_KEYS[1:])
    override = scheme.get('contrast_override') is True
    for d in contrast_failures(scheme):
        if d['bg_key'] == 'background_dark' and not override:
            raise ValueError(describe_failure(scheme, d) + ' — raise contrast or change background 1')
        msg = 'warning: ' + describe_failure(scheme, d) + (
            ' (override set in scheme.json)' if override else ' (rendered anyway — saving needs a fix)')
        if warn is not None:
            warn(msg)
        else:
            import sys
            print(msg, file=sys.stderr)
    solid = (scheme.get('gradient') or {}).get('shape') == 'solid'
    base = scheme[text_backgrounds(scheme)[0]] if solid else dark   # what the derived roles mix toward
    return {
        'background_dark': dark, 'background_light': light, 'accent': accent, 'text': text,
        'secondary_text': mix(text, base, 0.30),
        'label_tint': mix(accent, base, 0.35),
        'particle_colour': mix(accent, base, 0.60),
        'highlight_bar': accent,
        'gradient_stops': [base, base] if solid else [dark, light],
    } | ({'gradient': scheme['gradient']} if 'gradient' in scheme else {})


def load_scheme(path):
    try:
        with open(path) as f:
            return validate_scheme(json.load(f))
    except OSError as e:
        # a missing/unreadable scheme.json must name the file (0.6.3 dogfood: generate()
        # crashed with a bare FileNotFoundError instead)
        raise ValueError(f'scheme.json missing or unreadable at {path}: {e}') from e


def save_scheme(path, scheme):
    validate_scheme(scheme)
    refuse_unsafe_save(scheme)   # strict: any failing pair, either background
    derive_palette(scheme)  # warns under contrast_override
    scheme = dict(scheme)
    if not contrast_failures(scheme):
        scheme.pop('contrast_override', None)   # a passing scheme is written WITHOUT the flag
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(scheme, f, indent=2)
        f.write('\n')
    os.replace(tmp, path)


# --- colour variants as overlays (0.5.0 Task 4b, design §8a) ------------------------------
# <project>/scheme.json is the base scheme (variant "default"). Each extra variant is
# <project>/variants/<name>.json holding ONLY the colour keys it overrides; every other
# project setting (transcript, fonts, zones, timing) is shared, so variants never drift.
import re as _re

COLOUR_KEYS = INPUT_KEYS[1:]
_VARIANT_NAME = _re.compile(r'^[a-z0-9][a-z0-9_-]{0,31}$')


def base_scheme_path(project_dir):
    return os.path.join(project_dir, 'scheme.json')


def variant_path(project_dir, name):
    return os.path.join(project_dir, 'variants', f'{name}.json')


def check_variant_name(name):
    if name == 'default' or not _VARIANT_NAME.match(name or ''):
        raise ValueError(f'invalid variant name {name!r}: want lowercase letters/digits/-/_ '
                         '(max 32), not "default"')
    return name


def load_overlay(project_dir, name):
    p = variant_path(project_dir, name)
    if not os.path.isfile(p):
        raise ValueError(f'unknown variant {name!r} (no {p})')
    with open(p) as f:
        ov = json.load(f)
    if not isinstance(ov, dict):
        raise TypeError(f'{p}: want a JSON object of colour overrides')
    bad = sorted(set(ov) - set(COLOUR_KEYS) - {'contrast_override'})
    if bad:
        raise ValueError(f'{p}: keys {bad} are not colour keys {list(COLOUR_KEYS)}')
    for k, v in ov.items():
        if k == 'contrast_override':
            if not isinstance(v, bool):
                raise ValueError(f'{p}: contrast_override must be true or false, got {v!r}')
        else:
            _hex_to_srgb(v)
    return ov


def resolve_variant(project_dir, variant='default'):
    """Base scheme with the variant's overrides applied (validated)."""
    base = load_scheme(base_scheme_path(project_dir))
    if variant == 'default':
        return dict(base, name='default')
    check_variant_name(variant)
    return validate_scheme(dict(base, **load_overlay(project_dir, variant), name=variant))


def save_variant(project_dir, name, full_colours):
    """Store ONLY the keys that differ from the base; enforce the contrast floors on the
    resolved scheme. Returns the overlay written."""
    check_variant_name(name)
    base = load_scheme(base_scheme_path(project_dir))
    overlay = {k: full_colours[k] for k in COLOUR_KEYS
               if k in full_colours and full_colours[k].lower() != base[k].lower()}
    for v in overlay.values():
        _hex_to_srgb(v)
    resolved = validate_scheme(dict(base, **overlay, name=name))
    if contrast_failures(resolved):
        if full_colours.get('contrast_override') is not True:
            refuse_unsafe_save(resolved)      # raises, naming the failing pair
        overlay['contrast_override'] = True   # Save anyway: the flag lives in the overlay
    else:
        derive_palette(resolved)
    p = variant_path(project_dir, name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(overlay, f, indent=2)
        f.write('\n')
    os.replace(tmp, p)
    return overlay


def list_variants(project_dir):
    d = os.path.join(project_dir, 'variants')
    names = sorted(f[:-5] for f in os.listdir(d) if f.endswith('.json')) if os.path.isdir(d) else []
    return ['default'] + names
