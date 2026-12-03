""""""
from pathlib import Path, PurePosixPath

from ..db import render_dir

def rendered_file(stored: str) -> Path | None:
    if not isinstance(stored, str) or '\\' in stored:
        return None
    relative = PurePosixPath(stored)
    if relative.is_absolute() or '..' in relative.parts or not relative.parts or relative.parts[0] != 'renders':
        return None
    root = render_dir()
    if root.is_symlink():
        return None
    try:
        target = root.joinpath(*relative.parts[1:])
        cursor = target
        while cursor != root:
            if cursor.is_symlink():
                return None
            cursor = cursor.parent
        target = target.resolve()
        if not target.is_relative_to(root.resolve()) or not target.is_file():
            return None
        if target.suffix.lower() not in {'.png', '.jpg', '.jpeg', '.webp'}:
            return None
        return target
    except (OSError, ValueError, RuntimeError):
        return None
