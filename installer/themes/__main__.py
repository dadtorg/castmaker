""""""
import argparse
import hashlib
import json
from pathlib import Path
from . import ThemeError, canonical, create_manifest, install_bundle, installed

def main():
    parser = argparse.ArgumentParser(description='Install a trusted data-only Castmaker theme bundle')
    sub = parser.add_subparsers(dest='command', required=True)
    publish = sub.add_parser('manifest', help='Publisher: hash the release JSON files')
    publish.add_argument('bundle', type=Path)
    install = sub.add_parser('install')
    install.add_argument('bundle', type=Path)
    install.add_argument('--sha256', required=True, help='Trusted publisher manifest hash')
    install.add_argument('--data-root', required=True, type=Path)
    install.add_argument('--accept-host', action='append', default=[],
                         help='A download host the theme declares, accepted for its model files (repeat per host)')
    install.add_argument('--model-budget', type=float, default=None,
                         help='Dollars the server may spend putting this theme\'s model files on the managed drive, without asking again')
    listing = sub.add_parser('list')
    listing.add_argument('--data-root', required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'manifest':
            raw = canonical(create_manifest(args.bundle)) + b'\n'
            path = args.bundle / 'theme.json'
            with path.open('xb') as stream:
                stream.write(raw)
            print(json.dumps({'sha256': hashlib.sha256(raw).hexdigest()}))
        elif args.command == 'install':
            import engine
            engine.configure(data_dir=args.data_root.resolve() / 'studio',
                             packages_dir=Path(__file__).resolve().parents[2] / 'packages')
            print(json.dumps(install_bundle(args.bundle, args.data_root, args.sha256,
                                             accepted_hosts=args.accept_host, model_budget=args.model_budget)))
        else:
            print(json.dumps(installed(args.data_root)))
    except (ThemeError, OSError, ValueError) as exc:
        parser.exit(2, f'Theme installation stopped: {exc}\n')

if __name__ == '__main__':
    main()
