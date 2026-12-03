""""""
from pathlib import Path
import sys
from PIL import Image

path = Path(sys.argv[1])
with Image.open(path) as source:
    image = Image.frombytes("RGB", source.size, source.convert("RGB").tobytes())
image.save(path, format="PNG", optimize=True)
