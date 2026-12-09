"""Enforce the source-size limits that Ruff does not expose as built-in rules."""

from __future__ import annotations

import ast
from pathlib import Path

MAX_FUNCTION_LINES = 400
MAX_MODULE_LINES = 1800


def violations(paths: list[Path]) -> list[str]:
    """Return function and module line-limit violations for Python sources."""
    errors = []
    for path in paths:
        source = path.read_text(encoding="utf-8")
        module_lines = len(source.splitlines())
        if module_lines > MAX_MODULE_LINES:
            errors.append(f"{path}: module has {module_lines} lines (max {MAX_MODULE_LINES})")
        tree = ast.parse(source, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                count = node.end_lineno - node.lineno + 1
                if count > MAX_FUNCTION_LINES:
                    errors.append(
                        f"{path}:{node.lineno}: {node.name} has {count} lines "
                        f"(max {MAX_FUNCTION_LINES})"
                    )
    return errors


def main() -> int:
    """Check tracked first-party Python modules."""
    paths = sorted(Path("archaeology").rglob("*.py"))
    errors = violations(paths)
    if errors:
        print("Source-size checks failed:")
        print("\n".join(errors))
        return 1
    print(
        f"Source-size checks passed for {len(paths)} modules "
        f"(functions <= {MAX_FUNCTION_LINES} lines; modules <= {MAX_MODULE_LINES} lines)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
