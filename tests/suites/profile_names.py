""""""
import ast
import re
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[2] / 'engine'
PROFILE = re.compile(r"_profile_fields = ProfileFields\(\{(.*?)\}\)\n", re.S)

def held_names(source: str) -> set[str]:
    found = PROFILE.search(source)
    if not found:
        return set()
    return (set(re.findall(r"'([A-Za-z_][A-Za-z0-9_]*)': lambda", found.group(1)))
            | set(re.findall(r"_profile_fields\.factories\['([A-Za-z_0-9]+)'\]", source)))

def test_no_function_reads_a_profile_value_as_a_bare_global():
    bare = []
    for path in sorted(ENGINE.rglob('*.py')):
        source = path.read_text(encoding='utf-8')
        held = held_names(source)
        if not held:
            continue
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                for name in ast.walk(node):
                    if isinstance(name, ast.Name) and isinstance(name.ctx, ast.Load) and name.id in held:
                        bare.append(f'{path.relative_to(ENGINE.parent)}:{name.lineno} {name.id}')
    assert bare == []
