""""""
from __future__ import annotations

import ast
import json
from pathlib import Path
import subprocess

import pytest
import yaml

from tools.public_release.export import HERE, export_tree, public_contract, python_public, scan_bytes, scan_tree, selected_files, yaml_public

def test_python_preserves_executable_ast_and_unicode():
    source = '# work notes\n"""project narrative"""\nname = "café"\ndef value():\n    """Unicode é and vertical \v separators"""\n    return "# literal survives"  # notes\n'
    cleaned = python_public(source)
    namespace = {}
    exec(cleaned, namespace)
    assert namespace['value']() == '# literal survives'
    assert namespace['name'] == 'café'
    assert 'project narrative' not in cleaned
    assert 'work notes' not in cleaned
    assert namespace['value'].__doc__ == ''
    ast.parse(cleaned)

def test_python_preserves_shebang_license_and_type_directives():
    source = '#!/usr/bin/env python3\n# SPDX-License-Identifier: MIT\nvalue = 3  # type: ignore\n'
    result = python_public(source)
    assert '#!/usr/bin/env python3' in result
    assert 'SPDX-License-Identifier' in result
    assert '# type: ignore' in result

def test_yaml_comments_removed_in_plain_and_quoted_contexts_data_unchanged():
    source = (
        '# header comment about nothing private\n'
        '# License: MIT\n'
        'foo: bar  # trailing comment\n'
        'quoted: "a # b"  # another comment\n'
        "single: 'x # y'\n"
        'block: |\n'
        '  literal # not a comment\n'
        '  more # text\n'
        'baz: qux\n'
    )
    cleaned = yaml_public(source)
    assert yaml.safe_load(source) == yaml.safe_load(cleaned)
    assert 'trailing comment' not in cleaned
    assert 'another comment' not in cleaned
    assert 'header comment' not in cleaned
    assert 'License: MIT' in cleaned
    assert 'literal # not a comment' in cleaned
    assert 'more # text' in cleaned
    assert 'a # b' in cleaned
    assert 'x # y' in cleaned

def test_yaml_document_markers_and_flow_collections_survive_comment_removal():
    source = '---\nlist: [a, b]  # flow comment\nmap: {x: 1, y: 2}  # another\n...\n'
    cleaned = yaml_public(source)
    assert yaml.safe_load(source) == yaml.safe_load(cleaned)
    assert cleaned.startswith('---\n')
    assert '...' in cleaned
    assert 'flow comment' not in cleaned
    assert 'another' not in cleaned

def test_pathological_yaml_is_refused_not_shipped_unstripped():
    with pytest.raises(ValueError, match='could not be parsed'):
        yaml_public('value: "unterminated\n')

def test_export_refuses_yaml_it_cannot_verify_losslessly(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'engine').mkdir()
    (source / 'engine' / 'config.yaml').write_text('value: "unterminated\n')
    policy = tmp_path / 'policy.json'
    policy.write_text(json.dumps({'roots': ['engine'], 'suffixes': ['.yaml'], 'files': [], 'required': [], 'excluded_parts': [], 'templates': {}}))
    with pytest.raises(ValueError, match='engine/config.yaml'):
        export_tree(source, tmp_path / 'out', policy_path=policy)
    assert (tmp_path / 'out' / '.PUBLIC-EXPORT-INCOMPLETE').exists()

def test_scanner_reports_categories_without_echoing_values():
    alias = 'private' + 'operator'
    secret = 'ghp_' + 'a' * 36
    result = scan_bytes('safe.py', (alias + '\n' + secret).encode(), [alias])
    assert {item['category'] for item in result} == {'credential', 'private-term'}
    assert alias not in json.dumps(result)
    assert secret not in json.dumps(result)
    assert {item['line'] for item in result} == {1, 2}

def test_scanner_checks_names_binary_data_and_network_literals():
    assert scan_bytes('operator.py', b'', ['operator'])
    assert scan_bytes('data.bin', b'\xff')
    assert scan_bytes('state.db', b'')
    assert scan_bytes('address.txt', '.'.join(['10', '22', '33', '44']).encode())
    assert not scan_bytes('example.txt', b'127.0.0.1 0.0.0.0 192.0.2.1 198.51.100.1 203.0.113.1')

def test_symlinks_and_git_objects_are_blocked(tmp_path):
    (tmp_path / '.git').mkdir()
    (tmp_path / '.git' / 'config').write_text('remote')
    (tmp_path / 'link').symlink_to(tmp_path / '.git' / 'config')
    categories = {item['category'] for item in scan_tree(tmp_path)}
    assert {'prohibited-file', 'symlink'} <= categories

def _fixture(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'engine').mkdir()
    (source / 'engine' / 'main.py').write_text('"""private history"""\nanswer = 42\n')
    (source / '.git').mkdir()
    (source / '.git' / 'config').write_text('private remote')
    (source / 'private').mkdir()
    (source / 'private' / 'notes.py').write_text('secret')
    (source / '.env').write_text('secret')
    policy = tmp_path / 'policy.json'
    policy.write_text(json.dumps({'roots': ['engine'], 'suffixes': ['.py'], 'files': [], 'required': ['engine/main.py'], 'excluded_parts': ['.git', 'private'], 'templates': {}}))
    return source, policy

def test_export_is_allowlisted_no_history_and_deterministic(tmp_path):
    source, policy = _fixture(tmp_path)
    before = (source / 'engine/main.py').read_bytes()
    report = export_tree(source, tmp_path / 'first', policy_path=policy)
    second = export_tree(source, tmp_path / 'second', policy_path=policy)
    assert report == second
    assert report['status'] == 'source-scan-passed'
    assert [item['path'] for item in report['files']] == ['engine/main.py']
    assert not (tmp_path / 'first/.git').exists()
    assert not (tmp_path / 'first/.env').exists()
    assert (source / 'engine/main.py').read_bytes() == before
    assert (tmp_path / 'first/engine/main.py').stat().st_mtime == 0

def test_export_refuses_existing_nested_or_symlink_destinations(tmp_path):
    source, policy = _fixture(tmp_path)
    with pytest.raises(ValueError, match='outside'):
        export_tree(source, source / 'public', policy_path=policy)
    existing = tmp_path / 'existing'
    existing.mkdir()
    with pytest.raises(ValueError, match='not exist'):
        export_tree(source, existing, policy_path=policy)
    (source / 'engine/link.py').symlink_to(source / 'engine/main.py')
    with pytest.raises(ValueError, match='Unsafe'):
        selected_files(source, json.loads(policy.read_text()))

def test_blocked_export_retains_only_value_free_findings(tmp_path):
    source, policy = _fixture(tmp_path)
    alias = 'private' + 'operator'
    (source / 'engine/main.py').write_text('value = ' + repr(alias))
    report = export_tree(source, tmp_path / 'blocked', private_terms=[alias], policy_path=policy)
    assert report['status'] == 'blocked'
    assert alias not in json.dumps(report)
    assert report['findings'][0]['category'] == 'private-term'

def test_contract_cleanup_preserves_validation_keywords():
    contract = {'description': 'upstream prose', 'examples': ['upstream identity'], 'type': 'object', 'required': ['url'], 'properties': {'url': {'type': 'string', 'pattern': '^https:', 'example': 'private address'}}}
    cleaned = json.loads(public_contract(json.dumps(contract)))
    assert cleaned == {'type': 'object', 'required': ['url'], 'properties': {'url': {'type': 'string', 'pattern': '^https:'}}}

def test_typescript_printer_preserves_template_and_regex_literals(tmp_path):
    source = tmp_path / 'sample.ts'
    source.write_text('// narrative\nexport const x: string = `literal // value`;\nexport const regex = /https?:\\/\\//;\n')
    result = subprocess.run(['node', str(HERE / 'sanitize_ts.mjs'), str(HERE.parents[1]), str(source)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert 'narrative' not in result.stdout
    assert '`literal // value`' in result.stdout
    assert '/https?:\\/\\//' in result.stdout

def test_scan_rejects_missing_input_and_scans_a_single_file(tmp_path):
    with pytest.raises(ValueError, match='does not exist'):
        scan_tree(tmp_path / 'missing')
    assert scan_tree(tmp_path)[0]['category'] == 'empty-artifact'
    target = tmp_path / 'single.py'
    target.write_text('private' + 'operator')
    assert scan_tree(target, ['private' + 'operator'])[0]['category'] == 'private-term'

def test_standalone_zip_scans_members_and_metadata(tmp_path):
    import io
    import zipfile
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as archive:
        archive.writestr(zipfile.ZipInfo('__main__.py', (1980, 1, 1, 0, 0, 0)), 'print(42)')
    assert not scan_bytes('helper.pyz', stream.getvalue())
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as archive:
        archive.writestr(zipfile.ZipInfo('../outside.py', (1980, 1, 1, 0, 0, 0)), 'print(42)')
        archive.comment = b'private metadata'
    categories = {item['category'] for item in scan_bytes('helper.pyz', stream.getvalue())}
    assert {'unsafe-archive-path', 'archive-metadata'} <= categories

def test_archive_private_content_is_not_hidden_by_compression():
    import io
    import zipfile
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(zipfile.ZipInfo('__main__.py', (1980, 1, 1, 0, 0, 0)), 'private' + 'operator')
    assert scan_bytes('helper.pyz', stream.getvalue(), ['private' + 'operator'])[0]['category'] == 'private-term'

def test_source_archive_keeps_reviewed_fixtures_scoped_to_exact_members():
    import io
    import zipfile
    def archive_with(name, value):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w') as archive:
            archive.writestr(zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)), value)
        return stream.getvalue()
    fixture = 'http://' + 'user:secret@' + '127.0.0.1:8188'
    assert not scan_bytes('source.zip', archive_with('castden/tests/suites/local_comfy.py', fixture))
    assert scan_bytes('source.zip', archive_with('castden/engine/other.py', fixture))[0]['category'] == 'credential-url'
    secret = 'ghp_' + 'x' * 36
    assert scan_bytes('source.zip', archive_with('castden/tests/suites/local_comfy.py', secret))[0]['category'] == 'credential'

def test_an_allowed_token_passes_and_its_private_word_stays_blocked_elsewhere(tmp_path):
    import sys
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'models.py').write_text("CARD = 'vendor/acme-quill'\n")
    (source / 'notes.py').write_text("# quill rated eight frames\n")
    policy = tmp_path / 'policy.json'
    policy.write_text(json.dumps({'private_terms': [], 'private_words': ['Quill'], 'allowed_tokens': ['acme-quill']}))
    done = subprocess.run([sys.executable, '-m', 'tools.public_release.export', 'scan', '--source', str(source),
                           '--private-policy', str(policy)], capture_output=True, text=True, cwd=HERE.parents[1])
    report = json.loads(done.stdout)
    flagged = sorted({f['path'] for f in report['findings'] if f['category'] == 'private-term'})
    assert flagged == ['notes.py']
