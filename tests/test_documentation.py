"""Check documentation of public fields and the examples readers copy."""

import ast
import re
import subprocess
import sys
from pathlib import Path

import ecourier


def test_public_fields_have_documentation() -> None:
    """Every public data attribute has an adjacent documentation string."""
    public = set(ecourier.__all__)
    for path in Path(ecourier.__file__).parent.glob("*.py"):
        module = ast.parse(path.read_text())
        for node in ast.walk(module):
            if not isinstance(node, ast.ClassDef) or node.name not in public:
                continue
            for index, field in enumerate(node.body):
                name: ast.expr
                if isinstance(field, ast.AnnAssign):
                    name = field.target
                elif isinstance(field, ast.Assign):
                    name = field.targets[0]
                else:
                    continue
                if not isinstance(name, ast.Name) or name.id.startswith("_"):
                    continue
                doc = node.body[index + 1]
                assert isinstance(doc, ast.Expr) and isinstance(doc.value, ast.Constant)
                assert isinstance(doc.value.value, str) and doc.value.value.strip()


def test_readme_examples_type_check(tmp_path: Path) -> None:
    """Strictly type check the actual README snippets without executing any requests."""
    root = Path(__file__).resolve().parents[1]
    blocks = re.findall(
        r"^`{3}python\n(.*?)^`{3}$",
        (root / "README.md").read_text(),
        flags=re.DOTALL | re.MULTILINE,
    )
    assert blocks
    usage = tmp_path / "readme_usage.py"
    usage.write_text("\n\n".join(blocks))
    subprocess.run([sys.executable, "-m", "mypy", "--strict", str(usage)], cwd=root, check=True)
