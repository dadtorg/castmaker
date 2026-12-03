from __future__ import annotations
import json
import re
from typing import Any
_FENCE_RE = re.compile('```(?:json)?\\s*(.*?)```', re.S)

class WriterRefused(RuntimeError):
    pass

def extract_json(raw: str) -> dict[str, Any]:
    text = (raw or '').strip()
    fenced = _FENCE_RE.search(text)
    if fenced:
        text = fenced.group(1).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start, end = (text.find('{'), text.rfind('}'))
        if start == -1 or end <= start:
            raise WriterRefused('Writer returned no JSON object. Retry this task.') from None
        try:
            parsed = json.loads(text[start:end + 1])
        except json.JSONDecodeError as exc:
            raise WriterRefused('Writer returned malformed JSON. Retry this task.') from None
    if not isinstance(parsed, dict):
        raise WriterRefused('Writer returned JSON that is not an object.')
    return parsed
