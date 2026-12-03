from __future__ import annotations
import json
import re
from typing import Any
SLOTS: tuple[str, ...] = ('meets', 'world', 'wants', 'tempo', 'contradiction')
MECHANIC_SLOTS: tuple[str, ...] = ('weight', 'hands', 'carriage', 'tension', 'face', 'tell')
STATES: tuple[str, ...] = ('baseline', 'giving_more')
SLOT_COLUMNS: tuple[str, ...] = ('soul', 'mechanics')
SLOT_PROMPTS: dict[str, str] = {'meets': 'what she does when a camera is pointed at her', 'world': 'the kind of photograph that is hers, and where it happens', 'wants': 'what she is after from whoever is looking', 'tempo': 'her speed — whether a frame catches her still or mid-move', 'contradiction': 'the thing about her that does not fit the rest'}
MECHANIC_PROMPTS: dict[str, str] = {'weight': 'where her weight sits, what carries it, whether it stays put', 'hands': 'what her hands do when nothing is asked of them', 'carriage': 'spine, shoulders and neck — what is lifted and what is not', 'tension': 'what is tight and what is slack', 'face': 'what her eyes and mouth DO — behaviour, never face shape', 'tell': 'the involuntary thing that betrays the rest'}
DEFAULT_SOUL: dict[str, dict[str, str]] = {'meets': {'baseline': 'she holds the lens for as long as it is pointed at her, then lets her eyes travel off to one side', 'giving_more': 'she keeps her eyes on the lens past the moment it would be easy to look away'}, 'world': {'baseline': 'a plain room with one window, one person holding the camera', 'giving_more': 'the curtain goes back and the light reaches the whole of her'}, 'wants': {'baseline': 'she wants the picture to be good and says so plainly', 'giving_more': 'she wants to be the reason it is good'}, 'tempo': {'baseline': 'she settles into a shape and stays in it', 'giving_more': 'she travels between shapes and lets the shutter catch a middle'}, 'contradiction': {'baseline': 'her face and shoulders stay composed while her hands keep working', 'giving_more': 'her hands go still and the rest of her starts moving'}}
DEFAULT_MECHANICS: dict[str, dict[str, str]] = {'weight': {'baseline': 'her weight sits through one hip and stays there', 'giving_more': 'it travels onto the forward foot and the back heel rises'}, 'hands': {'baseline': 'one hand holds the opposite forearm, the other hangs', 'giving_more': 'the holding hand grips and the hanging one opens'}, 'carriage': {'baseline': 'her spine is long and her shoulders sit low', 'giving_more': 'the shoulders drop further and her chest opens'}, 'tension': {'baseline': 'her shoulders are loose and her jaw is easy', 'giving_more': 'the shoulders firm and the jaw sets'}, 'face': {'baseline': 'her eyes stay on the lens and her mouth is closed and easy', 'giving_more': 'the eyes narrow a fraction and the mouth presses once'}, 'tell': {'baseline': 'her thumb finds the seam of whatever she is wearing', 'giving_more': 'the thumb works that seam and keeps working it'}}
DEFAULTS: dict[str, dict[str, dict[str, str]]] = {'soul': DEFAULT_SOUL, 'mechanics': DEFAULT_MECHANICS}

def _pack_soul(genre: str) -> dict:
    from .. import genres
    return genres.soul(genre)

def slot_prompts(genre: str | None=None) -> dict[str, str]:
    if genre is None:
        return dict(SLOT_PROMPTS)
    pack = _pack_soul(genre)
    return {slot: str(pack['slots'][slot]['label']) for slot in SLOTS}

def mechanic_prompts(genre: str | None=None) -> dict[str, str]:
    return dict(MECHANIC_PROMPTS)

def default_soul(genre: str | None=None) -> dict[str, dict[str, str]]:
    if genre is None:
        return {slot: dict(states) for slot, states in DEFAULT_SOUL.items()}
    pack = _pack_soul(genre)
    return {slot: dict(pack['slots'][slot]['default']) for slot in SLOTS}

def default_mechanics(genre: str | None=None) -> dict[str, dict[str, str]]:
    return {slot: dict(states) for slot, states in DEFAULT_MECHANICS.items()}

def _defaults_for(column: str, genre: str | None) -> dict[str, dict[str, str]]:
    return default_soul(genre) if column == 'soul' else default_mechanics(genre)

def fill_gaps(partial: dict[str, Any] | None, column: str, genre: str | None=None) -> dict[str, dict[str, str]]:
    default = _defaults_for(column, genre)
    verbatim = VERBATIM_SLOTS if column == 'soul' else VERBATIM_MECHANIC_SLOTS
    out: dict[str, dict[str, str]] = {}
    for slot, states in default.items():
        got = (partial or {}).get(slot)
        if isinstance(got, dict):
            base = str(got.get('baseline') or '').strip()
            more = str(got.get('giving_more') or '').strip()
            if base and more and (not _is_restatement(base, more)):
                if slot in verbatim and (_negations_in(base) or _negations_in(more)):
                    out[slot] = dict(states)
                    continue
                out[slot] = {'baseline': base, 'giving_more': more}
                continue
            if base and (not (slot in verbatim and _negations_in(base))):
                out[slot] = {'baseline': base, 'giving_more': states.get('giving_more', '')}
                continue
        out[slot] = dict(states)
    return out

def default_slots(stored: dict[str, Any] | None, column: str, genre: str | None=None) -> list[str]:
    default = _defaults_for(column, genre)
    return [slot for slot, states in default.items() if isinstance((stored or {}).get(slot), dict) and all((str((stored or {})[slot].get(s) or '').strip() == states[s] for s in STATES))]

class SoulError(ValueError):
    pass

def parse(raw: str | None, slots: tuple[str, ...] | None=None) -> dict[str, dict[str, str]] | None:
    want = slots or SLOTS
    text = (raw or '').strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise SoulError(f'cards.soul is not JSON: {exc}') from exc
    if not isinstance(data, dict):
        raise SoulError(f'cards.soul must be an object, got {type(data).__name__}')
    out: dict[str, dict[str, str]] = {}
    for slot in want:
        value = data.get(slot)
        if not isinstance(value, dict):
            continue
        states = {s: str(value.get(s) or '').strip() for s in STATES}
        if states['baseline'] or states['giving_more']:
            out[slot] = states
    return out or None

def _negations_in(value: str) -> bool:
    from . import prompt_rules
    return bool(prompt_rules.find_negations(value or ''))
VERBATIM_SLOTS: tuple[str, ...] = ('meets',)
VERBATIM_MECHANIC_SLOTS: tuple[str, ...] = ('face',)

def advisories(soul: Any, slots: tuple[str, ...]=SLOTS, verbatim: tuple[str, ...]=VERBATIM_SLOTS) -> list[str]:
    out: list[str] = []
    if not isinstance(soul, dict):
        return out
    for slot in slots:
        if slot in verbatim:
            continue
        value = soul.get(slot)
        if not isinstance(value, dict):
            continue
        for state in STATES:
            if _negations_in(str(value.get(state) or '')):
                out.append(f'{slot}.{state} names an absence. It reaches a writer as context, never a renderer directly, so it does not fail the card — but the writer may carry it through.')
    return out

def _validate(soul: Any, slots: tuple[str, ...], verbatim: tuple[str, ...], prompts: dict[str, str], complete: bool) -> list[str]:
    problems: list[str] = []
    if not isinstance(soul, dict):
        return [f'A soul must be an object, not {type(soul).__name__}.']
    unknown = [k for k in soul if k not in slots]
    if unknown:
        problems.append(f"Unknown slot(s): {', '.join(sorted(unknown))}. The {len(slots)} are {', '.join(slots)}.")
    for slot in slots:
        value = soul.get(slot)
        if not isinstance(value, dict):
            if complete:
                problems.append(f'{slot}: no baseline. {prompts[slot]}.')
            continue
        baseline = str(value.get('baseline') or '').strip()
        more = str(value.get('giving_more') or '').strip()
        if slot in verbatim:
            for state, text in (('baseline', baseline), ('giving_more', more)):
                if text and _negations_in(text):
                    problems.append(f'{slot}.{state} describes what is NOT there, and this slot is spliced into the prompt word for word. A renderer draws whatever is named, so an absence here puts the excluded thing into the frame. Say the state she is in.')
        if not baseline:
            if complete:
                problems.append(f'{slot}: no baseline. {prompts[slot]}.')
            continue
        if not more:
            if complete:
                problems.append(f'{slot}: no giving_more. Without it this slot cannot move when the scene asks for more, and the model is stuck at one register.')
        elif _is_restatement(baseline, more):
            problems.append(f"{slot}: giving_more restates the baseline instead of moving it. Name what is DIFFERENT about this body when the scene asks for more — not the same clause with 'still' or 'more' added.")
    return problems

def validate(soul: Any, complete: bool=True, genre: str | None=None) -> list[str]:
    return _validate(soul, SLOTS, VERBATIM_SLOTS, slot_prompts(genre), complete)

def clause_key(text: str) -> str:
    return ' '.join(re.findall('[a-z0-9]+', (text or '').lower()))

def used_keys(text: str) -> set[str]:
    key = clause_key(text)
    return {key} if key else set()

def collisions(slots: dict[str, Any], used: set[str], want: tuple[str, ...]=SLOTS) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []
    for slot in want:
        value = slots.get(slot)
        if not isinstance(value, dict):
            continue
        for state in STATES:
            text = str(value.get(state) or '').strip()
            if text and used_keys(text) & used:
                out.append((slot, state, text))
    return out

def _is_restatement(baseline: str, more: str) -> bool:
    a = set(re.findall('[a-z]{3,}', baseline.lower()))
    b = set(re.findall('[a-z]{3,}', more.lower()))
    if not a or not b:
        return False
    filler = {'still', 'more', 'further', 'even', 'same', 'unchanged', 'again', 'slightly', 'very', 'much', 'and', 'but', 'the', 'her', 'she'}
    return len(b - filler - a) == 0

def render(soul_json: str | None, brief: str | None, register: str='baseline') -> str:
    slots = parse(soul_json)
    if slots is None:
        return (brief or '').strip()
    if register not in STATES:
        raise SoulError(f'register must be one of {STATES}, got {register!r}')
    lines: list[str] = []
    for slot in SLOTS:
        states = slots.get(slot)
        if not states:
            continue
        text = states.get(register) or states.get('baseline') or ''
        if text.strip():
            lines.append(f'{slot.upper():<9} {text.strip()}')
    return '\n'.join(lines)
