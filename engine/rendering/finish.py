from __future__ import annotations
import io
from typing import TYPE_CHECKING, Any
from PIL import Image, ImageFilter
if TYPE_CHECKING:
    import numpy as np
    from numpy import ndarray as NDArray
else:
    np = None

def _numpy() -> None:
    global np
    if np is None:
        import numpy
        np = numpy
FINISHES: dict[str, dict[str, Any]] = {'finc-v1': {'curve': {'black_lift': 0.035, 'shoulder': 0.82}, 'halation': {'threshold': 0.78, 'radius_frac': 0.012, 'strength': 0.18, 'tint': (1.0, 0.45, 0.25)}, 'fringe': {'scale': 0.0012}, 'vignette': {'strength': 0.14}, 'grain': {'sigma': 0.022, 'size_px': 1.1}}}

class FinishError(ValueError):
    pass

def known(name: str) -> bool:
    return name in FINISHES

def _f(im: Image.Image) -> NDArray:
    return np.asarray(im, dtype=np.float32) / 255.0

def _u8(a: NDArray) -> Image.Image:
    return Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8))

def _curve(a: NDArray, s: dict) -> NDArray:
    a = s['black_lift'] + (1 - s['black_lift']) * a
    k = s['shoulder']
    return np.where(a > k, k + (1 - k) * np.tanh((a - k) / (1 - k)), a)

def _halation(a: NDArray, s: dict) -> NDArray:
    lum = a @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    mask = np.clip((lum - s['threshold']) / (1 - s['threshold']), 0, 1)
    glow = _f(_u8(mask).filter(ImageFilter.GaussianBlur(max(1, int(a.shape[1] * s['radius_frac'])))))
    return 1 - (1 - a) * (1 - s['strength'] * glow[..., None] * np.array(s['tint'], np.float32))

def _fringe(a: NDArray, s: dict) -> NDArray:
    h, w, _ = a.shape
    out = a.copy()
    for ch, k in ((0, 1 + s['scale']), (2, 1 - s['scale'])):
        src = _u8(a[..., ch])
        nw, nh = (round(w * k), round(h * k))
        im = src.resize((nw, nh), Image.LANCZOS)
        if k > 1:
            l, t = ((nw - w) // 2, (nh - h) // 2)
            im = im.crop((l, t, l + w, t + h))
        else:
            src.paste(im, ((w - nw) // 2, (h - nh) // 2))
            im = src
        out[..., ch] = _f(im)
    return out

def _vignette(a: NDArray, s: dict) -> NDArray:
    h, w, _ = a.shape
    y, x = np.ogrid[-1:1:h * 1j, -1:1:w * 1j]
    d = np.clip(np.sqrt(x * x + y * y) / np.sqrt(2), 0, 1)
    return a * (1 - s['strength'] * d[..., None] ** 2.2)

def _grain(a: NDArray, s: dict, seed: int) -> NDArray:
    h, w, _ = a.shape
    n = np.random.default_rng(seed).normal(0, 1, (h, w)).astype(np.float32)
    n = _f(Image.fromarray(np.clip(n * 40 + 128, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(s['size_px'] * 0.5)))
    n = (n - n.mean()) / (n.std() + 1e-06)
    lum = a.mean(axis=2, keepdims=True)
    return a + s['sigma'] * n[..., None] * (4 * lum * (1 - lum))

def apply_array(img: Image.Image, name: str, seed: int) -> Image.Image:
    if name not in FINISHES:
        raise FinishError(f"unknown finish {name!r}; known: {', '.join(sorted(FINISHES))}")
    _numpy()
    s = FINISHES[name]
    a = _f(img.convert('RGB'))
    a = _curve(a, s['curve'])
    a = _halation(a, s['halation'])
    a = _fringe(a, s['fringe'])
    a = _vignette(a, s['vignette'])
    a = _grain(a, s['grain'], seed)
    return _u8(a)

def apply(png: bytes, name: str, seed: int) -> bytes:
    out = io.BytesIO()
    apply_array(Image.open(io.BytesIO(png)), name, seed & 4294967295).save(out, format='PNG')
    return out.getvalue()
