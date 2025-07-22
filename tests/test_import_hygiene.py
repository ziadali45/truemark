"""Guard: no function-local imports anywhere in the package.

Local imports hide dependency cycles and layering leaks; the one
historical cycle (store -> actor policy) is resolved at the
persistence choke point instead.
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_no_function_local_imports() -> None:
    offenders: list[str] = []
    for path in sorted((ROOT / "src" / "truemark").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for inner in ast.walk(node):
                    if isinstance(inner, (ast.Import, ast.ImportFrom)):
                        offenders.append(f"{path.name}:{inner.lineno}")
    assert offenders == []
