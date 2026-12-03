from __future__ import annotations
import json
from typing import Any
from . import soul as soul_service
FIELDS = ('who', 'look', 'moves', 'against')

class BriefError(ValueError):

    def __init__(self, message: str, partial: dict | None=None):
        super().__init__(message)
        self.partial = partial or {}

def _ask_for(genre: str, name: str, shipped: str) -> str:
    if not genre:
        return shipped
    from .. import genres
    return genres.ask(genre, name) or shipped

def person_context(brief: str, age: int, genre: str='', casting: dict | None=None, facts: dict[str, str] | None=None) -> dict[str, Any]:
    out: dict[str, Any] = {'age': age, 'brief': brief, '_ask': _ask_for(genre, 'card_person', 'Fill all five slots, both states: who she IS and how she behaves toward a camera. Leave her descent, hair, face shape and her body alone — another writer owns each of those, and the frame itself says what her body does in it.')}
    if casting:
        out['casting'] = casting
    if facts:
        out['her_facts'] = facts
    return out

def extract_soul(written: Any, genre: str | None=None) -> dict[str, dict[str, str]]:
    if isinstance(written, str):
        try:
            written = json.loads(written)
        except json.JSONDecodeError as exc:
            raise BriefError(f'The soul writer did not return JSON: {exc}') from exc
    if not isinstance(written, dict):
        raise BriefError(f'The soul writer returned {type(written).__name__}, not an object.')
    candidate = written['soul'] if isinstance(written.get('soul'), dict) else written
    problems = soul_service.validate(candidate, genre=genre)
    if problems:
        raise BriefError('The soul is not usable:\n  - ' + '\n  - '.join(problems), partial=candidate)
    return {slot: {state: str(candidate[slot][state]).strip() for state in soul_service.STATES} for slot in soul_service.SLOTS}

def styling_context(brief: str, soul_json: str, hair_length: str='', hair_worn: str='', genre: str='', casting: dict | None=None, kit_axis: dict[str, str] | None=None, facts: dict[str, str] | None=None) -> dict[str, Any]:
    out: dict[str, Any] = {'soul': soul_json or '', 'brief': brief, 'hair_length': hair_length or '', 'hair_worn': hair_worn or '', 'genre': genre, '_ask': 'Dress her from her soul and choose the setting whose mood belongs to it. Return the setting name exactly as listed.'}
    if casting:
        out['casting'] = casting
    for key, value in (kit_axis or {}).items():
        if value and key not in out:
            out[key] = value
    if facts:
        out['her_facts'] = facts
    return out

def extract_styling(written: Any) -> tuple[str, str]:
    data = written if isinstance(written, dict) else {}
    if isinstance(data.get('styling'), dict):
        data = data['styling']
    wardrobe = str(data.get('wardrobe') or '').strip()
    setting = str(data.get('setting') or '').strip().lower()
    return (wardrobe, setting)
