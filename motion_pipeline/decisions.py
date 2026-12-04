"""decisions.py — the in-app design decisions (part 2 Part B Task 4): one question table,
validation, word counter. The menu-owned `decisions` key in project.json holds answered
questions only; an absent id means "skipped — the AI asks" (never null: validate refuses it)."""
from dataclasses import dataclass

from . import text_styles

WORD_LIMIT = 200   # soft limit for the "Something else" text; over-limit still saves (red counter)


@dataclass
class Question:
    id: str
    title: str
    options: tuple          # ((preset_id, label), ...); chapters' options are filled per project
    multi: bool = False


def questions() -> list:
    return [
        Question('text_animation', 'Text animation',
                 tuple((name, st.label) for name, st in text_styles.STYLES.items())),
        Question('text_mode', 'Text on screen',
                 (('full', 'Full text'), ('keywords', 'Key words only'),
                  ('takeover', 'Takeover spans'), ('keywords-takeover', 'Key words + takeovers'))),
        Question('style', 'Graphics style',
                 (('line-art', 'Line art'), ('bold-shapes', 'Bold shapes'),
                  ('data-viz', 'Data viz'), ('iconographic', 'Iconographic'))),
        Question('density', 'Graphic density',
                 (('key-moments', 'Key moments'), ('every-chapter', 'Every chapter'),
                  ('continuous', 'Continuous'))),
        Question('chapters', 'Which chapters get graphics', (), multi=True),
        Question('colour', 'Colour use', (('accent', 'Accent only'), ('full-palette', 'Full palette'))),
        Question('sfx', 'Sound effects',
                 (('subtle', 'Subtle'), ('cinematic', 'Cinematic'), ('none', 'None'))),
        Question('sfx_loudness', 'SFX loudness',
                 (('quiet', 'Quiet'), ('balanced', 'Balanced'), ('prominent', 'Prominent'))),
        Question('skills', 'Skills memory', (('look-up', 'Look up'), ('built-ins', 'Built-ins'))),
    ]


def word_count(text) -> int:
    return len(text.split())


def counter_text(text) -> str:
    n = word_count(text)
    left = WORD_LIMIT - n
    return f'{n} words · {left} left' if left >= 0 else f'{n} words · {-left} over'


def validate_decisions(d) -> None:
    """`d` a dict. Unknown question id, unknown preset id, a non-list/non-str `chapters`, or an
    {"other": …} whose text is empty → ValueError naming `decisions.<id>`. Length is NEVER checked
    (over-limit is a red counter, not a refusal)."""
    if not isinstance(d, dict):
        # ValueError, not TypeError: every caller catches (ValueError, OSError) — a list-valued
        # decisions key must surface as a normal load error, not an uncaught crash (review 2026-12-04)
        raise ValueError("decisions must be a JSON object (key 'decisions')")  # noqa: TRY004
    qs = {q.id: q for q in questions()}
    for k, v in d.items():
        if k not in qs:
            raise ValueError(f'decisions.{k}: unknown question (want one of {sorted(qs)})')
        q = qs[k]
        if v is None:
            raise ValueError(f'decisions.{k}: null is not a skip — omit the key to skip')
        if isinstance(v, dict):
            if set(v) != {'other'} or not isinstance(v['other'], str) or not v['other'].strip():
                raise ValueError(f'decisions.{k}: "other" must be a non-empty string')
            continue
        if isinstance(v, list):
            if not q.multi:
                raise ValueError(f'decisions.{k}: want a single choice, not a list')
            for item in v:
                if not isinstance(item, str) or not item:
                    raise ValueError(f'decisions.{k}: chapter choices must be non-empty strings')
            continue
        if isinstance(v, str):
            if q.multi:
                if not v.strip():
                    raise ValueError(f'decisions.{k}: empty text')
                continue          # chapters: a bare string is the "something else" text
            presets = {p for p, _l in q.options}
            if v not in presets:
                raise ValueError(f'decisions.{k}: unknown choice {v!r} (want one of {sorted(presets)})')
            continue
        raise ValueError(f'decisions.{k}: must be a choice, a list, or {{"other": text}}')


def skipped(p) -> list:
    """Question ids absent from p['decisions'], minus sfx_loudness when sfx == 'none'."""
    d = p.get('decisions', {})
    out = [q.id for q in questions() if q.id not in d]
    if d.get('sfx') == 'none' and 'sfx_loudness' in out:
        out.remove('sfx_loudness')
    return out
