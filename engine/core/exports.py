from __future__ import annotations
import io
import math
import re
import secrets
import threading
import time
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
PNG_KEEP = frozenset({b'IHDR', b'PLTE', b'IDAT', b'IEND', b'tRNS', b'gAMA', b'cHRM', b'sRGB', b'iCCP', b'sBIT'})
JPEG_KEEP_APP = frozenset({224, 226, 238})
JPEG_COMMENT = 254
JPEG_SOS = 218
JPEG_EOI = 217

def _strip_png(data: bytes) -> bytes | None:
    if not data.startswith(PNG_SIGNATURE):
        return None
    kept = [PNG_SIGNATURE]
    pos, end = (len(PNG_SIGNATURE), len(data))
    while pos + 8 <= end:
        length = int.from_bytes(data[pos:pos + 4], 'big')
        kind = data[pos + 4:pos + 8]
        stop = pos + 12 + length
        if stop > end:
            return None
        if kind in PNG_KEEP:
            kept.append(data[pos:stop])
        pos = stop
        if kind == b'IEND':
            return b''.join(kept)
    return None

def _strip_jpeg(data: bytes) -> bytes | None:
    if not data.startswith(b'\xff\xd8'):
        return None
    kept = [b'\xff\xd8']
    pos, end = (2, len(data))
    while pos + 2 <= end:
        if data[pos] != 255:
            return None
        marker = data[pos + 1]
        if marker in (JPEG_SOS, JPEG_EOI):
            kept.append(data[pos:])
            return b''.join(kept)
        if pos + 4 > end:
            return None
        length = int.from_bytes(data[pos + 2:pos + 4], 'big')
        stop = pos + 2 + length
        if length < 2 or stop > end:
            return None
        drop = marker == JPEG_COMMENT or (224 <= marker <= 239 and marker not in JPEG_KEEP_APP)
        if not drop:
            kept.append(data[pos:stop])
        pos = stop
    return None

def _strip_by_reencode(source: Path) -> bytes:
    with Image.open(source) as im:
        im.load()
        clean = Image.new(im.mode, im.size)
        clean.paste(im)
        fmt = (im.format or 'PNG').upper()
    buffer = io.BytesIO()
    if fmt == 'WEBP':
        clean.save(buffer, 'WEBP', lossless=True)
    elif fmt in ('JPEG', 'JPG'):
        clean.save(buffer, 'JPEG', quality=95, subsampling=0)
    else:
        clean.save(buffer, 'PNG', optimize=False)
    return buffer.getvalue()

def strip_metadata(source: Path) -> bytes:
    data = source.read_bytes()
    suffix = source.suffix.lower()
    if suffix == '.png':
        stripped = _strip_png(data)
    elif suffix in ('.jpg', '.jpeg'):
        stripped = _strip_jpeg(data)
    else:
        stripped = None
    return stripped if stripped is not None else _strip_by_reencode(source)

def has_metadata(data: bytes) -> bool:
    with Image.open(io.BytesIO(data)) as im:
        carried = set(im.info) - {'transparency', 'gamma', 'chromaticity', 'srgb', 'icc_profile', 'dpi', 'jfif', 'jfif_version', 'jfif_unit', 'jfif_density', 'adobe', 'adobe_transform', 'progressive', 'progression', 'loop', 'background'}
    return bool(carried)
SHEET_CELL = 420
SHEET_COLUMNS = 5
SHEET_GAP = 18
SHEET_PAD = 34
SHEET_CAPTION = 28
SHEET_BG = (20, 17, 14)
SHEET_INK = (239, 231, 219)
SHEET_DIM = (140, 133, 124)
_SERIF_ITALIC = ('/System/Library/Fonts/Supplemental/Georgia Italic.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf', '/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf')
_SERIF = ('/System/Library/Fonts/Supplemental/Georgia.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf', '/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf')
_MONO = ('/System/Library/Fonts/Supplemental/Courier New.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf', '/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf')
AnyFont = ImageFont.FreeTypeFont | ImageFont.ImageFont

def _face(candidates: tuple[str, ...], size: int) -> AnyFont:
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)
_FOLD = {'—': '-', '–': '-', '‒': '-', '‑': '-', '‘': "'", '’': "'", '“': '"', '”': '"', '…': '...', '•': '*', '·': '-', '×': 'x', '«': '"', '»': '"', '\xa0': ' ', '€': 'EUR'}

def _alternatives(char: str) -> tuple[str, ...]:
    tried = [char]
    folded = _FOLD.get(char)
    if folded is not None:
        tried.append(folded)
    stripped = ''.join((c for c in unicodedata.normalize('NFKD', char) if not unicodedata.combining(c)))
    if stripped and stripped != char:
        tried.append(stripped)
    return tuple(tried)

def _mask(font: AnyFont, char: str) -> bytes:
    return bytes(font.getmask(char))

def _tofu(font: AnyFont) -> bytes | None:
    try:
        return _mask(font, '\ufffe')
    except Exception:
        return None

def _draws(font: AnyFont, text: str, tofu: bytes) -> bool:
    try:
        return all((ch.isspace() or _mask(font, ch) != tofu for ch in text))
    except Exception:
        return False

def drawable(font: AnyFont, text: str) -> str:
    tofu = _tofu(font)
    if tofu is None:
        return text
    out = []
    for char in text:
        if char.isspace():
            out.append(char)
            continue
        out.append(next((alt for alt in _alternatives(char) if _draws(font, alt, tofu)), '?'))
    return ''.join(out)

def _text(draw: ImageDraw.ImageDraw, xy, message: str, font: AnyFont, **kw) -> None:
    draw.text(xy, drawable(font, message), font=font, **kw)

def frame_label(index: int, set_no: int | None) -> str:
    ordinal = f'{index + 1:02d}'
    return f'{set_no}-{ordinal}' if set_no else ordinal

def _badge(sheet: Image.Image, xy: tuple[int, int], text: str, font: AnyFont) -> None:
    draw = ImageDraw.Draw(sheet, 'RGBA')
    x, y = xy
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    pad_x, pad_y = (9, 6)
    box = (x, y, x + (right - left) + pad_x * 2, y + (bottom - top) + pad_y * 2)
    draw.rounded_rectangle(box, radius=6, fill=(12, 10, 9, 214))
    draw.text((x + pad_x - left, y + pad_y - top), text, font=font, fill=SHEET_INK)

def contact_sheet(frames: list[Path], title: str, set_no: int | None=None) -> bytes:
    thumbs: list[Image.Image] = []
    for path in frames:
        with Image.open(path) as im:
            im = im.convert('RGB')
            im.thumbnail((SHEET_CELL, SHEET_CELL), Image.Resampling.LANCZOS)
            thumbs.append(im.copy())
    columns = max(1, min(SHEET_COLUMNS, len(thumbs)))
    lines = math.ceil(len(thumbs) / columns)
    cell_w = max((t.width for t in thumbs), default=SHEET_CELL)
    cell_h = max((t.height for t in thumbs), default=SHEET_CELL)
    head = 104
    width = SHEET_PAD * 2 + columns * cell_w + (columns - 1) * SHEET_GAP
    height = SHEET_PAD * 2 + head + lines * (cell_h + SHEET_CAPTION) + max(0, lines - 1) * SHEET_GAP
    sheet = Image.new('RGB', (width, height), SHEET_BG)
    draw = ImageDraw.Draw(sheet)
    if set_no:
        _text(draw, (SHEET_PAD, SHEET_PAD), f'#{set_no}', _face(_MONO, 38), fill=SHEET_INK)
        _text(draw, (SHEET_PAD, SHEET_PAD + 48), title, _face(_SERIF, 26), fill=SHEET_DIM)
    else:
        _text(draw, (SHEET_PAD, SHEET_PAD), title, _face(_SERIF, 34), fill=SHEET_INK)
    _text(draw, (width - SHEET_PAD, SHEET_PAD + 6), f'{len(thumbs)} FRAMES', _face(_MONO, 16), fill=SHEET_DIM, anchor='rt')
    rule = SHEET_PAD + head - 12
    draw.line([(SHEET_PAD, rule), (width - SHEET_PAD, rule)], fill=(48, 43, 38))
    caption = _face(_MONO, 16)
    stamp = _face(_MONO, 20)
    for index, thumb in enumerate(thumbs):
        column, line = (index % columns, index // columns)
        x = SHEET_PAD + column * (cell_w + SHEET_GAP)
        y = SHEET_PAD + head + line * (cell_h + SHEET_CAPTION + SHEET_GAP)
        left = x + (cell_w - thumb.width) // 2
        top = y + (cell_h - thumb.height) // 2
        sheet.paste(thumb, (left, top))
        _badge(sheet, (left + 8, top + 8), f'{index + 1:02d}', stamp)
        _text(draw, (x, y + cell_h + 6), frame_label(index, set_no), caption, fill=SHEET_DIM)
    buffer = io.BytesIO()
    sheet.save(buffer, 'JPEG', quality=88, optimize=True, progressive=True)
    return buffer.getvalue()
POLA_W, POLA_H = (560, 736)
POLA_PAD = 30
POLA_CAPTION = 132
POLA_PAPER = (242, 237, 228)
POLA_NAME = (42, 36, 30)
POLA_SUB = (138, 129, 119)
POLA_GROUND = (22, 19, 17)
POLA_MARGIN = 34
_ANGLES = (-1.4, 0.8, -0.6, 1.2)

def wall_angle(card_id: str) -> float:
    code = ord(card_id[5]) if len(card_id) > 5 else 0
    return _ANGLES[abs(code) % len(_ANGLES)]

def _cover(source: Path, width: int, height: int) -> Image.Image:
    with Image.open(source) as im:
        im = ImageOps.exif_transpose(im).convert('RGB')
        return ImageOps.fit(im, (width, height), Image.Resampling.LANCZOS)

def polaroid(render: Path | None, name: str, subtitle: str, seed: str) -> Image.Image:
    paper = Image.new('RGB', (POLA_W + POLA_PAD * 2, POLA_H + POLA_PAD + POLA_CAPTION), POLA_PAPER)
    if render is not None:
        paper.paste(_cover(render, POLA_W, POLA_H), (POLA_PAD, POLA_PAD))
    else:
        ImageDraw.Draw(paper).rectangle([POLA_PAD, POLA_PAD, POLA_PAD + POLA_W, POLA_PAD + POLA_H], fill=(225, 219, 209))
    draw = ImageDraw.Draw(paper)
    centre = paper.width // 2
    baseline = POLA_PAD + POLA_H + 30
    _text(draw, (centre, baseline), name, _face(_SERIF_ITALIC, 38), fill=POLA_NAME, anchor='mt')
    if subtitle:
        _text(draw, (centre, baseline + 52), subtitle.upper(), _face(_MONO, 19), fill=POLA_SUB, anchor='mt')
    return paper.convert('RGBA').rotate(wall_angle(seed), resample=Image.Resampling.BICUBIC, expand=True, fillcolor=(0, 0, 0, 0))

def _drop_shadow(tilted: Image.Image) -> Image.Image:
    shadow = Image.new('RGBA', tilted.size, (0, 0, 0, 0))
    shadow.paste((0, 0, 0, 128), (0, 0), tilted.split()[3])
    return shadow.filter(ImageFilter.GaussianBlur(11))

def polaroid_jpeg(pola: Image.Image) -> bytes:
    ground = Image.new('RGB', (pola.width + POLA_MARGIN * 2, pola.height + POLA_MARGIN * 2), POLA_GROUND)
    ground.paste(_drop_shadow(pola), (POLA_MARGIN, POLA_MARGIN + 9), _drop_shadow(pola))
    ground.paste(pola, (POLA_MARGIN, POLA_MARGIN), pola)
    buffer = io.BytesIO()
    ground.save(buffer, 'JPEG', quality=90, optimize=True, progressive=True)
    return buffer.getvalue()

def wall_columns(count: int, cell_w: int, cell_h: int) -> int:
    if count <= 1:
        return 1
    ideal = round(math.sqrt(count * cell_h / max(1, cell_w)))
    return max(2, min(12, min(count, ideal)))

def polaroid_wall(polas: list[Image.Image], title: str) -> bytes:
    if not polas:
        raise ValueError('a wall with nothing on it')
    columns = wall_columns(len(polas), max((p.width for p in polas)), max((p.height for p in polas)))
    lines = math.ceil(len(polas) / columns)
    cell_w = max((p.width for p in polas))
    cell_h = max((p.height for p in polas))
    lift = 28
    head = 96
    width = SHEET_PAD * 2 + columns * cell_w + (columns - 1) * SHEET_GAP
    height = SHEET_PAD * 2 + head + lines * cell_h + max(0, lines - 1) * SHEET_GAP + lift
    sheet = Image.new('RGB', (width, height), POLA_GROUND)
    draw = ImageDraw.Draw(sheet)
    _text(draw, (SHEET_PAD, SHEET_PAD), title, _face(_SERIF, 42), fill=SHEET_INK)
    _text(draw, (SHEET_PAD, SHEET_PAD + 54), f'{len(polas)} CARDS', _face(_MONO, 18), fill=SHEET_DIM)
    for index, pola in enumerate(polas):
        column, line = (index % columns, index // columns)
        x = SHEET_PAD + column * (cell_w + SHEET_GAP) + (cell_w - pola.width) // 2
        y = SHEET_PAD + head + line * (cell_h + SHEET_GAP) + (cell_h - pola.height) // 2 + (lift if index % 2 else 0)
        shadow = _drop_shadow(pola)
        sheet.paste(shadow, (x, y + 9), shadow)
        sheet.paste(pola, (x, y), pola)
    buffer = io.BytesIO()
    sheet.save(buffer, 'JPEG', quality=86, optimize=True, progressive=True)
    return buffer.getvalue()

def slug(title: str, fallback: str='set') -> str:
    cleaned = re.sub('[^a-z0-9]+', '-', title.lower()).strip('-')
    return cleaned[:60] or fallback

def set_folder(title: str, set_no: int | None) -> str:
    name = slug(title)
    return f'{set_no}-{name}' if set_no else name
UNLABELLED_PREFIX = 'zz_unlabelled_'

def label_prefix(rank: int | None, name: str | None) -> str:
    if rank is None:
        return UNLABELLED_PREFIX
    return f"{rank + 1:02d}_{slug(name or '', fallback='label')}_"

def build_zip(destination: Path, title: str, frames: list[Path], set_no: int | None=None, prefixes: list[str] | None=None) -> Path:
    folder = set_folder(title, set_no)
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_STORED) as archive:
        for index, path in enumerate(frames):
            stem = frame_label(index, set_no) if set_no else f'{folder}_{index + 1:02d}'
            head = prefixes[index] if prefixes else ''
            archive.writestr(f'{folder}/{head}{stem}{path.suffix.lower()}', strip_metadata(path))
        if frames:
            archive.writestr(f'{folder}/{folder}_contact-sheet.jpg', contact_sheet(frames, title, set_no))
    return destination
STAGE_TTL_SECONDS = 30 * 60

@dataclass(frozen=True)
class Staged:
    path: Path
    filename: str
    count: int
    made_at: float
_STAGED: dict[str, Staged] = {}
_STAGE_LOCK = threading.Lock()

def _sweep(now: float) -> None:
    for token, item in list(_STAGED.items()):
        if now - item.made_at > STAGE_TTL_SECONDS:
            _STAGED.pop(token, None)
            item.path.unlink(missing_ok=True)

def stage(path: Path, filename: str, count: int) -> str:
    now = time.time()
    token = secrets.token_urlsafe(18)
    with _STAGE_LOCK:
        _sweep(now)
        _STAGED[token] = Staged(path, filename, count, now)
    return token

def claim(token: str) -> Staged | None:
    with _STAGE_LOCK:
        return _STAGED.pop(token, None)

@dataclass(frozen=True)
class CardPrint:
    id: str
    name: str
    subtitle: str
    render: Path | None

def build_card_zip(destination: Path, title: str, cards: list[CardPrint]) -> Path:
    name = slug(title, 'cards')
    with zipfile.ZipFile(destination, 'w', zipfile.ZIP_STORED) as archive:
        polas: list[Image.Image] = []
        for index, card in enumerate(cards, start=1):
            pola = polaroid(card.render, card.name, card.subtitle, card.id)
            polas.append(pola)
            archive.writestr(f'{name}/{index:02d}_{slug(card.name, card.id)}.jpg', polaroid_jpeg(pola))
        if polas:
            archive.writestr(f'{name}/{name}_wall.jpg', polaroid_wall(polas, title))
    return destination
