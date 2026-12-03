""""""
from __future__ import annotations

import argparse
import ast
import hashlib
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tokenize
import zipfile

import yaml

HERE = Path(__file__).resolve().parent
BLOCKED_NAMES = {'.git', '.hg', '.svn', '.DS_Store', '.env', 'id_rsa', 'id_ed25519'}
TEXT_SUFFIXES = {'.py', '.ts', '.tsx', '.mjs', '.json', '.yaml', '.yml', '.css', '.sql', '.sh', '.cmd', '.bat', '.ps1', '.md', '.toml', '.lock', '.html', '.example', '.txt'}
PATTERNS = {
    'private-key': r'-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----',
    'credential': r'\b(?:gh[pousr]_[A-Za-z0-9]{25,}|github_pat_[A-Za-z0-9_]{35,}|sk-[A-Za-z0-9_-]{25,}|AKIA[A-Z0-9]{16})\b',
    'credential-url': r'https?://[^\s/"\']+:[^\s/@"\']+@',
    'machine-home': r'(?:/[U]sers/|/[h]ome/|[A-Za-z]:\\Users\\)[^\s/\\"\']+',
    'email': r'\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b',
}

def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def python_public(text: str) -> str:
    """"""
    tree = ast.parse(text)
    lines = text.split('\n')
    lines = [line + '\n' for line in lines[:-1]] + lines[-1:]
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line))

    def offset(line, col, *, byte_column=False):
        if byte_column:
            col = len(lines[line - 1].encode('utf-8')[:col].decode('utf-8'))
        return starts[line - 1] + col

    edits = []
    protected = re.compile(r'copyright|license|SPDX|coding[:=]|type:\s*ignore|noqa|pragma:', re.I)
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        if token.type == tokenize.COMMENT and not protected.search(token.string) and not (token.start == (1, 0) and token.string.startswith('#!')):
            edits.append((offset(*token.start), offset(*token.end), ''))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                if not re.search(r'copyright|SPDX|licensed under', first.value.value, re.I):
                    edits.append((offset(first.lineno, first.col_offset, byte_column=True), offset(first.end_lineno, first.end_col_offset, byte_column=True), '""""""'))
    for start, end, replacement in sorted(edits, reverse=True):
        text = text[:start] + replacement + text[end:]

    def executable(source):
        parsed = ast.parse(source)
        for node in ast.walk(parsed):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
                first = node.body[0]
                if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                    first.value.value = ''
        return ast.dump(parsed, include_attributes=False)
    if executable(ast.unparse(tree)) != executable(text):
        raise ValueError('Python executable structure changed')
    compile(text, '<public-source>', 'exec')
    return re.sub(r'\n[ \t]*\n(?:[ \t]*\n)+', '\n\n', text).lstrip('\n')

_YAML_PROTECTED_TOKENS = (yaml.ScalarToken, yaml.AnchorToken, yaml.AliasToken, yaml.TagToken)
_YAML_KEEP_COMMENT = re.compile(r'copyright|license|SPDX', re.I)

def _yaml_strip_comments(text: str) -> str:
    """"""
    spans = sorted(
        (token.start_mark.index, token.end_mark.index)
        for token in yaml.scan(text)
        if isinstance(token, _YAML_PROTECTED_TOKENS) and token.end_mark.index > token.start_mark.index
    )
    out = []
    pos = 0
    length = len(text)
    remaining = iter(spans)
    current = next(remaining, None)
    while current is not None and current[0] < pos:
        current = next(remaining, None)
    while pos < length:
        if current is not None and current[0] <= pos:
            end = max(current[1], pos)
            out.append(text[pos:end])
            pos = end
            current = next(remaining, None)
            while current is not None and current[0] < pos:
                current = next(remaining, None)
            continue
        boundary = current[0] if current is not None else length
        newline = text.find('\n', pos, boundary)
        line_end = newline if newline != -1 else boundary
        line = text[pos:line_end]
        hash_at = line.find('#')
        if hash_at == -1 or _YAML_KEEP_COMMENT.search(line[hash_at:]):
            out.append(line)
        else:
            out.append(line[:hash_at].rstrip())
        pos = line_end
        if newline != -1:
            out.append('\n')
            pos += 1
    return ''.join(out)

def yaml_public(text: str) -> str:
    """Strip '#' comments from YAML; refuse rather than risk changing meaning.

    Document-start markers and license/SPDX comment lines are kept as-is. The
    stripped text is accepted only when it parses to the same data as the
    input; any parse failure, on either side, refuses the file.
    """
    try:
        before = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ValueError(f'YAML could not be parsed for comment removal: {error}') from error
    try:
        cleaned = _yaml_strip_comments(text)
        after = yaml.safe_load(cleaned)
    except yaml.YAMLError as error:
        raise ValueError(f'YAML comment removal produced unparsable output: {error}') from error
    if before != after:
        raise ValueError('YAML comment removal changed the document; refusing to export it unstripped')
    return cleaned

def scan_bytes(name: str, data: bytes, private_terms=(), *, fixture_path=None):
    """"""
    if data.startswith(b'PK\x03\x04') or Path(name).suffix.lower() in {'.zip', '.pyz'}:
        return scan_zip(name, data, private_terms)
    findings = []
    if any(part in BLOCKED_NAMES for part in Path(name).parts) or Path(name).suffix.lower() in {'.pem', '.key', '.db', '.sqlite', '.safetensors', '.png', '.jpg', '.zip', '.gz'}:
        findings.append({'path': name, 'line': 0, 'category': 'prohibited-file'})
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        return findings + [{'path': name, 'line': 0, 'category': 'unreviewed-binary'}]
    if '\x00' in text:
        findings.append({'path': name, 'line': 0, 'category': 'binary-content'})
    combined = name + '\n' + text
    reviewed = {
        ('tests/suites/operational_surfaces.py', 'credential-url', 'https://' + 'user:secret@'),
        ('tests/suites/readiness.py', 'credential-url', 'https://' + 'name:secret@'),
        ('tests/suites/readiness.py', 'email', 'secret' + '@render.test'),
        ('tests/suites/local_comfy.py', 'credential-url', 'http://' + 'user:secret@'),
        ('tests/suites/theme_readiness.py', 'machine-home', '/' + 'Users/private-person'),
    }
    for category, pattern in PATTERNS.items():
        for match in re.finditer(pattern, combined, re.I):
            value = match.group()
            if (fixture_path or name, category, value) in reviewed:
                continue
            if category == 'email' and value.lower().endswith(('@example.com', '@example.org', '@example.net')):
                continue
            
            if category == 'machine-home' and value.rsplit('/', 1)[-1].lower() in {'user', 'username', '<user>', '<username>'}:
                continue
            findings.append({'path': name, 'line': combined.count('\n', 0, match.start()), 'category': category})
    for term in private_terms:
        pattern = term if isinstance(term, re.Pattern) else re.compile(re.escape(term), re.I)
        for match in pattern.finditer(combined):
            findings.append({'path': name, 'line': combined.count('\n', 0, match.start()), 'category': 'private-term'})
    for match in re.finditer(r'(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])', combined):
        try:
            address = ipaddress.ip_address(match.group())
        except ValueError:
            continue
        if address.is_loopback or address.is_unspecified or any(address in ipaddress.ip_network(block) for block in ('192.0.2.0/24', '198.51.100.0/24', '203.0.113.0/24')):
            continue
        findings.append({'path': name, 'line': combined.count('\n', 0, match.start()), 'category': 'nonexample-ip'})
    return findings

def scan_zip(name: str, data: bytes, private_terms=()):
    findings = []
    payload = data.removeprefix(b'#!/usr/bin/env python3\n')
    end = payload.rfind(b'PK\x05\x06')
    if not payload.startswith(b'PK\x03\x04') or end < 0 or end + 22 > len(payload) or end + 22 + int.from_bytes(payload[end + 20:end + 22], 'little') != len(payload):
        return [{'path': name, 'line': 0, 'category': 'archive-envelope'}]
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if not entries or len(entries) > 2000 or sum(item.file_size for item in entries) > 100 * 1024 * 1024:
                return [{'path': name, 'line': 0, 'category': 'archive-limits'}]
            if archive.comment:
                findings.append({'path': name, 'line': 0, 'category': 'archive-metadata'})
            seen = set()
            for member in entries:
                path = Path(member.filename)
                display = name + '!' + member.filename
                if path.is_absolute() or '..' in path.parts or any(part in BLOCKED_NAMES for part in path.parts) or '\\' in member.filename or member.filename in seen:
                    findings.append({'path': name, 'line': 0, 'category': 'unsafe-archive-path'})
                    continue
                seen.add(member.filename)
                if member.extra or member.comment or member.date_time != (1980, 1, 1, 0, 0, 0):
                    findings.append({'path': display, 'line': 0, 'category': 'archive-metadata'})
                if stat.S_ISLNK(member.external_attr >> 16) or member.flag_bits & 1:
                    findings.append({'path': display, 'line': 0, 'category': 'archive-link-or-encryption'})
                    continue
                if member.is_dir():
                    continue
                if member.file_size > 20 * 1024 * 1024 or (member.file_size > 1024 * 1024 and member.file_size > max(1, member.compress_size) * 200):
                    findings.append({'path': display, 'line': 0, 'category': 'archive-limits'})
                    continue
                content = archive.read(member)
                if content.startswith(b'PK\x03\x04') or path.suffix.lower() in {'.zip', '.pyz'}:
                    findings.append({'path': display, 'line': 0, 'category': 'nested-archive'})
                    continue
                findings.extend(scan_bytes(display, content, private_terms, fixture_path=member.filename.removeprefix('castden/')))
    except (zipfile.BadZipFile, RuntimeError, ValueError):
        findings.append({'path': name, 'line': 0, 'category': 'invalid-archive'})
    return findings

def scan_tree(root: Path, private_terms=()):
    if root.is_symlink():
        return [{'path': root.name, 'line': 0, 'category': 'symlink'}]
    if not root.exists():
        raise ValueError('Scan input does not exist')
    if root.is_file():
        return scan_bytes(root.name, root.read_bytes(), private_terms)
    findings, count = [], 0
    from tools.public_release.documentation import approved_images, validate_png
    try:
        images = approved_images(root)
    except (ValueError, OSError, KeyError, TypeError):
        images = {}
        findings.append({'path': 'server/static/docs', 'line': 0, 'category': 'documentation-integrity'})
    for path in sorted(root.rglob('*')):
        name = path.relative_to(root).as_posix()
        if path.is_symlink():
            findings.append({'path': name, 'line': 0, 'category': 'symlink'})
        elif path.is_file():
            count += 1
            data = path.read_bytes()
            if name in images:
                try:
                    validate_png(data, images[name])
                    findings.extend(scan_bytes(name + '.txt', b'', private_terms))
                except (ValueError, OSError):
                    findings.append({'path': name, 'line': 0, 'category': 'screenshot-integrity'})
            else:
                findings.extend(scan_bytes(name, data, private_terms))
    if count == 0:
        findings.append({'path': '.', 'line': 0, 'category': 'empty-artifact'})
    return findings

def selected_files(root: Path, policy):
    selected = set()
    for base in policy['roots']:
        folder = root / base
        if not folder.exists():
            continue
        for current, dirs, files in os.walk(folder, followlinks=False):
            for name in list(dirs):
                candidate = Path(current) / name
                if candidate.is_symlink():
                    raise ValueError('Symlink in an allowed source root')
                if name in policy['excluded_parts'] or name.endswith('.egg-info'):
                    dirs.remove(name)
            for name in files:
                path = Path(current) / name
                if policy.get('documentation') and path.is_relative_to(root / 'server/static/docs'):
                    continue
                if path.suffix in policy['suffixes'] and not name.endswith('.local.json'):
                    selected.add(path.relative_to(root).as_posix())
    selected.update(name for name in policy['files'] if (root / name).exists())
    if policy.get('documentation'):
        from tools.public_release.documentation import export_files
        selected.update(export_files(root))
    
    selected.update(path.relative_to(root).as_posix() for path in (root / 'tools/public_release/templates').glob('*') if path.is_file())
    missing = [name for name in policy['required'] if name not in selected]
    if missing:
        raise ValueError('Required public files missing: ' + ', '.join(missing))
    for name in selected:
        path = root / name
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError('Unsafe source path')
    return sorted(selected)

def public_contract(text):
    """"""
    def clean(value):
        if isinstance(value, dict):
            return {key: clean(item) for key, item in value.items() if key not in {'example', 'examples', 'description', 'externalDocs'}}
        if isinstance(value, list):
            return [clean(item) for item in value]
        return value
    return json.dumps(clean(json.loads(text)), indent=2, ensure_ascii=False) + '\n'

def export_tree(root: Path, destination: Path, *, private_terms=(), policy_path=None):
    root = root.resolve()
    destination = destination.absolute()
    if destination.exists() or destination.is_symlink():
        raise ValueError('Destination must not exist; use a fresh directory')
    if destination.resolve().is_relative_to(root):
        raise ValueError('Export must be outside the source checkout')
    policy = json.loads(Path(policy_path or HERE / 'policy.json').read_text())
    files = selected_files(root, policy)
    documentation = set()
    if policy.get('documentation'):
        from tools.public_release.documentation import export_files
        documentation = export_files(root)
    findings, entries = [], []
    input_hashes = {}
    
    destination.mkdir(parents=True)
    incomplete = destination / '.PUBLIC-EXPORT-INCOMPLETE'
    incomplete.write_text('Export incomplete. Do not publish.\n')
    for name in files:
        path = root / name
        data = path.read_bytes()
        original_digest = digest(data)
        input_hashes[name] = original_digest
        text = '' if name in documentation else data.decode('utf-8')
        if name in documentation:
            
            pass
        elif path.suffix == '.py':
            data = python_public(text).encode()
        elif path.suffix in {'.ts', '.tsx', '.mjs'}:
            result = subprocess.run(['node', str(HERE / 'sanitize_ts.mjs'), str(root), str(path)], capture_output=True, check=False)
            if result.returncode:
                raise ValueError(f'TypeScript sanitization refused: {name}')
            data = result.stdout
        elif name == 'tests/contracts/runpod_v2_requests.json':
            data = public_contract(text).encode()
        elif path.suffix in {'.yaml', '.yml'}:
            try:
                data = yaml_public(text.replace('\r\n', '\n')).encode()
            except ValueError as error:
                raise ValueError(f'{error}: {name}') from error
        else:
            data = text.replace('\r\n', '\n').encode()
        if digest(path.read_bytes()) != original_digest:
            raise ValueError('Source changed while exporting; rerun against stable inputs')
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        mode = 0o755 if path.stat().st_mode & stat.S_IXUSR else 0o644
        target.chmod(mode)
        os.utime(target, (0, 0))
        entries.append({'path': name, 'sha256': digest(data), 'mode': oct(mode), 'bytes': len(data)})
    for target_name, template in policy['templates'].items():
        data = (HERE / 'templates' / template).read_bytes()
        target = destination / target_name
        target.write_bytes(data)
        target.chmod(0o644)
        os.utime(target, (0, 0))
        entries.append({'path': target_name, 'sha256': digest(data), 'mode': '0o644', 'bytes': len(data)})
    if files != selected_files(root, policy) or any(digest((root / name).read_bytes()) != expected for name, expected in input_hashes.items()):
        raise ValueError('Source changed during export; rerun against stable inputs')
    incomplete.unlink()
    findings = scan_tree(destination, private_terms)
    report = {'schema': 1, 'status': 'blocked' if findings else 'source-scan-passed', 'files': sorted(entries, key=lambda item: item['path']), 'findings': findings, 'limitations': ['No Git history is copied. Publication requires a fresh repository.', 'Behavioral and native-provider qualification are separate gates.', 'Private terms must be supplied outside the public tree. Pattern scans do not prove anonymity.', 'Python docstrings and source comments are documentation metadata and are removed; protected notices remain.', 'Source and model redistribution rights require explicit review.']}
    
    (destination / 'PUBLIC-SOURCE-MANIFEST.json').write_text(json.dumps(report, indent=2) + '\n')
    os.utime(destination / 'PUBLIC-SOURCE-MANIFEST.json', (0, 0))
    for folder in sorted((path for path in destination.rglob('*') if path.is_dir()), reverse=True):
        os.utime(folder, (0, 0))
    os.utime(destination, (0, 0))
    return report

def main():
    parser = argparse.ArgumentParser(description='Export or scan a public source distribution.')
    parser.add_argument('command', choices=['export', 'scan'])
    parser.add_argument('--source', type=Path, default=HERE.parents[1])
    parser.add_argument('--destination', type=Path)
    parser.add_argument('--private-policy', type=Path, help='External JSON object with a private_terms list; never copied')
    args = parser.parse_args()
    terms = ()
    if args.private_policy:
        private_policy = json.loads(args.private_policy.read_text())
        terms = private_policy.get('private_terms', [])
        if not isinstance(terms, list) or not all(isinstance(term, str) and term for term in terms):
            parser.error('private_terms must contain nonempty strings')
        words = private_policy.get('private_words', [])
        if not isinstance(words, list) or not all(isinstance(word, str) and word for word in words):
            parser.error('private_words must contain nonempty strings')

        allowed = private_policy.get('allowed_tokens', [])
        if not isinstance(allowed, list) or not all(isinstance(token, str) and token for token in allowed):
            parser.error('allowed_tokens must contain nonempty strings')

        def word_pattern(word):
            guards = ''
            for token in allowed:
                at = token.lower().find(word.lower())
                if at < 0:
                    continue
                before, after = token[:at], token[at + len(word):]
                if before and after:
                    guards += '(?<!' + re.escape(before) + r')(?!' + re.escape(after) + ')'
                elif before:
                    guards += '(?<!' + re.escape(before) + ')'
                elif after:
                    guards += '(?!' + re.escape(after) + ')'
            return re.compile(r'(?<![A-Za-z])' + guards + re.escape(word) + r'(?![A-Za-z])', re.I)
        terms = terms + [word_pattern(word) for word in words]
    try:
        if args.command == 'export':
            if args.destination is None:
                parser.error('--destination is required')
            report = export_tree(args.source, args.destination, private_terms=terms)
            print(json.dumps({'status': report['status'], 'files': len(report['files']), 'findings': len(report['findings'])}))
            return 1 if report['findings'] else 0
        findings = scan_tree(args.source, terms)
        print(json.dumps({'status': 'blocked' if findings else 'source-scan-passed', 'findings': findings}, indent=2))
        return 1 if findings else 0
    except (ValueError, OSError, SyntaxError) as error:
        
        print(json.dumps({'status': 'blocked', 'error': str(error)}))
        return 2

if __name__ == '__main__':
    raise SystemExit(main())
