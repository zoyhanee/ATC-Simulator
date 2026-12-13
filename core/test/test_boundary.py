"""
The operational core works from bus messages only: its modules import
nothing from the simulator side or the legacy engine packages (they own
or reach the ground truth). Phase 1 ports core/ to C++ module by module.
"""

import ast
from pathlib import Path

CORE = Path(__file__).resolve().parents[1]
FORBIDDEN = {
    "sim", "runtime", "operations", "scenario", "physics", "navigation", "traffic", "controller", "commands",
    "conflict", "scoring", "recording", "replay", "ui", "ml", "tools",
}


def imported_roots(path: Path) -> set[str]:
    roots = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            roots.add(node.module.split(".")[0])
    return roots


def test_core_modules_import_no_truth_side_package() -> None:
    modules = [p for p in CORE.rglob("*.py") if "test" not in p.parts]
    assert modules
    for path in modules:
        assert not imported_roots(path) & FORBIDDEN, f"{path.relative_to(CORE)} imports {imported_roots(path) & FORBIDDEN}"
