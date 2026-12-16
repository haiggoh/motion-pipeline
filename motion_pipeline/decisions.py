"""decisions.py — the in-app design decisions (0.10.0 Task 6): one question table,
validation, word counter. The menu-owned `decisions` key in project.json holds answered
questions only; an absent id means "skipped — the AI asks" (never null: validate refuses it).

0.9.x ids (text_animation, chapters, skills) are LEGACY_IDS: still accepted on load so every
existing project keeps working, but the wizard neither asks nor lists them."""
from dataclasses import dataclass

WORD_LIMIT = 200   # soft limit for the "Something else" text; over-limit still saves (red counter)

LEGACY_IDS = ('text_animation', 'chapters', 'skills')

SKIP_LABEL = 'Skip — let the AI ask me about this later'
OTHER_LABEL = 'Something else — describe it in your own words'

# The style table (Task 7 adds STYLE_SKILL_HINTS beside it): ids + labels live here so the
# wizard and the playbook render one source.
STYLE_OPTIONS = (
    ('line-art', 'Line art — thin strokes that draw themselves on'),
    ('bold-shapes', 'Bold shapes — big flat colour blocks and geometric forms'),
    ('data-viz', 'Data visuals — animated charts, counters and key numbers'),
    ('iconographic', 'Icons — simple pictograms that illustrate each point'),
    ('kinetic-type', 'Kinetic typography — words become moving, layered graphics'),
    ('3d-lowpoly', '3D wireframes and low-poly objects'),
    ('illustrated', 'Animated vector illustrations and morphing shapes'),
)

# The hint passed to the AI for each style (playbook section 0) — one table with STYLE_OPTIONS.
STYLE_SKILL_HINTS = {
    'line-art': 'built-ins (`MP.drawOn`)',
    'bold-shapes': 'built-ins',
    'data-viz': 'built-ins; a chart skill if you find one',
    'iconographic': 'built-ins + an icon set',
    'kinetic-type': 'HyperFrames + GSAP skills (`hyperframes skills`)',
    '3d-lowpoly': 'Three.js skill + the `three` dependency',
    'illustrated': 'Motion Canvas / Remotion skills as technique references',
}


@dataclass
class Question:
    id: str
    title: str
    options: tuple          # ((preset_id, label), ...)
    multi: bool = False     # legacy questions only (chapters)


# 0.11.5 (user): these two are no longer asked — balanced loudness and the full palette are
# almost always right, and asking costs the user attention for a question with an obvious answer.
# They stay VALID ids (a project that answered them keeps its answer) and the playbook states
# the default the AI applies — the AI may still deviate when the piece calls for it.
DEFAULTED_IDS = ('sfx_loudness', 'colour')
DEFAULTED_DEFAULTS = {'sfx_loudness': 'balanced', 'colour': 'full-palette'}
DEFAULTED_TITLES = {'sfx_loudness': 'Sound effect loudness', 'colour': 'Colour use'}
DEFAULTED_OPTIONS = {
    'sfx_loudness': (('quiet', 'Quiet — barely noticeable under the voice'),
                     ('balanced', 'Balanced — clearly audible, never louder than the voice'),
                     ('prominent', 'Prominent — the effects stand out as part of the sound design')),
    'colour': (('accent', 'Accent only — mostly neutral, your accent colour marks what matters'),
               ('full-palette', 'Full palette — graphics use all your CI colours')),
}


def questions() -> list:
    return [
        Question('text_mode', 'Text on screen',
                 (('full', 'Full text — every spoken word appears on screen, in sync with the voiceover'),
                  ('keywords', 'Key words only — just the words that matter appear; the rest is only heard'),
                  ('takeover', 'Full text with takeovers — the text steps aside for a few seconds whenever a big graphic (a chart, a key number, a full-screen illustration) tells that moment better'),
                  ('keywords-takeover', 'Key words with takeovers — key words only, plus those full-screen graphic moments'))),
        Question('style', 'Graphics style', STYLE_OPTIONS),
        Question('density', 'How many graphics',
                 (('key-moments', 'Key moments — a graphic only where it really adds something'),
                  ('every-chapter', 'Every chapter — at least one graphic per chapter'),
                  ('continuous', 'Continuous — something is always moving alongside the text'))),
        Question('sfx', 'Sound effects',
                 (('subtle', 'Subtle — soft whooshes and clicks that support the motion'),
                  ('cinematic', 'Cinematic — bigger hits and risers for dramatic moments'),
                  ('none', 'None — voiceover (and music) only'))),
    ]


def known_options() -> dict:
    """id -> options for every id validate accepts: the asked questions plus the defaulted ones."""
    out = {q.id: q.options for q in questions()}
    out.update(DEFAULTED_OPTIONS)
    return out


def word_count(text) -> int:
    return len(text.split())


def counter_text(text) -> str:
    n = word_count(text)
    left = WORD_LIMIT - n
    return f'{n} words · {left} left' if left >= 0 else f'{n} words · {-left} over'


def validate_decisions(d) -> None:
    """`d` a dict. Unknown question id, unknown preset id, a non-list/non-str legacy value, or a
    {"other": …} whose text is empty → ValueError naming `decisions.<id>`. LEGACY_IDS accept their
    old shapes (choice string / list / {"other": …}) without a preset check. Length is NEVER
    checked (over-limit is a red counter, not a refusal)."""
    if not isinstance(d, dict):
        # ValueError, not TypeError: every caller catches (ValueError, OSError) — a list-valued
        # decisions key must surface as a normal load error, not an uncaught crash (review 2026-12-04)
        raise ValueError("decisions must be a JSON object (key 'decisions')")  # noqa: TRY004
    qs = known_options()
    for k, v in d.items():
        legacy = k in LEGACY_IDS
        if not legacy and k not in qs:
            raise ValueError(f'decisions.{k}: unknown question (want one of {sorted(qs)})')
        if v is None:
            raise ValueError(f'decisions.{k}: null is not a skip — omit the key to skip')
        if isinstance(v, dict):
            if set(v) != {'other'} or not isinstance(v['other'], str) or not v['other'].strip():
                raise ValueError(f'decisions.{k}: "other" must be a non-empty string')
            continue
        if isinstance(v, list):
            if not legacy:
                # no asked or defaulted question is multi any more (the old multi `chapters`
                # question is a LEGACY_ID and keeps its list shape)
                raise ValueError(f'decisions.{k}: want a single choice, not a list')
            for item in v:
                if not isinstance(item, str) or not item:
                    raise ValueError(f'decisions.{k}: list items must be non-empty strings')
            continue
        if isinstance(v, str):
            if not v.strip():
                raise ValueError(f'decisions.{k}: empty text')
            if not legacy:
                presets = {p for p, _l in qs[k]}
                if v not in presets:
                    raise ValueError(f'decisions.{k}: unknown choice {v!r} (want one of {sorted(presets)})')
            continue
        raise ValueError(f'decisions.{k}: must be a choice, a list, or {{"other": text}}')


def skipped(p) -> list:
    """ASKED question ids absent from p['decisions']. The 0.11.5 defaulted ids are never
    listed: the AI applies their default (the playbook states it)."""
    d = p.get('decisions', {})
    return [q.id for q in questions() if q.id not in d]


def defaulted_lines(p) -> list:
    """Section-0 lines for the two defaulted decisions: the saved answer when the project has
    one, otherwise the default — always marked as a default the AI may deviate from."""
    d = p.get('decisions', {})
    out = []
    for qid in DEFAULTED_IDS:
        labels = dict(DEFAULTED_OPTIONS[qid])
        v = d.get(qid)
        if v is not None and not isinstance(v, dict):
            out.append(f'- {DEFAULTED_TITLES[qid]} — {labels.get(v, v)} (your earlier answer)')
        else:
            out.append(f'- {DEFAULTED_TITLES[qid]} — {labels[DEFAULTED_DEFAULTS[qid]]} '
                       '(default — deviate if the piece calls for it)')
    return out
