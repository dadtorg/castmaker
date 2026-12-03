import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / 'docs/assets/screenshots'
GROUND = (22, 19, 17)
WIDTH, GAP = 1400, 8

def fit(path: Path, size: tuple[int, int]) -> Image.Image:
    image = Image.open(path).convert('RGB')
    scale = max(size[0] / image.width, size[1] / image.height)
    image = image.resize((round(image.width * scale), round(image.height * scale)), Image.Resampling.LANCZOS)
    left, top = (image.width - size[0]) // 2, (image.height - size[1]) // 2
    return image.crop((left, top, left + size[0], top + size[1]))

def single(folder: Path, name: str) -> Image.Image:
    size = Image.open(folder / name).size
    return fit(folder / name, (WIDTH, round(WIDTH * size[1] / size[0])))

def side_by_side(folder: Path, names: list[str]) -> Image.Image:
    first = Image.open(folder / names[0]).size
    cell_w = (WIDTH - GAP * (len(names) - 1)) // len(names)
    cell_h = round(cell_w * first[1] / first[0])
    canvas = Image.new('RGB', (WIDTH, cell_h), GROUND)
    for n, name in enumerate(names):
        canvas.paste(fit(folder / name, (cell_w, cell_h)), (n * (cell_w + GAP), 0))
    return canvas

def main() -> None:
    parser = argparse.ArgumentParser(description='Compose the README showcase from example renders.')
    parser.add_argument('--examples', required=True, type=Path)
    parser.add_argument('--opening', required=True, help='the wide set frame the README opens on')
    parser.add_argument('--opening-caption', required=True)
    parser.add_argument('--portrait', required=True)
    parser.add_argument('--armors', required=True, help='comma-separated')
    parser.add_argument('--armory-caption', required=True)
    parser.add_argument('--closing', required=True, help='a second wide set frame')
    parser.add_argument('--closing-caption', required=True)
    args = parser.parse_args()
    armors = args.armors.split(',')
    manifest_path = OUTPUT / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    source = 'tools/docs_capture/showcase.py'
    plans = [
        ('showcase.png', single(args.examples, args.opening), [args.opening], args.opening_caption),
        ('showcase-armory.png', side_by_side(args.examples, [args.portrait, *armors]), [args.portrait, *armors], args.armory_caption),
        ('showcase-set.png', single(args.examples, args.closing), [args.closing], args.closing_caption),
    ]
    for name, image, used, caption in plans:
        path = OUTPUT / name
        image.save(path, 'PNG', optimize=True)
        data = path.read_bytes()
        manifest['screenshots'][name] = {
            'sha256': hashlib.sha256(data).hexdigest(), 'width': image.width, 'height': image.height,
            'caption': caption, 'source': source,
            'source_sha256': hashlib.sha256((ROOT / source).read_bytes()).hexdigest(),
            'captured_from': 'example-renders',
            'example_renders': dict(sorted((f'example-{digest[:12]}.jpg', digest) for digest in
                                           (hashlib.sha256((args.examples / one).read_bytes()).hexdigest() for one in used))),
        }
    manifest['screenshots'] = dict(sorted(manifest['screenshots'].items()))
    manifest_path.write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps({name: [image.width, image.height, (OUTPUT / name).stat().st_size] for name, image, _, _ in plans}))

if __name__ == '__main__':
    main()
