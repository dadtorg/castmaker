from __future__ import annotations

def current_render(renders: list[dict]) -> dict | None:
    from . import missing_frames
    renders = [r for r in renders if not missing_frames.is_missing(r.get('id'))]
    if not renders:
        return None
    newest = renders[-1]
    verdicts = [r for r in renders if r['starred'] and (r.get('starred_at') or '')]
    if verdicts:
        picked = max(verdicts, key=lambda r: r['starred_at'])
        if picked['starred_at'] > (newest['created_at'] or ''):
            return picked
    return newest
