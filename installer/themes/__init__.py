""""""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import stat
from typing import Callable

from installer import runtime
from installer.runtime import replace_file

MAX_FILE = 4_000_000
MAX_BUNDLE = 24_000_000
_REQUIRED = {'genre.json', 'recipes.json', 'requirements.json', 'install.json'}
_OPTIONAL = {'compiler.json', 'keyword_shortlist.json', 'prompts.example.json', 'runtime.json', 'updates.json'}
_ID = re.compile(r'[a-z][a-z0-9_-]{0,63}')
_HASH = re.compile(r'[a-f0-9]{64}')

class ThemeError(ValueError):
    pass

def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()

def _json(raw: bytes):
    def pairs(rows):
        result = {}
        for key, value in rows:
            if key in result:
                raise ThemeError('Duplicate JSON keys are not supported')
            result[key] = value
        return result
    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=lambda _: (_ for _ in ()).throw(ThemeError('JSON must be finite')))
    except (ValueError, UnicodeError) as exc:
        raise ThemeError('A theme file is not valid unique-key JSON') from exc

def _safe_file(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise ThemeError('Theme files must be regular files; links are not supported')
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
    with os.fdopen(fd, 'rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ThemeError('Theme files must be regular files')
        raw = stream.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE:
        raise ThemeError('A theme file exceeds the size limit')
    if path.suffix == '.txt':
        _figure(raw)
    else:
        _json(raw)
    return raw

def _figure(raw: bytes) -> None:
    """A figure the DATASET page draws (genre.json's `dataset.figure`): one PNG or JPEG data URL, text only."""
    try:
        text = raw.decode('ascii').strip()
    except UnicodeDecodeError:
        raise ThemeError('A theme figure must be plain text') from None
    head, _, body = text.partition(',')
    if head not in ('data:image/png;base64', 'data:image/jpeg;base64') or not re.fullmatch(r'[A-Za-z0-9+/]+={0,2}', body):
        raise ThemeError('A theme figure must be one PNG or JPEG data URL')

def _allowed(name: str) -> bool:
    return (name in _REQUIRED | _OPTIONAL
            or bool(re.fullmatch(r'[a-z][a-z0-9_]{0,38}\.txt', name))
            or bool(re.fullmatch(r'locale/[A-Za-z][A-Za-z0-9-]{0,31}\.json', name))
            or bool(re.fullmatch(r'decks/_?[a-z][a-z0-9_]{0,38}\.json', name)))

def _files(source: Path) -> dict[str, bytes]:
    if source.is_symlink() or not source.is_dir():
        raise ThemeError('Choose a regular theme bundle directory')
    result = {}
    for path in sorted(source.rglob('*')):
        if path.is_symlink():
            raise ThemeError('Theme bundle links are not supported')
        if path.is_dir():
            if path.relative_to(source).as_posix() not in ('locale', 'decks'):
                raise ThemeError('Unexpected theme directory')
            continue
        name = path.relative_to(source).as_posix()
        if name == 'theme.json':
            continue
        if not _allowed(name):
            raise ThemeError(f'Unsupported theme file: {name}')
        result[name] = _safe_file(path)
    if not _REQUIRED <= result.keys():
        raise ThemeError('Theme bundle is incomplete')
    if sum(map(len, result.values())) > MAX_BUNDLE:
        raise ThemeError('Theme bundle exceeds the size limit')
    return result

def create_manifest(source: Path) -> dict:
    """"""
    return _manifest(_files(Path(source)))

def _manifest(files):
    genre = _json(files['genre.json'])
    gid = genre.get('id')
    if not isinstance(gid, str) or not _ID.fullmatch(gid):
        raise ThemeError('Theme id must be a lowercase identifier')
    return {'schema': 1, 'id': gid, 'version': genre.get('package', {}).get('version'),
            'engine_contract': 1, 'files': {name: {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
                                          for name, raw in files.items()}}

def inspect_bundle(source: Path, expected_sha256: str) -> tuple[dict, dict[str, bytes]]:
    source = Path(source)
    if not isinstance(expected_sha256, str) or not _HASH.fullmatch(expected_sha256):
        raise ThemeError('Supply the trusted SHA-256 of the publisher manifest')
    raw = _safe_file(source / 'theme.json')
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ThemeError('The theme manifest differs from its trusted SHA-256')
    manifest = _json(raw)
    files = _files(source)
    if manifest != _manifest(files):
        raise ThemeError('The theme files differ from their pinned manifest')
    
    files['theme.json'] = raw
    return manifest, files

MAX_ZIP = 32_000_000
MAX_ZIP_ENTRIES = 400
PUBLISHER = Path(__file__).with_name('publisher.json')

def publisher_digests() -> frozenset[str]:
    """"""
    try:
        document = json.loads(PUBLISHER.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return frozenset()
    found = document.get('theme_json_sha256') if isinstance(document, dict) else None
    return frozenset(one for one in found or () if isinstance(one, str) and _HASH.fullmatch(one))

def unpack_zip(raw: bytes, into: Path) -> Path:
    """"""
    import io
    import zipfile
    if len(raw) > MAX_ZIP:
        raise ThemeError(f'This file is larger than a theme can be ({MAX_ZIP // 1_000_000} MB at most).')
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
        entries = archive.infolist()
    except (zipfile.BadZipFile, ValueError):
        raise ThemeError('This file is not a zip Castmaker can open.') from None
    if len(entries) > MAX_ZIP_ENTRIES:
        raise ThemeError('This zip holds more files than a theme does.')
    if sum(entry.file_size for entry in entries) > MAX_BUNDLE * 2:
        raise ThemeError('This zip unpacks to more than a theme can hold.')
    into = Path(into)
    into.mkdir(parents=True, exist_ok=True, mode=0o700)
    root = into.resolve()
    for entry in entries:
        name = entry.filename.replace('\\', '/')
        parts = [part for part in name.split('/') if part not in ('', '.')]
        if not parts or parts[0] == '__MACOSX':
            continue
        if name.startswith('/') or '..' in parts or ':' in parts[0] or stat.S_ISLNK(entry.external_attr >> 16):
            raise ThemeError(f'This zip names a file outside its own folder ({entry.filename}). Nothing was unpacked.')
        target = root.joinpath(*parts)
        if not target.resolve().is_relative_to(root):
            raise ThemeError(f'This zip names a file outside its own folder ({entry.filename}). Nothing was unpacked.')
        if entry.is_dir():
            target.mkdir(parents=True, exist_ok=True, mode=0o700)
            continue
        if entry.file_size > MAX_FILE * 2:
            raise ThemeError(f'{entry.filename} is larger than a theme file can be.')
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with archive.open(entry) as source, target.open('wb') as stream:
            stream.write(source.read(MAX_FILE * 2 + 1)[: MAX_FILE * 2])
    found = sorted({path.parent for path in root.rglob('theme.json')
                    if path.is_file() and len(path.relative_to(root).parts) <= 4})
    if not found:
        raise ThemeError('This zip holds no theme.json, so it is not a theme.')
    if len(found) > 1:
        raise ThemeError('This zip holds more than one theme. Drop one theme at a time.')
    return found[0]

def _store(data_root: Path):
    from server.readiness_store import ReadinessStore
    data_root = Path(data_root)
    if runtime.is_inside_checkout(data_root):
        raise ThemeError('Choose a data folder outside the application folder, then try the theme install again.')
    return ReadinessStore(data_root)

def installed(data_root: Path) -> dict:
    value, issue = _store(data_root).read('themes.json')
    if issue:
        raise ThemeError('The theme registry needs repair; existing releases are preserved')
    value = value or {'schema': 1, 'themes': {}}
    if set(value) != {'schema', 'themes'} or value['schema'] != 1 or not isinstance(value['themes'], dict):
        raise ThemeError('Unsupported theme registry')
    for gid, receipt in value['themes'].items():
        if (not _ID.fullmatch(gid) or not isinstance(receipt, dict) or
                not _HASH.fullmatch(str(receipt.get('digest', '')))):
            raise ThemeError('Invalid theme registration')
    return value

def _release(data_root: Path, gid: str, digest: str) -> Path:
    location = Path(data_root).expanduser().resolve() / 'themes' / 'releases' / gid / digest
    for part in [location, *location.parents]:
        if part.is_symlink():
            raise ThemeError('Theme storage must not contain links')
    return location

def package_roots_for(data_root: Path, gid: str, digest: str) -> Path:
    """"""
    root = _release(data_root, gid, digest)
    inspect_bundle(root / gid, digest)
    return root / gid

def package_roots(data_root: Path) -> tuple[Path, ...]:
    roots = []
    for gid, receipt in installed(data_root)['themes'].items():
        root = _release(data_root, gid, receipt['digest'])
        inspect_bundle(root / gid, receipt['digest'])
        roots.append(root)
    return tuple(roots)

def _validate_staged(package: Path) -> None:
    from engine.core import genres
    from engine.core.services import content_defaults
    from installer.managed.models import load_module_manifest
    genre = genres.validate_pack_dir(package.name, package)
    if (package / 'compiler.json').exists():
        content_defaults.validate_profile(_json(_safe_file(package / 'compiler.json')))
    if _json(_safe_file(package / 'install.json')).get('module') != package.name:
        raise ThemeError('The model manifest belongs to another theme')
    manifest = load_module_manifest(package / 'install.json')
    from engine import runtime
    base_manifest = load_module_manifest(runtime().packages_dir / 'rpg' / 'install.json')
    protected = {row['path'].casefold(): row for row in base_manifest['files']}
    for row in manifest['files']:
        previous = protected.get(row['path'].casefold())
        if previous and (row['sha256'], row['bytes']) != (previous['sha256'], previous['bytes']):
            raise ThemeError('A theme asset conflicts with an installed RPG asset; use a unique filename')

    recipe_data = _json(_safe_file(package / 'recipes.json'))
    definitions = {row['id']: row for row in recipe_data['recipes']}
    from engine.rendering.recipes import bank_paths, load_recipes
    taken = {row['id'] for path in bank_paths() if path.parent.name != package.name for row in load_recipes(path)}
    clash = sorted(set(definitions) & taken)
    if clash:
        raise ThemeError('Another theme already defines the recipe ' + ', '.join(clash) + '; rename it in this theme')
    own = set(definitions) | set(genre['render'].get('recipe_defs') or {})
    offered = [*genre['render']['recipes'], *genre['render'].get('default_recipe_by_kind', {}).values()]
    if any(rid not in own for rid in offered):
        raise ThemeError('A theme offers only the recipes it ships')
    for key in ('wide_recipe', 'thumb_recipe'):
        for source, target in (recipe_data.get(key) or {}).items():
            if source not in definitions or target not in definitions:
                raise ThemeError('Theme recipe routing names an unknown recipe')
    from engine.rendering.requirements import requirements_for
    declared = _json(_safe_file(package / 'requirements.json'))
    required_files = {Path(name).name for inputs in declared.get('models', {}).values() for values in inputs.values() for name in values}
    missing = required_files - {Path(row['path']).name for row in manifest['files']}
    if missing:
        raise ThemeError('Theme model manifest is missing required assets: ' + ', '.join(sorted(missing)))
    if declared != requirements_for(package / 'recipes.json'):
        raise ThemeError('Theme renderer requirements differ from its workflows')

def declared_hosts(files: dict[str, bytes]) -> list[str]:
    """"""
    from installer.managed.models import _installer
    validator = _installer()
    try:
        document = validator.validate_manifest(_json(files['install.json']))
    except validator.InstallError as exc:
        raise ThemeError(f'The theme model manifest is not valid: {exc}') from None
    return sorted(validator.declared_origin_hosts(document))

def _consent(files: dict[str, bytes], accepted_hosts, model_budget) -> dict:
    """"""
    declared = declared_hosts(files)
    accepted = sorted(set(accepted_hosts or ()))
    if set(accepted) - set(declared):
        raise ThemeError('Only hosts this theme declares can be accepted: ' + ', '.join(sorted(set(accepted) - set(declared))))
    unconfirmed = sorted(set(declared) - set(accepted))
    if unconfirmed:
        raise ThemeError('This theme downloads its model files from ' + ', '.join(unconfirmed)
                         + '. Accept each host to install it; nothing was installed.')
    if model_budget is not None and (isinstance(model_budget, bool) or not isinstance(model_budget, (int, float))
                                     or not 0 < float(model_budget) <= 50):
        raise ThemeError('The model budget must be a positive amount of dollars, at most 50.')
    return {'hosts': accepted, 'model_budget': float(model_budget) if model_budget is not None else None}

def _refuse_collisions(data_root: Path, registry: dict, gid: str, files: dict[str, bytes]) -> None:
    """"""
    rows = {str(row['path']).casefold(): row for row in _json(files['install.json']).get('files', [])}
    for other, receipt in registry['themes'].items():
        if other == gid:
            continue
        theirs = _json(_safe_file(package_roots_for(data_root, other, receipt['digest']) / 'install.json'))
        for row in theirs.get('files', []):
            mine = rows.get(str(row['path']).casefold())
            if mine and (mine.get('sha256'), mine.get('bytes')) != (row.get('sha256'), row.get('bytes')):
                raise ThemeError(f"{row['path']} is already installed by the {other} theme with different bytes; "
                                 "use a unique filename")

def install_bundle(source: Path, data_root: Path, expected_sha256: str,
                   *, validator: Callable[[Path], None] | None = None,
                   accepted_hosts=(), model_budget: float | None = None) -> dict:
    """"""
    manifest, files = inspect_bundle(Path(source), expected_sha256)
    gid = manifest['id']
    if gid == 'rpg':
        raise ThemeError('RPG is application-owned; update it through the application release')
    consent = _consent(files, accepted_hosts, model_budget)
    store = _store(data_root)
    with store.transaction():
        registry = installed(data_root)
        _refuse_collisions(data_root, registry, gid, files)
        destination = _release(data_root, gid, expected_sha256)
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if destination.exists():
            inspect_bundle(destination / gid, expected_sha256)
            (validator or _validate_staged)(destination / gid)
        else:
            with tempfile.TemporaryDirectory(prefix='.staging-', dir=destination.parent) as temporary:
                package = Path(temporary) / gid
                package.mkdir(mode=0o700)
                for name, raw in files.items():
                    path = package / name
                    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    with path.open('xb') as stream:
                        stream.write(raw)
                        stream.flush()
                        os.fsync(stream.fileno())
                    path.chmod(0o600)
                inspect_bundle(package, expected_sha256)
                (validator or _validate_staged)(package)
                replace_file(temporary, destination)
        previous = registry['themes'].get(gid)
        receipt = {'id': gid, 'version': manifest['version'], 'digest': expected_sha256,
                   'previous_digest': previous.get('digest') if previous else None, 'consent': consent}
        if previous and previous['digest'] == expected_sha256:
            receipt = {**previous, 'consent': consent}
        registry['themes'][gid] = receipt
        store.write('themes.json', registry)
        return receipt
