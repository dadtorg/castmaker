""""""
from __future__ import annotations

import hashlib
import io
import json
import re
from pathlib import Path, PurePosixPath
import struct
import zlib

SOURCE_DIRS = ('docs/src/content/docs/', 'docs/src/components/', 'docs/src/styles/', 'docs/public/')
SOURCE_FILES = {
    'docs/package.json', 'docs/package-lock.json', 'docs/astro.config.mjs',
    'docs/tsconfig.json', 'docs/src/content.config.ts', 'docs/README.md',
    'docs/managed-installation.md', 'docs/local-comfy.md', 'docs/themes.md', 'docs/public-release.md',
    *(f'docs/scripts/{name}' for name in ('content.mjs', 'prepare.mjs', 'build.mjs', 'check-bundle.mjs',
                                      'link-check.mjs', 'content.test.mjs')),
}
BUNDLE = 'server/static/docs'
SOURCE_IMAGES = 'docs/assets/screenshots'
CAPTURED_FROM = {'example-library', 'example-renders'}
TEXT_ASSETS = {'.html', '.js', '.mjs', '.css', '.json', '.svg', '.txt', '.xml'}

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def safe_file(root: Path, name: str) -> Path:
    path = PurePosixPath(name)
    if not name or '\\' in name or path.is_absolute() or any(p in ('', '.', '..') or p.startswith('.') for p in name.split('/')):
        raise ValueError('Unsafe documentation path')
    target = root / name
    current = root
    for part in path.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('Symlink in documentation artifact')
    if not target.is_file() or not target.resolve().is_relative_to(root.resolve()):
        raise ValueError('Missing documentation file')
    return target

def source_allowed(name: str) -> bool:
    if name in SOURCE_FILES:
        return True
    if name.startswith(SOURCE_DIRS) and Path(name).suffix in {'.md', '.astro', '.css', '.js', '.svg'}:
        return True
    return name == f'{SOURCE_IMAGES}/manifest.json' or (name.startswith(f'{SOURCE_IMAGES}/') and Path(name).suffix == '.png')

def validate_png(data: bytes, expected: dict) -> None:
    """"""
    if len(data) > 16 * 1024 * 1024 or not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('Invalid documentation screenshot')
    offset, ended, dimensions = 8, False, None
    allowed = {b'IHDR', b'IDAT', b'IEND', b'PLTE', b'tRNS', b'sRGB', b'gAMA', b'cHRM'}
    while offset < len(data):
        if ended or offset + 12 > len(data):
            raise ValueError('Unexpected screenshot payload')
        size = struct.unpack('>I', data[offset:offset + 4])[0]
        kind = data[offset + 4:offset + 8]
        end = offset + 12 + size
        if kind not in allowed or end > len(data):
            raise ValueError('Screenshot metadata or invalid chunk')
        payload = data[offset + 8:offset + 8 + size]
        crc = struct.unpack('>I', data[offset + 8 + size:end])[0]
        if zlib.crc32(kind + payload) & 0xffffffff != crc:
            raise ValueError('Invalid screenshot checksum')
        if kind == b'IHDR':
            if offset != 8 or size != 13 or dimensions is not None:
                raise ValueError('Invalid screenshot header')
            dimensions = struct.unpack('>II', payload[:8])
        if kind == b'IEND':
            if size:
                raise ValueError('Invalid screenshot trailer')
            ended = True
        offset = end
    if not ended or dimensions is None or not all(0 < x <= 8192 for x in dimensions) or dimensions[0] * dimensions[1] > 16_000_000:
        raise ValueError('Screenshot dimensions exceed bounds')
    if dimensions != (expected.get('width'), expected.get('height')) or sha(data) != expected.get('sha256'):
        raise ValueError('Screenshot does not match its review manifest')
    from PIL import Image
    with Image.open(io.BytesIO(data)) as image:
        image.verify()
    with Image.open(io.BytesIO(data)) as image:
        image.load()

def screenshots(root: Path, prefix: str) -> dict[str, dict]:
    folder = root / prefix
    manifest_path = folder / 'manifest.json'
    if not manifest_path.exists():
        if folder.exists() and any(folder.iterdir()):
            raise ValueError('Screenshot review manifest is missing')
        return {}
    manifest = json.loads(safe_file(root, f'{prefix}/manifest.json').read_text())
    if manifest.get('schema') != 1 or not isinstance(manifest.get('screenshots'), dict):
        raise ValueError('Invalid screenshot review manifest')
    approved = {}
    for name, entry in manifest['screenshots'].items():
        if '/' in name or Path(name).suffix != '.png' or not isinstance(entry, dict):
            raise ValueError('Invalid screenshot entry')
        captured = entry.get('captured_from')
        if not entry.get('caption') or not entry.get('source') or (entry.get('fixture') is not True and captured not in CAPTURED_FROM):
            raise ValueError('Screenshot capture provenance is missing')
        renders = entry.get('example_renders')
        if captured and renders is None:
            raise ValueError('Example render provenance is invalid')
        if renders is not None and (not isinstance(renders, dict) or not renders or not all(
                re.fullmatch(r'example-[a-z0-9-]+\.jpg', name) and re.fullmatch(r'[0-9a-f]{64}', str(digest))
                for name, digest in renders.items())):
            raise ValueError('Example render provenance is invalid')
        path = f'{prefix}/{name}'
        validate_png(safe_file(root, path).read_bytes(), entry)
        approved[path] = entry
    actual = {p.name for p in folder.iterdir() if p.name != 'manifest.json'}
    if actual != set(manifest['screenshots']):
        raise ValueError('Unreviewed screenshot asset')
    return approved

def validate_bundle(root: Path, *, check_sources: bool = True) -> dict:
    folder = root / BUNDLE if (root / BUNDLE).is_dir() else root
    manifest = json.loads(safe_file(folder, 'manifest.json').read_text())
    if manifest.get('schema') != 1 or manifest.get('base') != '/docs/' or not isinstance(manifest.get('files'), dict) or not isinstance(manifest.get('inputs'), dict):
        raise ValueError('Invalid documentation build manifest')
    if not {'index.html', 'search-index.json', 'user-guide/index.html'} <= set(manifest['files']):
        raise ValueError('Documentation site is incomplete')
    if not SOURCE_FILES <= set(manifest['inputs']):
        raise ValueError('Documentation source inventory is incomplete')
    approved = screenshots(folder, 'assets/screenshots')
    names = set()
    for path in folder.rglob('*'):
        if path.is_symlink():
            raise ValueError('Symlink in documentation bundle')
        if path.is_file() and path != folder / 'manifest.json':
            names.add(path.relative_to(folder).as_posix())
    if names != set(manifest['files']):
        raise ValueError('Documentation bundle inventory changed')
    for name, expected in manifest['files'].items():
        data = safe_file(folder, name).read_bytes()
        if not isinstance(expected, dict) or len(data) != expected.get('bytes') or sha(data) != expected.get('sha256'):
            raise ValueError('Documentation output changed')
        if name in approved:
            continue
        if Path(name).suffix not in TEXT_ASSETS or b'\x00' in data:
            raise ValueError('Unreviewed documentation binary')
        data.decode('utf-8')
    for name, expected in manifest['inputs'].items():
        if not source_allowed(name):
            raise ValueError('Documentation source path is outside its allowed scope')
        if check_sources and sha(safe_file(root, name).read_bytes()) != expected:
            raise ValueError('Documentation source changed; rebuild the local site')
    if check_sources:
        actual = set(SOURCE_FILES)
        for prefix in SOURCE_DIRS:
            for path in (root / prefix).rglob('*'):
                if path.is_symlink():
                    raise ValueError('Symlink in documentation source')
                if path.is_file():
                    actual.add(path.relative_to(root).as_posix())
        source_images = screenshots(root, SOURCE_IMAGES)
        actual.update(source_images)
        if source_images:
            actual.add(f'{SOURCE_IMAGES}/manifest.json')
        if actual != set(manifest['inputs']):
            raise ValueError('Documentation source inventory changed; rebuild the local site')
        for name, entry in source_images.items():
            if approved.get('assets/screenshots/' + Path(name).name) != entry:
                raise ValueError('Packaged screenshot provenance differs from its source')
    return manifest

def export_files(root: Path) -> set[str]:
    manifest = validate_bundle(root)
    return set(manifest['inputs']) | {f'{BUNDLE}/{p}' for p in manifest['files']} | {f'{BUNDLE}/manifest.json'}

def approved_images(root: Path) -> dict[str, dict]:
    result = {}
    if (root / BUNDLE / 'manifest.json').exists():
        validate_bundle(root)
        result.update(screenshots(root, SOURCE_IMAGES))
        result.update(screenshots(root, f'{BUNDLE}/assets/screenshots'))
    elif (root / 'manifest.json').exists():
        candidate = json.loads((root / 'manifest.json').read_text())
        if candidate.get('base') == '/docs/':
            validate_bundle(root, check_sources=False)
            result.update(screenshots(root, 'assets/screenshots'))
    return result
