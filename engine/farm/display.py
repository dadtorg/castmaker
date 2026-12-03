""""""
from __future__ import annotations
import io
from pathlib import Path
from PIL import Image, ImageOps
QUALITY = 95
SUBSAMPLING = 0
EXT = '.jpg'
_SAVE_ARGS = {'format': 'JPEG', 'quality': QUALITY, 'subsampling': SUBSAMPLING, 'optimize': True, 'progressive': True}

def encode(source: Path) -> bytes:
    with Image.open(source) as im:
        im = ImageOps.exif_transpose(im)
        icc = im.info.get('icc_profile')
        if im.mode in ('RGBA', 'LA', 'PA') or 'transparency' in im.info:
            flat = Image.new('RGB', im.size, (255, 255, 255))
            flat.paste(im.convert('RGBA'), mask=im.convert('RGBA').split()[-1])
            im = flat
        else:
            im = im.convert('RGB')
        buffer = io.BytesIO()
        im.save(buffer, icc_profile=icc, **_SAVE_ARGS)
    return buffer.getvalue()
