"""Theme updates.

A theme may ship `updates.json`: `{"schema": 1, "feed": "https://…/latest.json"}`. The address lives in the
theme, so Castmaker names no publisher's site. The feed describes the theme the publisher offers today:

    {"schema": 1, "id": "<theme id>", "version": "1.1.0", "label": "…",
     "theme_sha256": "<sha256 of its theme.json>", "zip_sha256": "<sha256 of the zip>",
     "bytes": 123456, "download": "https://<same host as the feed>/…"}

An update is offered when the feed's theme differs from the installed one. It downloads only when the
publisher list names its manifest digest: the list in this checkout, or the same file on the main branch
of the GitHub repository this checkout was cloned from, so a theme released after the last pull is still
trusted. A checkout with no GitHub remote trusts its own list only. Anything
missing, malformed or unlisted refuses the update; the installed theme stays as it is.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from installer import themes

FEED_FILE = 'updates.json'
CHECKOUT = Path(__file__).resolve().parents[2]
PUBLISHER_PATH = 'installer/themes/publisher.json'
CHECK_EVERY = 6 * 3600
TIMEOUT = 20
MAX_FEED = 16_000
MAX_PUBLISHER = 64_000
USER_AGENT = 'Castmaker theme updates'

_lock = threading.Lock()
_checked: dict[str, tuple[float, dict]] = {}
_remote: tuple[float, frozenset[str]] = (0.0, frozenset())


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def _https(url: object) -> str:
    text = str(url or '').strip()
    parts = urlsplit(text)
    if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password or parts.fragment:
        raise themes.ThemeError('A theme update address must be a plain https address.')
    return text


def _get(url: str, limit: int) -> bytes:
    request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Cache-Control': 'no-cache'})
    try:
        with _opener.open(request, timeout=TIMEOUT) as response:
            if response.status != 200:
                raise themes.ThemeError(f'The update address answered {response.status}.')
            raw = response.read(limit + 1)
    except urllib.error.HTTPError as exc:
        raise themes.ThemeError(f'The update address answered {exc.code}.') from None
    except (urllib.error.URLError, OSError, TimeoutError):
        raise themes.ThemeError('The update address could not be reached. Check the connection and try again.') from None
    if len(raw) > limit:
        raise themes.ThemeError('The update address sent more than an update can be.')
    return raw


def feed_address(package: Path) -> str | None:
    """The feed an installed theme names, or None when it names none."""
    path = Path(package) / FEED_FILE
    if not path.is_file():
        return None
    document = themes._json(themes._safe_file(path))
    if not isinstance(document, dict) or set(document) != {'schema', 'feed'} or document['schema'] != 1:
        raise themes.ThemeError(f'{FEED_FILE} must hold exactly a schema and a feed address.')
    return _https(document['feed'])


def read_feed(url: str, gid: str) -> dict:
    document = themes._json(_get(url, MAX_FEED))
    keys = {'schema', 'id', 'version', 'theme_sha256', 'zip_sha256', 'bytes', 'download'}
    if not isinstance(document, dict) or not keys <= set(document) or set(document) - keys - {'label'}:
        raise themes.ThemeError('The update address does not describe a theme release.')
    if document['schema'] != 1 or document['id'] != gid:
        raise themes.ThemeError('The update address describes another theme.')
    for key in ('theme_sha256', 'zip_sha256'):
        if not isinstance(document[key], str) or not themes._HASH.fullmatch(document[key]):
            raise themes.ThemeError('The update address gives an unreadable fingerprint.')
    size = document['bytes']
    if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= themes.MAX_ZIP:
        raise themes.ThemeError('The update address gives an impossible size.')
    if not isinstance(document['version'], str) or not re.fullmatch(r'[0-9A-Za-z.+-]{1,40}', document['version']):
        raise themes.ThemeError('The update address gives an unreadable version.')
    label = document.get('label', '')
    if not isinstance(label, str) or len(label) > 80:
        raise themes.ThemeError('The update address gives an unreadable name.')
    download = _https(document['download'])
    if urlsplit(download).hostname != urlsplit(url).hostname:
        raise themes.ThemeError('The update address points its download at another site.')
    return {**document, 'label': label, 'download': download}


def publisher_url() -> str | None:
    """The publisher list on the main branch of the GitHub repository this checkout's origin names."""
    try:
        config = (CHECKOUT / '.git' / 'config').read_text(encoding='utf-8')
    except OSError:
        return None
    section = re.search(r'\[remote "origin"\]([^\[]*)', config)
    url = re.search(r'^\s*url\s*=\s*(\S+)', section.group(1), re.M) if section else None
    found = re.search(r'github[\w.-]*[:/]([\w.-]+)/([\w.-]+?)(?:\.git)?/?$', url.group(1)) if url else None
    if not found:
        return None
    return f'https://raw.githubusercontent.com/{found.group(1)}/{found.group(2)}/main/{PUBLISHER_PATH}'


def remote_publisher(*, fresh: bool = False) -> frozenset[str]:
    """Digests the public repository's publisher list names today (cached; empty when unreachable)."""
    global _remote
    with _lock:
        seen, digests = _remote
        if not fresh and time.time() - seen < CHECK_EVERY and digests:
            return digests
    url = publisher_url()
    if url is None:
        return frozenset()
    try:
        document = json.loads(_get(url, MAX_PUBLISHER))
        found = document.get('theme_json_sha256') if isinstance(document, dict) else None
        digests = frozenset(one for one in found or () if isinstance(one, str) and themes._HASH.fullmatch(one))
    except (themes.ThemeError, ValueError):
        digests = frozenset()
    with _lock:
        _remote = (time.time(), digests)
    return digests


def trusted(digest: str) -> bool:
    """A manifest digest the publisher lists, here or on the public repository."""
    if digest in themes.publisher_digests():
        return True
    with _lock:
        return digest in _remote[1]


def _installed_package(data_root: Path, gid: str, receipt: dict) -> Path:
    return themes.package_roots_for(data_root, gid, receipt['digest'])


def check(data_root: Path, *, fresh: bool = False) -> dict[str, dict]:
    """Per installed theme that names a feed: what is installed, what is offered, whether it may install."""
    registry = themes.installed(data_root)
    answer: dict[str, dict] = {}
    for gid, receipt in registry['themes'].items():
        try:
            url = feed_address(_installed_package(data_root, gid, receipt))
        except themes.ThemeError as exc:
            answer[gid] = {'installed': receipt.get('version'), 'available': False, 'error': str(exc)}
            continue
        if url is None:
            continue
        key = f'{gid}:{receipt["digest"]}:{url}'
        with _lock:
            cached = _checked.get(key)
        if cached and not fresh and time.time() - cached[0] < CHECK_EVERY:
            answer[gid] = cached[1]
            continue
        row: dict = {'installed': receipt.get('version'), 'available': False, 'error': ''}
        try:
            feed = read_feed(url, gid)
            row.update({'version': feed['version'], 'label': feed['label'], 'bytes': feed['bytes']})
            if feed['theme_sha256'] != receipt['digest']:
                row['available'] = True
                row['trusted'] = feed['theme_sha256'] in themes.publisher_digests() or \
                    feed['theme_sha256'] in remote_publisher(fresh=fresh)
        except themes.ThemeError as exc:
            row['error'] = str(exc)
        with _lock:
            _checked[key] = (time.time(), row)
        answer[gid] = row
    return answer


def download(data_root: Path, gid: str, into: Path) -> tuple[Path, str]:
    """Fetch the offered release of `gid`, prove it, unpack it under `into`; returns its folder and digest."""
    registry = themes.installed(data_root)
    receipt = registry['themes'].get(gid)
    if not receipt:
        raise themes.ThemeError('That theme is not installed, so it has nothing to update.')
    url = feed_address(_installed_package(data_root, gid, receipt))
    if url is None:
        raise themes.ThemeError('That theme names no update address.')
    feed = read_feed(url, gid)
    digest = feed['theme_sha256']
    if digest == receipt['digest']:
        raise themes.ThemeError('That theme is already the latest release.')
    if digest not in themes.publisher_digests() and digest not in remote_publisher(fresh=True):
        raise themes.ThemeError('This release is not on the publisher list yet, so Castmaker will not install it. '
                                'Try again later.')
    raw = _get(feed['download'], feed['bytes'])
    if len(raw) != feed['bytes'] or hashlib.sha256(raw).hexdigest() != feed['zip_sha256']:
        raise themes.ThemeError('The download does not match its published fingerprint. Nothing was installed.')
    folder = themes.unpack_zip(raw, into)
    if hashlib.sha256(themes._safe_file(folder / 'theme.json')).hexdigest() != digest:
        raise themes.ThemeError('The downloaded theme does not match its published fingerprint. Nothing was installed.')
    themes.inspect_bundle(folder, digest)
    with _lock:
        _checked.clear()
    return folder, digest
