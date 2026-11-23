"""Versionado semántico por componente del monorepo, a partir de commits convencionales.

Componentes: los miembros del workspace de uv (`[tool.uv.workspace] members` del pyproject raíz).
Cada uno tiene su versión en su pyproject.toml y su tag anotado `<nombre>-v<X.Y.Z>`.

Subcomandos:
  plan   calcula la próxima versión de cada componente y la justifica (no escribe nada)
  apply  escribe la versión nueva en cada pyproject.toml y una sección nueva en cada CHANGELOG.md
  tags   lista los tags que faltan en una ref (versión del pyproject sin su tag) y los comandos

Solo usa la biblioteca estándar. Ejemplos:
  python semver.py plan --ref origin/dev
  python semver.py apply --ref HEAD --fecha 2026-11-22
  python semver.py tags --ref origin/main
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import subprocess
import sys
import tomllib
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path, PurePosixPath

TIPOS_PATCH = {"fix", "perf", "revert"}
TIPOS_SIN_RELEASE = {"docs", "style", "refactor", "test", "build", "ci", "chore"}
CONVENCIONAL = re.compile(r"^(?P<tipo>[a-zA-Z]+)(?:\((?P<scope>[^)]*)\))?(?P<rompe>!)?: (?P<asunto>.+)$")
BREAKING_FOOTER = re.compile(r"^BREAKING[ -]CHANGE: ", re.MULTILINE)
SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
VERSION_EN_PYPROJECT = re.compile(r'^(version\s*=\s*")([^"]+)(")', re.MULTILINE)
SECCIONES = [
    ("rompe", "Cambios incompatibles"),
    ("feat", "Funcionalidades"),
    ("fix", "Correcciones"),
    ("perf", "Rendimiento"),
    ("revert", "Reversiones"),
]
ENCABEZADO_CHANGELOG = (
    "# Changelog de {nombre}\n\n"
    "Versionado semántico ([semver.org](https://semver.org/lang/es/)). Generado por el skill `semver` "
    "a partir de los commits convencionales que tocaron `{ruta}/`.\n"
)


class ErrorSemver(Exception):
    pass


def git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        raise ErrorSemver(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def parse_version(v: str) -> tuple[int, int, int]:
    m = SEMVER.match(v)
    if not m:
        raise ErrorSemver(f"versión no semver: {v!r} (se espera X.Y.Z)")
    return int(m[1]), int(m[2]), int(m[3])


def subir(v: str, nivel: str) -> str:
    major, minor, patch = parse_version(v)
    if nivel == "major":
        # En 0.x la API no es estable: un cambio incompatible sube el minor (semver §4).
        return f"{major}.{minor + 1}.0" if major == 0 else f"{major + 1}.0.0"
    if nivel == "minor":
        return f"{major}.{minor + 1}.0"
    if nivel == "patch":
        return f"{major}.{minor}.{patch + 1}"
    return v


@dataclass
class Commit:
    sha: str
    tipo: str
    scope: str
    asunto: str
    rompe: bool
    convencional: bool

    @property
    def nivel(self) -> str:
        if not self.convencional:
            return "ninguno"
        if self.rompe:
            return "major"
        if self.tipo == "feat":
            return "minor"
        if self.tipo in TIPOS_PATCH:
            return "patch"
        return "ninguno"


@dataclass
class Plan:
    componente: str
    ruta: str
    actual: str
    base: str
    nivel: str
    nueva: str
    motivo: str = ""
    commits: list[Commit] = field(default_factory=list)

    @property
    def tag(self) -> str:
        return f"{self.componente}-v{self.nueva}"


def componentes(repo: Path, ref: str) -> list[tuple[str, str, str]]:
    """(nombre, ruta, versión) de cada miembro del workspace en la ref."""
    try:
        raiz = tomllib.loads(git(repo, "show", f"{ref}:pyproject.toml"))
    except ErrorSemver:
        raise ErrorSemver(f"{ref} no tiene pyproject.toml en la raíz (¿todavía no se mergeó dev?)") from None
    patrones = raiz.get("tool", {}).get("uv", {}).get("workspace", {}).get("members", [])
    if not patrones:
        raise ErrorSemver("el pyproject.toml raíz no declara [tool.uv.workspace] members")
    archivos = git(repo, "ls-tree", "-r", "--name-only", ref).splitlines()
    res = []
    for f in sorted(archivos):
        p = PurePosixPath(f)
        if p.name != "pyproject.toml" or len(p.parts) < 2:
            continue
        ruta = str(p.parent)
        if not any(fnmatch.fnmatch(ruta, pat) for pat in patrones):
            continue
        datos = tomllib.loads(git(repo, "show", f"{ref}:{f}"))["project"]
        res.append((datos["name"], ruta, datos["version"]))
    return res


def ultimo_tag(repo: Path, ref: str, patron: str, nombre: str | None) -> str | None:
    tags = git(repo, "tag", "--merged", ref, "-l", patron).split()
    if nombre is not None:
        conv = []
        for t in tags:
            v = t.removeprefix(f"{nombre}-v")
            if SEMVER.match(v):
                conv.append((parse_version(v), t))
        return max(conv)[1] if conv else None
    if not tags:
        return None
    # tags globales (v0.1, v1.2.0): el más reciente por fecha del commit
    return (
        git(
            repo,
            "for-each-ref",
            "--sort=-creatordate",
            "--count=1",
            "--format=%(refname:short)",
            *[f"refs/tags/{t}" for t in tags],
        ).strip()
        or None
    )


def commits(repo: Path, base: str | None, ref: str, ruta: str) -> list[Commit]:
    rango = f"{base}..{ref}" if base else ref
    # --full-history: no perder commits que llegaron por merges de sincronización
    salida = git(repo, "log", "--no-merges", "--full-history", "--format=%h%x1f%B%x1e", rango, "--", ruta)
    res = []
    for bloque in salida.split("\x1e"):
        bloque = bloque.strip("\n")
        if not bloque:
            continue
        sha, cuerpo = bloque.split("\x1f", 1)
        titulo = cuerpo.strip().splitlines()[0] if cuerpo.strip() else ""
        m = CONVENCIONAL.match(titulo)
        if m:
            res.append(
                Commit(
                    sha,
                    m["tipo"].lower(),
                    m["scope"] or "",
                    m["asunto"],
                    bool(m["rompe"]) or bool(BREAKING_FOOTER.search(cuerpo)),
                    True,
                )
            )
        else:
            res.append(Commit(sha, "", "", titulo, False, False))
    return res


def planificar(repo: Path, ref: str, desde: str | None, forzadas: dict[str, str]) -> list[Plan]:
    planes = []
    global_ = desde or ultimo_tag(repo, ref, "v*", None)
    for nombre, ruta, actual in componentes(repo, ref):
        parse_version(actual)
        tag = ultimo_tag(repo, ref, f"{nombre}-v*", nombre)
        base = tag or global_
        lista = commits(repo, base, ref, ruta)
        orden = ["ninguno", "patch", "minor", "major"]
        nivel = max((c.nivel for c in lista), key=orden.index, default="ninguno")
        plan = Plan(nombre, ruta, actual, base or "(inicio del repo)", nivel, subir(actual, nivel), commits=lista)
        if tag and tag != f"{nombre}-v{actual}":
            tv = tag.removeprefix(f"{nombre}-v")
            if parse_version(actual) > parse_version(tv):
                plan.nivel, plan.nueva = "pendiente", actual
                plan.motivo = f"el pyproject ya está en {actual} y falta el tag (correr `tags` sobre main)"
        if nombre in forzadas:
            nueva = forzadas.pop(nombre)
            if parse_version(nueva) <= parse_version(actual):
                raise ErrorSemver(f"{nombre}: la versión forzada {nueva} no es mayor que {actual}")
            plan.nivel, plan.nueva, plan.motivo = "forzada", nueva, "versión indicada con --version"
        planes.append(plan)
    if forzadas:
        raise ErrorSemver(f"componentes desconocidos en --version: {', '.join(forzadas)}")
    return planes


def seccion_changelog(plan: Plan, fecha: str) -> str:
    lineas = [f"## [{plan.nueva}] - {fecha}", ""]
    grupos: dict[str, list[Commit]] = {}
    for c in plan.commits:
        if not c.convencional:
            continue
        clave = "rompe" if c.rompe else c.tipo
        grupos.setdefault(clave, []).append(c)
    for clave, titulo in SECCIONES:
        if clave in grupos:
            lineas += [f"### {titulo}", ""]
            lineas += [f"- {c.asunto} ({c.sha})" for c in grupos[clave]]
            lineas.append("")
    if len(lineas) == 2:
        lineas += [f"- {plan.motivo or 'Sin cambios de funcionalidad'}.", ""]
    return "\n".join(lineas)


def aplicar(repo: Path, planes: list[Plan], fecha: str) -> list[str]:
    tocados = []
    for p in planes:
        if p.nivel in ("ninguno", "pendiente"):
            continue
        pyproject = repo / p.ruta / "pyproject.toml"
        texto = pyproject.read_text(encoding="utf-8")
        nuevo, n = VERSION_EN_PYPROJECT.subn(lambda m, v=p.nueva: f"{m[1]}{v}{m[3]}", texto, count=1)
        if n != 1:
            raise ErrorSemver(f'no encontré `version = "..."` en {pyproject}')
        pyproject.write_text(nuevo, encoding="utf-8", newline="")
        changelog = repo / p.ruta / "CHANGELOG.md"
        previo = changelog.read_text(encoding="utf-8") if changelog.exists() else ""
        if f"## [{p.nueva}]" in previo:
            raise ErrorSemver(f"{changelog} ya tiene la versión {p.nueva}")
        encabezado = ENCABEZADO_CHANGELOG.format(nombre=p.componente, ruta=p.ruta)
        cuerpo = previo[len(encabezado) :] if previo.startswith(encabezado) else previo
        changelog.write_text(
            f"{encabezado}\n{seccion_changelog(p, fecha)}\n{cuerpo.lstrip()}".rstrip() + "\n",
            encoding="utf-8",
            newline="",
        )
        tocados += [f"{p.ruta}/pyproject.toml", f"{p.ruta}/CHANGELOG.md"]
    return tocados


def tags_faltantes(repo: Path, ref: str) -> list[tuple[str, str]]:
    existentes = set(git(repo, "tag", "-l").split())
    res = []
    for nombre, _ruta, version in componentes(repo, ref):
        tag = f"{nombre}-v{version}"
        if tag in existentes:
            continue
        previo = ultimo_tag(repo, ref, f"{nombre}-v*", nombre)
        if previo is None and version == "0.1.0":
            continue  # versión inicial: la cubre el tag global previo (v0.1)
        res.append((nombre, version))
    return res


def imprimir_plan(planes: list[Plan]) -> None:
    for p in planes:
        flecha = f"{p.actual} → {p.nueva}" if p.nueva != p.actual else p.actual
        print(f"\n{p.componente} ({p.ruta}): {flecha}  [{p.nivel}]  desde {p.base}")
        if p.motivo:
            print(f"  {p.motivo}")
        for c in p.commits:
            marca = {"major": "!!", "minor": "+ ", "patch": "· "}.get(c.nivel, "  ")
            etiqueta = (f"{c.tipo}({c.scope})" if c.scope else c.tipo) if c.convencional else "NO CONVENCIONAL"
            print(f"  {marca} {c.sha} {etiqueta}{'!' if c.rompe else ''}: {c.asunto}")
    sube = [p for p in planes if p.nivel not in ("ninguno", "pendiente")]
    print(f"\n{len(sube)} componente(s) a versionar: " + (", ".join(f"{p.tag}" for p in sube) or "ninguno"))
    raros = sorted({c.sha for p in planes for c in p.commits if not c.convencional})
    if raros:
        print(f"Aviso: {len(raros)} commit(s) no convencionales, no cuentan para el bump: {' '.join(raros)}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comando", choices=["plan", "apply", "tags"])
    ap.add_argument("--repo", default=".", help="raíz del repo (por defecto, el directorio actual)")
    ap.add_argument("--ref", default="HEAD", help="ref a versionar (plan/apply: HEAD; tags: origin/main)")
    ap.add_argument("--desde", help="tag global base cuando un componente no tiene tags propios (def.: último v*)")
    ap.add_argument(
        "--version",
        action="append",
        default=[],
        metavar="COMP=X.Y.Z",
        help="forzar la versión de un componente (ej.: identity=1.0.0); repetible",
    )
    ap.add_argument("--fecha", default=date.today().isoformat(), help="fecha de la sección del CHANGELOG")
    ap.add_argument("--json", action="store_true", help="salida en JSON")
    a = ap.parse_args(argv)
    repo = Path(a.repo).resolve()
    try:
        if a.comando == "tags":
            ref = a.ref if a.ref != "HEAD" else "origin/main"
            faltan = tags_faltantes(repo, ref)
            sha = git(repo, "rev-parse", "--short", ref).strip()
            if a.json:
                print(json.dumps({"ref": ref, "sha": sha, "tags": [f"{n}-v{v}" for n, v in faltan]}))
            else:
                print(f"Tags faltantes en {ref} ({sha}): {len(faltan)}")
                for n, v in faltan:
                    print(f'  git tag -a {n}-v{v} {sha} -m "{n} {v}"')
            return 0
        forzadas = dict(x.split("=", 1) for x in a.version)
        if a.comando == "apply" and git(repo, "rev-parse", a.ref) != git(repo, "rev-parse", "HEAD"):
            raise ErrorSemver("apply escribe en el árbol de trabajo: usá --ref HEAD (o sin --ref)")
        planes = planificar(repo, a.ref, a.desde, forzadas)
        tocados = aplicar(repo, planes, a.fecha) if a.comando == "apply" else []
        if a.json:
            print(
                json.dumps(
                    {"planes": [asdict(p) | {"tag": p.tag} for p in planes], "archivos": tocados},
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            imprimir_plan(planes)
            if tocados:
                print("\nArchivos escritos:\n  " + "\n  ".join(tocados))
        return 0
    except ErrorSemver as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
