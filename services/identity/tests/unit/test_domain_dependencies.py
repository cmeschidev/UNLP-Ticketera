"""El dominio es Python puro: no depende de Reflex, del ORM ni de FastAPI."""

import ast
from pathlib import Path

import identity.domain

FORBIDDEN = {"reflex", "sqlmodel", "sqlalchemy", "fastapi", "starlette", "redis", "psycopg", "httpx"}


def _imported_packages(path: Path) -> set[str]:
    packages = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            packages |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            packages.add(node.module.split(".")[0])
    return packages


def test_el_dominio_no_importa_infraestructura():
    domain_dir = Path(identity.domain.__file__).parent
    files = sorted(domain_dir.rglob("*.py"))
    assert len(files) >= 6

    offending = {f.name: _imported_packages(f) & FORBIDDEN for f in files}
    assert {name: pkgs for name, pkgs in offending.items() if pkgs} == {}


def test_el_dominio_solo_importa_identity_domain():
    domain_dir = Path(identity.domain.__file__).parent
    for f in domain_dir.rglob("*.py"):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("identity."):
                assert node.module.startswith("identity.domain"), f"{f.name} importa {node.module}"
