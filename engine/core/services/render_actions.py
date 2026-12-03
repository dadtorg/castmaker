from __future__ import annotations
import json
from typing import Any
ACTIONS: frozenset[str] = frozenset({'thumb'})

def normalise(raw: Any) -> tuple[list[str], list[str]]:
    if not isinstance(raw, list):
        return ([], [])
    seen: set[str] = set()
    good: list[str] = []
    bad: list[str] = []
    for item in raw:
        slug = str(item).strip().lower()
        if not slug or slug in seen:
            continue
        seen.add(slug)
        (good if slug in ACTIONS else bad).append(slug)
    return (sorted(good), sorted(bad))

def declared_actions_json(raw: Any) -> str:
    good, _bad = normalise(raw)
    return json.dumps(good)

def merged_actions_json(written: Any, current: str) -> str:
    if not isinstance(written, dict) or 'actions' not in written:
        return current if isinstance(current, str) and current.strip() else '[]'
    return declared_actions_json(written.get('actions'))
BEATS: dict[str, dict[str, tuple[str, ...]]] = {'thumb': {'depth': ('past the knuckle', 'deep into her mouth', 'deep in her mouth', 'deep past the knuckle'), 'seal': ('lips sealed', 'lips seal', 'sealed around', 'seal around'), 'suction': ('cheeks hollowed', 'cheeks visibly hollowed', 'hollowed', 'drawn inward', 'cheeks drawn')}}

def missing_beats(action: str, text: str) -> list[str]:
    spec = BEATS.get(action)
    if not spec:
        return []
    low = (text or '').lower()
    return [beat for beat, phrasings in sorted(spec.items()) if not any((p in low for p in phrasings))]

def beat_message(action: str, missing: list[str]) -> str:
    spec = BEATS.get(action) or {}
    wanted = '; '.join((f'{beat} (e.g. "{spec[beat][0]}")' for beat in missing if beat in spec))
    return f'Your answer declares the `{action}` action but the prompt does not state this beat: {wanted}. A renderer draws what is named. Write the gesture as ONE standalone sentence in the pose slot, stating every beat, on the model of the frame that rendered it correctly:\n  "Her own thumb pushed deep into her mouth past the knuckle, her lips sealed tight around it, and her cheeks visibly hollowed and drawn inward from the suck."\nKeep the rest of your answer as it was.'
