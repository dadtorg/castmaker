from __future__ import annotations
import hashlib
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
_RENDER_KINDS = ('image_render', 'portrait_render', 'outfit_render')
_LAB_KINDS = ('lab_render',)
_CLAIM_KINDS = _RENDER_KINDS + _LAB_KINDS

def _size_for_aspect(aspect: str | None) -> tuple[int, int]:
    from engine.core.providers.comfy import size_for_aspect
    return size_for_aspect(aspect)

def _genre_default_recipe(genre: str, kind: str, cat: sqlite3.Connection | None=None) -> str:
    if not genre:
        return ''
    try:
        from engine.core.services import render_default
        return render_default.default_recipe(cat, genre, kind)
    except Exception as exc:
        print(f'[website] WARNING default stack lookup failed for {genre}/{kind}: {type(exc).__name__}: {exc} -- using the pack default')
    try:
        from engine.core import genres
        return genres.default_recipe(genre, kind)
    except Exception:
        return ''

def _foreign_recipe(genre: str, recipe_id: str) -> bool:
    try:
        from engine.core import genres
        return genres.owned_by_another_pack(genre, recipe_id)
    except Exception:
        return True
_PACK_KINDS = frozenset({'image_render', 'portrait_render', 'outfit_render'})
WORKSHOP_PROMPT = 'workshop_prompt'
_SITE_PRESS_KINDS = _PACK_KINDS | {WORKSHOP_PROMPT}

def _cast_recipe(cat: sqlite3.Connection, image_id: str) -> str:
    try:
        from engine.core.services import assembly
        return assembly.cast_recipe_id(cat, image_id)
    except Exception as exc:
        print(f'[website] WARNING cast recipe lookup failed for image {image_id}: {type(exc).__name__}: {exc} -- falling back to the pack default')
        return ''
PLATE_ASPECT_FALLBACK = '3:4'

def _plate_aspect_ratio(genre: str) -> str:
    if not genre:
        return PLATE_ASPECT_FALLBACK
    try:
        from engine.core import genres
        flat = genres.pack(genre)
        declared = str(flat.get('plate_aspect_ratio') or '').strip()
        if declared:
            return declared
        for ratio in flat.get('aspect_ratios') or []:
            value = str(ratio or '').strip()
            if not value:
                continue
            width, height = _size_for_aspect(value)
            if height > width:
                return value
    except Exception:
        pass
    return PLATE_ASPECT_FALLBACK

def _portrait_opener(genre: str) -> str:
    if not genre:
        return ''
    try:
        from engine.core import genres
        return str(genres.pack(genre).get('portrait_opener') or '').strip()
    except Exception:
        return ''

def _moderated(cat: sqlite3.Connection, kind: str, target_id: str, category: str, text: str) -> tuple[str, dict | None]:
    from engine.core.services import moderation
    return moderation.moderate(cat, kind, target_id, category, text)

def _with_portrait_opener(text: str, opener: str) -> str:
    t = (text or '').strip()
    if not opener or not t or t.startswith(opener):
        return text
    return f'{opener} {t}'

def _minted(cat: sqlite3.Connection, recipe_id: str) -> dict[str, Any] | None:
    from engine.rendering.recipe_change import is_minted_id
    if not is_minted_id(recipe_id):
        return None
    row = cat.execute('SELECT id, genre, base_recipe_id, change FROM minted_recipes WHERE id = ?', (recipe_id,)).fetchone()
    if row is None:
        return None
    return {'id': row['id'], 'genre': row['genre'], 'base_recipe_id': row['base_recipe_id'], 'change': json.loads(row['change'] or '{}')}

def _payload_recipe_id(payload: dict[str, Any]) -> str:
    explicit = str(payload.get('comfy_recipe_id') or '').strip()
    if explicit:
        return explicit
    return str(payload.get('recipe_id') or '').strip()

def _default_recipe_id() -> str:
    global _DEFAULT_RECIPE
    if _DEFAULT_RECIPE is not None:
        return _DEFAULT_RECIPE
    try:
        from engine.rendering import resolve_recipe_id
        _DEFAULT_RECIPE = str(resolve_recipe_id() or '')
    except Exception:
        try:
            from engine.rendering import DEFAULT_RECIPE_ID
            _DEFAULT_RECIPE = str(DEFAULT_RECIPE_ID or '')
        except Exception:
            _DEFAULT_RECIPE = ''
    return _DEFAULT_RECIPE
_DEFAULT_RECIPE: str | None = None

def _with_wide_frame(text: str, aspect_ratio: str | None) -> str:
    from engine.core.services import prompt_rules
    return prompt_rules.with_wide_frame(text, aspect_ratio)

def _resolve_job(cat: sqlite3.Connection, job: dict[str, Any], *, compatibility: str='farm', moderate: bool=False) -> dict[str, Any] | None:
    try:
        payload = json.loads(job.get('payload') or '{}')
    except (TypeError, json.JSONDecodeError):
        payload = {}
    from engine.farm.execution import prepare_spec
    if payload.get('render_spec'):
        saved = payload['render_spec']
        spec = prepare_spec(saved['prompt'], saved['negative'], saved['recipe_id'], saved['seed'], saved['width'], saved['height'], execution_spec=saved)
        return {'prompt': spec['prompt'], 'negative': spec['negative'], 'recipe_id': spec['recipe_id'], 'seed': spec['seed'], 'width': spec['width'], 'height': spec['height'], 'stored_prompt': spec.get('stored_prompt', spec['prompt']), 'recipe': spec.get('render_recipe', {'recipe_id': spec['recipe_id']}), 'execution_spec': spec}
    seed = payload.get('seed')
    if seed is None:
        seed = int(hashlib.sha256(job['id'].encode()).hexdigest()[:8], 16)
    kind = job['kind']
    actions: frozenset[str] = frozenset()
    if kind == 'image_render':
        row = cat.execute('SELECT i.prompt, i.negative_prompt, i.actions AS image_actions, s.recipe_id, s.aspect_ratio, s.category, s.style, s.intensity, s.actions AS scene_actions FROM images i JOIN scenes s ON s.id = i.scene_id WHERE i.id = ?', (job['target_id'],)).fetchone()
        if row is None or not (row['prompt'] or '').strip():
            return None
        recipe_id = _payload_recipe_id(payload) or row['recipe_id'] or _cast_recipe(cat, job['target_id']) or (_genre_default_recipe(row['category'], 'scene', cat) if compatibility == 'farm' else '') or ''
        aspect_ratio = row['aspect_ratio']
        width, height = _size_for_aspect(aspect_ratio)
        actions = _declared_actions(row, 'image_actions', 'scene_actions')
        knobs = {'style': row['style'] or '', 'aspect_ratio': aspect_ratio, 'intensity': row['intensity']}
    elif kind == 'lab_render':
        row = cat.execute('SELECT r.prompt, r.negative_prompt, r.aspect_ratio, r.seed AS run_seed, a.recipe_id FROM lab_renders a JOIN lab_runs r ON r.id = a.run_id WHERE a.id = ?', (job['target_id'],)).fetchone()
        if row is None or not (row['prompt'] or '').strip():
            return None
        recipe_id = _payload_recipe_id(payload) or row['recipe_id']
        aspect_ratio = row['aspect_ratio']
        width, height = _size_for_aspect(aspect_ratio)
        seed = int(row['run_seed'])
        knobs = {'aspect_ratio': aspect_ratio}
    elif kind == WORKSHOP_PROMPT:
        row = cat.execute("SELECT p.prompt, '' AS negative_prompt, p.aspect_ratio, p.seed AS row_seed, g.genre AS category FROM workshop_prompts p JOIN workshop_grids g ON g.id = p.grid_id WHERE p.id = ?", (job['target_id'],)).fetchone()
        if row is None or not (row['prompt'] or '').strip():
            return None
        recipe_id = _payload_recipe_id(payload) or (_genre_default_recipe(row['category'], 'scene', cat) if compatibility == 'farm' else '') or ''
        aspect_ratio = row['aspect_ratio']
        width, height = _size_for_aspect(aspect_ratio)
        seed = int(row['row_seed'])
        knobs = {'aspect_ratio': aspect_ratio}
    elif kind == 'portrait_render':
        row = cat.execute('SELECT prompt, negative_prompt, recipe_id, category FROM cards WHERE id = ?', (job['target_id'],)).fetchone()
        if row is None or not (row['prompt'] or '').strip():
            return None
        recipe_id = _payload_recipe_id(payload) or row['recipe_id'] or (_genre_default_recipe(row['category'], 'portrait', cat) if compatibility == 'farm' else '') or ''
        aspect_ratio = _plate_aspect_ratio(row['category']) if compatibility == 'farm' else '3:4'
        width, height = _size_for_aspect(aspect_ratio)
        knobs = {'style': 'reference portrait', 'aspect_ratio': aspect_ratio}
    elif kind == 'outfit_render':
        row = cat.execute('SELECT o.prompt, o.negative_prompt, c.recipe_id, c.category FROM outfits o JOIN cards c ON c.id = o.card_id WHERE o.id = ?', (job['target_id'],)).fetchone()
        if row is None or not (row['prompt'] or '').strip():
            return None
        _outfit_default = _genre_default_recipe(row['category'], 'outfit', cat) if compatibility == 'farm' else ''
        _split = _outfit_default and _outfit_default != _genre_default_recipe(row['category'], 'portrait', cat)
        recipe_id = _payload_recipe_id(payload) or (_outfit_default if _split else '') or row['recipe_id'] or _outfit_default or ''
        aspect_ratio = _plate_aspect_ratio(row['category']) if compatibility == 'farm' else '3:4'
        width, height = _size_for_aspect(aspect_ratio)
        knobs = {'style': 'wardrobe plate', 'aspect_ratio': aspect_ratio}
    else:
        return None
    if not str(recipe_id).strip() and compatibility == 'farm':
        recipe_id = _default_recipe_id()
    if not str(recipe_id).strip() and compatibility == 'farm':
        return None
    minted = _minted(cat, str(recipe_id)) if compatibility == 'farm' else None
    if minted is not None and 'category' in row.keys() and (minted['genre'] != row['category']):
        print(f"[website] REFUSED job={job['id']} kind={kind}: minted recipe {recipe_id!r} belongs to {minted['genre']!r}, not {row['category']!r}", file=sys.stderr, flush=True)
        return None
    route_id = minted['base_recipe_id'] if minted is not None else str(recipe_id)
    if compatibility == 'farm' and kind in _SITE_PRESS_KINDS and _foreign_recipe(row['category'], str(recipe_id)):
        print(f"[website] REFUSED job={job['id']} kind={kind}: recipe {recipe_id!r} belongs to another pack, not {row['category']!r}", file=sys.stderr, flush=True)
        return None
    if 'thumb' in actions and (not routes_thumb(route_id)):
        print(f"[website] WARNING job={job['id']} declares actions={sorted(actions)} but recipe {recipe_id!r} has no arm for it — the adapter will NOT load and the gesture will not render", file=sys.stderr, flush=True)
    stored_prompt = row['prompt']
    resolved_recipe_id = resolve_recipe(route_id, width, height, thumb='thumb' in actions) if compatibility == 'farm' else str(recipe_id)
    definition = None
    if minted is not None:
        from engine.rendering.recipe_change import apply as apply_change
        from engine.farm.recipe_source import _recipe_for_ticket
        definition = apply_change(_recipe_for_ticket(resolved_recipe_id), minted['change'])
        knobs['minted_base_recipe_id'] = minted['base_recipe_id']
        knobs['arm_recipe_id'] = resolved_recipe_id
        resolved_recipe_id = str(recipe_id)
    if resolved_recipe_id:
        knobs['recipe_id'] = resolved_recipe_id
    if resolved_recipe_id != str(recipe_id):
        knobs['declared_recipe_id'] = str(recipe_id)
    _pinned_comfy = str(payload.get('comfy_recipe_id') or '').strip()
    if _pinned_comfy:
        knobs['comfy_recipe_id'] = _pinned_comfy
    sent = stored_prompt
    if moderate and kind in _SITE_PRESS_KINDS:
        sent, moderation_record = _moderated(cat, kind, job['target_id'], row['category'], stored_prompt)
        if moderation_record is not None:
            knobs['moderation'] = moderation_record
    return {'prompt': stored_prompt if compatibility == 'app' and kind == 'lab_render' else _with_wide_frame(_with_portrait_opener(sent, _portrait_opener(row['category'])) if kind == 'portrait_render' and compatibility == 'farm' else sent, aspect_ratio), 'stored_prompt': stored_prompt, 'negative': row['negative_prompt'] or '', 'recipe_id': resolved_recipe_id, 'seed': int(seed), 'width': width, 'height': height, 'recipe': knobs, 'category': row['category'] if 'category' in row.keys() else None, 'recipe_definition': definition, 'actions': sorted(actions), 'declared_tags': [{'tag': f"{(row['category'] if 'category' in row.keys() else 'catalogue')}:action:{action}", 'origin': 'stored_declaration', 'field': 'actions'} for action in sorted(actions)]}

def _server_importable() -> None:
    return None

def recipe_reference_source(recipe_id: str) -> str:
    from engine.rendering.recipes import reference_source
    from engine.farm.recipe_source import _recipe_for_ticket
    try:
        return reference_source(_recipe_for_ticket(str(recipe_id or '')))
    except Exception:
        return ''

def _catalogue_root(cat: sqlite3.Connection | None, root: Path | None=None) -> Path:
    if root is not None:
        return Path(root)
    if cat is not None:
        for row in cat.execute('PRAGMA database_list').fetchall():
            if row[1] == 'main' and row[2]:
                return Path(row[2]).parent
    from engine.core import db
    return db.db_path().parent

def reference_frame_path(frame: str, cat: sqlite3.Connection | None=None, root: Path | None=None, folder: str='renders') -> Path:
    from engine.farm.execution import REFERENCE_FOLDER_BY_SOURCE, REFERENCE_SUFFIXES, ReferenceRefused
    if folder not in set(REFERENCE_FOLDER_BY_SOURCE.values()):
        raise ReferenceRefused(f"the reference picture's folder {folder!r} is not one this farm reads")
    label = 'render' if folder == 'renders' else folder
    root = _catalogue_root(cat, root)
    allowed = (root / folder).resolve()
    text = str(frame or '')
    if not text.strip() or '\x00' in text:
        raise ReferenceRefused("the reference picture's file is not named")
    target = (root / text).resolve()
    try:
        target.relative_to(allowed)
    except ValueError:
        raise ReferenceRefused(f"the reference picture's file resolves outside the catalogue's {label} folder") from None
    if target.suffix.lower() not in REFERENCE_SUFFIXES:
        raise ReferenceRefused(f'the reference must be the stored display copy (a stripped JPEG); {target.name!r} is not one')
    if not target.is_file():
        raise ReferenceRefused(f"the reference picture's file is missing from the {label} folder")
    return target

def _cast_face_reference(cat: sqlite3.Connection, image_id: str, recipe_id: str) -> dict:
    from engine.farm.execution import ReferenceRefused, reference_name
    from engine.core import faces
    from engine.core.db import one, rows
    from engine.core.services import assembly, prompt_rules
    image = one(cat, 'SELECT * FROM images WHERE id = ?', (image_id,))
    scene = one(cat, 'SELECT * FROM scenes WHERE id = ?', (image['scene_id'],)) if image else None
    if image is None or scene is None:
        raise ReferenceRefused(f'{recipe_id!r} needs the shot and its set, and one of them is gone')
    pairs = assembly.cast_pairs(cat, scene, image)
    if len(pairs) != 1:
        raise ReferenceRefused(f'{recipe_id!r} renders one person from one reference picture; this shot casts {len(pairs)}')
    card_id = str((pairs[0] or {}).get('card_id') or '')
    card = one(cat, 'SELECT * FROM cards WHERE id = ?', (card_id,)) if card_id else None
    if card is None:
        raise ReferenceRefused(f"{recipe_id!r}: the shot's cast member no longer exists")
    card_text = str(card.get('prompt') or '')
    if not card_text.strip():
        raise ReferenceRefused(f'{recipe_id!r}: the subject has no portrait text yet')
    stored_fields = str(card.get('prompt_fields_hash') or '')
    if not stored_fields or stored_fields != prompt_rules.card_fields_hash(card):
        raise ReferenceRefused(f"{recipe_id!r}: the subject's text changed after it was written; write it again and render a new portrait first")
    face = faces.current_render(rows(cat, "SELECT id, revision, file_path, starred, starred_at, created_at, prompt_snapshot FROM renders WHERE subject_type = 'card' AND subject_id = ? ORDER BY revision", (card_id,)))
    if face is None:
        raise ReferenceRefused(f'{recipe_id!r}: the subject has no portrait yet; render one first')
    if str(face.get('prompt_snapshot') or '') != card_text:
        raise ReferenceRefused(f"{recipe_id!r}: the subject's current portrait predates the subject's current text; render a new portrait first")
    try:
        current = prompt_rules.image_hash(assembly.flatten(assembly.layers(cat, image)))
    except ValueError:
        current = ''
    if not str(image.get('prompt') or '').strip() or str(image.get('prompt_hash') or '') != current:
        raise ReferenceRefused(f"{recipe_id!r}: this shot's prompt is out of date with its inputs; write it again first")
    path = reference_frame_path(str(face['file_path']), cat)
    data = path.read_bytes()
    if not data.startswith(b'\xff\xd8\xff'):
        raise ReferenceRefused("the reference picture's file is not a JPEG")
    sha = hashlib.sha256(data).hexdigest()
    return {'source': 'cast_face', 'card_id': card_id, 'card_prompt_sha256': hashlib.sha256(card_text.encode('utf-8')).hexdigest(), 'render_id': str(face['id']), 'frame': str(face['file_path']), 'sha256': sha, 'name': reference_name(sha, str(face['file_path']))}

def _frame_followed_a_reference(stored_recipe: Any) -> bool:
    from engine.rendering.recipes import reference_source
    try:
        stored = json.loads(stored_recipe) if isinstance(stored_recipe, (str, bytes)) else stored_recipe
    except ValueError:
        return False
    if not isinstance(stored, dict):
        return False
    execution = stored.get('execution')
    spec = execution.get('spec') if isinstance(execution, dict) else None
    if isinstance(spec, dict):
        if spec.get('reference') is not None:
            return True
        if isinstance(spec.get('resolved_recipe'), dict):
            return bool(reference_source(spec['resolved_recipe']))
        rid = spec.get('recipe_id')
    else:
        rid = None
    return bool(recipe_reference_source(str(rid or stored.get('recipe_id') or '')))

def _set_anchor_reference(cat: sqlite3.Connection, image_id: str, recipe_id: str) -> dict:
    from engine.farm.execution import ReferenceRefused, reference_name
    from engine.core import faces
    from engine.core.db import one, rows
    image = one(cat, 'SELECT * FROM images WHERE id = ?', (image_id,))
    if image is None:
        raise ReferenceRefused(f'{recipe_id!r} needs the shot and its set, and one of them is gone')
    shots = rows(cat, 'SELECT id, position, pending_pick FROM images WHERE scene_id = ? ORDER BY position, id', (image['scene_id'],))
    candidates: list[tuple[int, str, dict]] = []
    followed_a_reference = 0
    for order, shot in enumerate(shots):
        current = faces.current_render(rows(cat, "SELECT id, revision, file_path, starred, starred_at, created_at, recipe FROM renders WHERE subject_type = 'image' AND subject_id = ? ORDER BY revision", (shot['id'],)))
        if current is None:
            continue
        if _frame_followed_a_reference(current.get('recipe')):
            followed_a_reference += 1
            continue
        candidates.append((order, str(shot['id']), current))
    if not candidates:
        if followed_a_reference:
            raise ReferenceRefused(f"{recipe_id!r} follows the set's chosen photo, and every photo this set has was itself rendered from a reference picture; render a shot on a plain recipe first")
        raise ReferenceRefused(f"{recipe_id!r} follows the set's chosen photo, and no shot of this set has a photo yet; render one on another recipe first")
    chosen = [c for c in candidates if c[2]['starred']]
    if chosen:
        anchor = max(chosen, key=lambda c: (str(c[2].get('starred_at') or ''), -c[0]))
    else:
        anchor = candidates[0]
    _order, anchor_shot, anchor_render = anchor
    if anchor_shot == str(image_id):
        raise ReferenceRefused(f"{recipe_id!r} follows the set's chosen photo, and that photo is this shot's own; render this shot on another recipe, or star a different shot's photo")
    anchor_row = next((sh for sh in shots if str(sh['id']) == anchor_shot))
    in_flight = one(cat, "SELECT id FROM jobs WHERE kind = 'image_render' AND target_type = 'image' AND target_id = ? AND state IN ('queued', 'running') LIMIT 1", (anchor_shot,))
    if int(anchor_row['pending_pick'] or 0) > 0 or in_flight is not None:
        raise ReferenceRefused(f"{recipe_id!r} follows the set's chosen photo, and the set's chosen photo is still being decided (its shot awaits a pick, or has a render in flight); pick it or wait for it to land first")
    path = reference_frame_path(str(anchor_render['file_path']), cat)
    data = path.read_bytes()
    if not data.startswith(b'\xff\xd8\xff'):
        raise ReferenceRefused("the reference picture's file is not a JPEG")
    sha = hashlib.sha256(data).hexdigest()
    return {'source': 'set_anchor', 'image_id': anchor_shot, 'render_id': str(anchor_render['id']), 'frame': str(anchor_render['file_path']), 'sha256': sha, 'name': reference_name(sha, str(anchor_render['file_path']))}
DONOR_REGISTRY_NAME = 'registry.json'
DONOR_REGISTRY_SCHEMA = 'face-donors.v1'
_DONOR_ENTRY_KEYS = frozenset({'frame', 'sha256', 'source_card_id', 'source_frame', 'provenance'})

def crop_shows_face(camera: str) -> bool:
    from engine.core.services import prompt_rules
    text = str(camera or '')
    return bool(prompt_rules.holds_head(text) and prompt_rules.shows_face(text))

def read_donor_registry(cat: sqlite3.Connection | None=None, root: Path | None=None) -> dict:
    from engine.farm.execution import ReferenceRefused, reference_folder
    path = _catalogue_root(cat, root) / reference_folder('cast_donor') / DONOR_REGISTRY_NAME
    try:
        raw = path.read_text(encoding='utf-8')
    except FileNotFoundError:
        raise ReferenceRefused('no donor registry exists beside this catalogue') from None
    except OSError as exc:
        raise ReferenceRefused(f'the donor registry cannot be read ({type(exc).__name__})') from None
    try:
        doc = json.loads(raw)
    except ValueError:
        raise ReferenceRefused('the donor registry is not valid JSON') from None
    if not isinstance(doc, dict) or doc.get('schema') != DONOR_REGISTRY_SCHEMA:
        raise ReferenceRefused(f'the donor registry is not of schema {DONOR_REGISTRY_SCHEMA!r}')
    donors = doc.get('donors')
    if not isinstance(donors, dict):
        raise ReferenceRefused('the donor registry holds no map of donors')
    for key, entry in donors.items():
        if not isinstance(entry, dict) or set(entry) != _DONOR_ENTRY_KEYS:
            raise ReferenceRefused(f"the donor registry's entry for {key!r} is malformed")
        for field in _DONOR_ENTRY_KEYS:
            value = entry[field]
            if not isinstance(value, str) or not value.strip() or '\x00' in value:
                raise ReferenceRefused(f"the donor registry's entry for {key!r} has an empty {field}")
    return doc

def _cast_donor_reference(cat: sqlite3.Connection, image_id: str, recipe_id: str) -> dict:
    from engine.farm.execution import ReferenceRefused, reference_folder, reference_name
    from engine.core import genres
    from engine.core.db import one
    from engine.core.services import age_gate, assembly
    image = one(cat, 'SELECT * FROM images WHERE id = ?', (image_id,))
    scene = one(cat, 'SELECT * FROM scenes WHERE id = ?', (image['scene_id'],)) if image else None
    if image is None or scene is None:
        raise ReferenceRefused(f'{recipe_id!r} needs the shot and its set, and one of them is gone')
    pairs = assembly.cast_pairs(cat, scene, image)
    if len(pairs) != 1:
        raise ReferenceRefused(f'{recipe_id!r} carries one donor face onto one person; this shot casts {len(pairs)}')
    card_id = str((pairs[0] or {}).get('card_id') or '')
    card = one(cat, 'SELECT * FROM cards WHERE id = ?', (card_id,)) if card_id else None
    if card is None:
        raise ReferenceRefused(f"{recipe_id!r}: the shot's cast member no longer exists")
    entry = read_donor_registry(cat)['donors'].get(card_id)
    if entry is None:
        raise ReferenceRefused(f'{recipe_id!r}: the donor registry assigns no donor face to this subject')
    if not _is_sha256(entry['sha256']):
        raise ReferenceRefused("the donor registry's digest for this subject is not a sha256")
    source = one(cat, 'SELECT * FROM cards WHERE id = ?', (entry['source_card_id'],))
    if source is None:
        raise ReferenceRefused(f"{recipe_id!r}: the donor face's source subject no longer exists")
    category = str(card.get('category') or '')
    if str(source.get('category') or '') != category or str(scene.get('category') or '') != category:
        raise ReferenceRefused(f"{recipe_id!r}: the donor face's source subject belongs to another pack than the subject and the set it would be carried into")
    if genres.subject_class(category) != 'person' or not age_gate.age_ok(dict(source)):
        raise ReferenceRefused(f"{recipe_id!r}: the donor face's source subject does not pass the person age gate (a verified exact age of {age_gate.MIN_AGE} or more)")
    path = reference_frame_path(entry['frame'], cat, folder=reference_folder('cast_donor'))
    data = path.read_bytes()
    if not data.startswith(b'\xff\xd8\xff'):
        raise ReferenceRefused("the donor picture's file is not a JPEG")
    sha = hashlib.sha256(data).hexdigest()
    if sha != entry['sha256']:
        raise ReferenceRefused("the donor picture's bytes do not match the registry's digest")
    return {'source': 'cast_donor', 'card_id': card_id, 'source_card_id': str(source['id']), 'source_frame': entry['source_frame'], 'frame': entry['frame'], 'sha256': sha, 'name': reference_name(sha, entry['frame']), 'face_in_crop': crop_shows_face(str(image.get('camera') or ''))}

def _is_sha256(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and all((c in '0123456789abcdef' for c in value))

def reference_for_render(cat: sqlite3.Connection, kind: str, target_id: str, resolved: dict[str, Any]) -> dict | None:
    from engine.farm.execution import ReferenceRefused
    rid = str(resolved.get('recipe_id') or '')
    definition = resolved.get('recipe_definition')
    if definition is not None:
        from engine.rendering.recipes import reference_source
        source = reference_source(definition)
    else:
        source = recipe_reference_source(rid)
    if not source:
        return None
    if kind != 'image_render':
        raise ReferenceRefused(f"{rid!r} renders from a reference picture and is available to a set's shots only; a {kind} cannot use it")
    if int(resolved.get('width') or 0) > int(resolved.get('height') or 0):
        raise ReferenceRefused(f'{rid!r} has no arm for a canvas wider than tall, where the plain arm renders unsuppressed; use a tall canvas')
    if resolved.get('actions'):
        raise ReferenceRefused(f"{rid!r} has no arm for a declared action ({', '.join(resolved['actions'])}); the action would be dropped")
    if source == 'cast_face':
        return _cast_face_reference(cat, target_id, rid)
    if source == 'set_anchor':
        return _set_anchor_reference(cat, target_id, rid)
    if source == 'cast_donor':
        return _cast_donor_reference(cat, target_id, rid)
    raise ReferenceRefused(f'{rid!r} names a reference source this farm does not know ({source!r})')

def refuse_where_no_arm(kind: str, resolved: dict[str, Any]) -> None:
    if kind not in _SITE_PRESS_KINDS:
        return
    from engine.rendering.recipes import THUMB_RECIPE, carries_no_suppression
    from engine.farm.execution import ArmRefused
    from engine.farm.recipe_source import _recipe_for_ticket
    rid = str(resolved.get('recipe_id') or '')
    definition = resolved.get('recipe_definition')
    if definition is not None:
        if not carries_no_suppression(definition):
            return
        if int(resolved.get('width') or 0) > int(resolved.get('height') or 0):
            raise ArmRefused(f'{rid!r} runs above CFG 1, where a frame wider than tall cannot keep its suppression; keep CFG at 1 or use a tall canvas')
        if resolved.get('actions'):
            raise ArmRefused(f"{rid!r} runs above CFG 1, where the declared action ({', '.join(resolved['actions'])}) would be dropped; keep CFG at 1")
        return
    try:
        recipe = _recipe_for_ticket(rid)
    except Exception:
        return
    if not carries_no_suppression(recipe):
        return
    if int(resolved.get('width') or 0) > int(resolved.get('height') or 0) and rid not in WIDE_RECIPE:
        raise ArmRefused(f'{rid!r} runs above cfg 1.0 and has no arm for a canvas wider than tall, where it would render unsuppressed; use a tall canvas')
    if resolved.get('actions') and rid not in THUMB_RECIPE:
        raise ArmRefused(f"{rid!r} has no arm for a declared action ({', '.join(resolved['actions'])}); the action would be dropped")

def pin_catalog_job(cat: sqlite3.Connection, kind: str, target_id: str, payload: dict | None, job_id: str, *, package_snapshot: dict | None=None) -> dict:
    result = dict(payload or {})
    if kind not in _CLAIM_KINDS:
        return result
    return _freeze(cat, kind, target_id, result, job_id, package_snapshot=package_snapshot)

def freeze_workshop_prompt(cat: sqlite3.Connection, prompt_id: str) -> dict:
    return _freeze(cat, WORKSHOP_PROMPT, prompt_id, {}, prompt_id)['render_spec']

def _freeze(cat: sqlite3.Connection, kind: str, target_id: str, result: dict, job_id: str, *, package_snapshot: dict | None=None) -> dict:
    resolved = _resolve_job(cat, {'kind': kind, 'target_id': target_id, 'payload': json.dumps(result), 'id': job_id}, moderate=True)
    if resolved is None:
        raise ValueError(f'Cannot freeze {kind}: prompt/recipe is unavailable')
    if resolved.get('execution_spec'):
        return result
    from engine.farm.execution import prepare_spec, digest, canonical
    package = package_snapshot
    if package is None and resolved.get('category'):
        from engine.core import genres
        package = genres.snapshot(resolved['category'])
    refuse_where_no_arm(kind, resolved)
    reference = reference_for_render(cat, kind, target_id, resolved)
    spec = prepare_spec(resolved['prompt'], resolved['negative'], resolved['recipe_id'], resolved['seed'], resolved['width'], resolved['height'], strict=True, package=package.get('identity', package) if package else None, reference=reference, recipe=resolved.get('recipe_definition'))
    spec.pop('digest')
    spec['stored_prompt'] = resolved['stored_prompt']
    spec['render_recipe'] = resolved['recipe']
    spec['enqueue_compiler_ref'] = result.get('compiler_ref')
    spec['enqueue_writer_configuration_ref'] = result.get('writer_configuration_ref')
    spec['declared_tags'] = result.get('declared_tags', resolved.get('declared_tags', []))
    spec['test_purpose'] = 'recipe_lab' if kind in ('lab_render', WORKSHOP_PROMPT) else 'writer_lab' if kind == 'writer_lab_render' else 'catalogue_qa'
    spec['digest'] = digest(spec)
    result['render_spec'] = json.loads(canonical(spec))
    return result
from engine.rendering.recipes import routes_thumb, WIDE_RECIPE, resolve_recipe, wide_recipe

def _declared_actions(row: Any, *keys: str) -> frozenset[str]:
    out: set[str] = set()
    for key in keys:
        try:
            raw = row[key]
        except (IndexError, KeyError):
            continue
        if not raw:
            continue
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if isinstance(parsed, list):
            out |= {str(x).strip().lower() for x in parsed if str(x).strip()}
    return frozenset(out)
