from __future__ import annotations
import logging
import json
from dataclasses import dataclass
from typing import Protocol

@dataclass
class RenderResult:
    image_bytes: bytes
    width: int
    height: int
    provider: str
    seed: int
    ext: str = 'png'
    composed_prompt: str = ''
    execution_receipt: dict | None = None

def normalise_writer_result(kind: str, data: object, genre: str='') -> dict:
    from ..services import writer_prompts
    out = dict(data) if isinstance(data, dict) else {}
    if kind in writer_prompts.PROMPT_KINDS:
        out['prompt'] = str(out.get('prompt') or '').strip()
        out['negative_prompt'] = str(out.get('negative_prompt') or '').strip()
        if genre and (not _genre_prints_age(genre)):
            from ..services import prompt_rules
            out['prompt'], notes = prompt_rules.strip_year_age(out['prompt'])
            for note in notes:
                logging.getLogger(__name__).warning('writer stated an age in an ageless genre kind=%s genre=%s: %s', kind, genre, note)
    return out

def _genre_prints_age(genre: str) -> bool:
    from ..services import assembly
    return assembly.prints_age({'category': str(genre or '').strip().lower()})

class WriterProvider(Protocol):
    name: str

    async def write(self, kind: str, context: dict) -> dict:
        ...

class RenderProvider(Protocol):
    name: str

    async def render(self, prompt: str, negative: str, recipe: dict, seed: int) -> RenderResult:
        ...

def finish_card_prompt(context: dict, prompt: str) -> tuple[str, list[str]]:
    from ..services import prompt_rules
    subject = (context.get('subjects') or [{}])[0]
    text, notes = prompt_rules.restore_face_accessory((prompt or '').strip(), str(subject.get('hardware') or ''))
    if not _prints_age(context):
        text, age_notes = prompt_rules.strip_year_age(text)
        notes = list(notes) + age_notes
    last = _portrait_last_sentence(context)
    if last and last not in text:
        text = f'{text.rstrip()} {last}'.strip()
        notes = list(notes) + [f"appended the pack's last sentence: {last!r}"]
    return (text, notes)

def _portrait_last_sentence(context: dict) -> str:
    from .. import genres
    genre = str(context.get('genre') or '').strip().lower()
    if not genre:
        return ''
    try:
        return str(genres.pack(genre).get('portrait_last_sentence') or '').strip()
    except Exception:
        return ''

def _prints_age(context: dict) -> bool:
    from ..services import assembly
    genre = str(context.get('genre') or '').strip().lower()
    if not genre:
        subject = (context.get('subjects') or [{}])[0]
        genre = str(subject.get('category') or subject.get('genre') or '').strip().lower()
    if not genre:
        return True
    return assembly.prints_age({'category': genre})

def user_message(kind: str, context: dict) -> str:
    if kind == 'image_revise':
        return f"PROMPT:\n{str(context.get('prompt') or '').strip()}\n\nNOTE:\n{str(context.get('note') or '').strip()}"
    from .. import genres
    engine_keys = (genres.DECK_CONTEXT_KEY, genres.DECK_DEALT_KEY, genres.PLATE_GARMENTS_KEY, genres.WORN_BRIEF_KEY, genres.DIRECTED_FACE_KEY)
    if any((k in context for k in engine_keys)):
        context = {k: v for k, v in context.items() if k not in engine_keys}
    return json.dumps(context, ensure_ascii=False, indent=2, default=str)

def camera_of(context: dict) -> str:
    direct = str(context.get('camera') or '').strip()
    if direct:
        return direct
    for layer in context.get('layers') or []:
        if str(layer.get('label') or '') != 'THIS SHOT':
            continue
        text = str(layer.get('text') or '')
        marker = 'Camera:'
        if marker in text:
            return text.split(marker, 1)[1].strip().rstrip('.')
    return ''
