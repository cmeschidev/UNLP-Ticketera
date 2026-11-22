---
name: semver
description: Versionado semántico por componente del monorepo tiketeAR (servicios y paquetes del workspace uv). Calcula la próxima versión de cada componente a partir de los commits convencionales desde su último tag, escribe pyproject.toml, CHANGELOG.md y uv.lock, prepara el commit de release por el flujo de ramas y crea los tags `<componente>-vX.Y.Z` en main. Usar cuando el usuario pida versionar, hacer una release, subir versiones, generar el changelog o crear tags de versión, o diga "semver", "bump" o "qué versión toca".
allowed-tools: Bash(python:*), Bash(git:*), Bash(uv:*), Bash(gh:*)
metadata:
  author: tiketeAR
  version: "1.0"
---

Versiona cada componente del monorepo con [semver](https://semver.org/lang/es/) a partir de los
commits convencionales. El cálculo lo hace siempre el script
`.agents/skills/semver/scripts/semver.py` (solo biblioteca estándar), nunca a mano.

## Modelo

- **Componentes:** los miembros del workspace (`[tool.uv.workspace] members` del `pyproject.toml`
  raíz): `services/*` y `packages/*`. El proyecto raíz `ticketera` no se versiona.
- **Versión:** el campo `version` del `pyproject.toml` de cada componente.
- **Tag:** anotado, `<nombre>-v<X.Y.Z>` (por ejemplo `identity-v0.2.0`), sobre `main`.
- **Base del cálculo:** el último tag `<nombre>-v*` alcanzable. Si el componente todavía no tiene
  tags, se usa el último tag global `v*` (hoy `v0.1`), o el que se pase con `--desde`.
- **Commits que cuentan:** los que tocaron la carpeta del componente desde la base, sin merges e
  incluyendo los que llegaron por merges de sincronización. Un commit que toca dos componentes
  cuenta para los dos.
- **Reglas de bump** (gana la mayor):

  | Commit | 1.x en adelante | 0.x |
  |---|---|---|
  | `tipo!:` o footer `BREAKING CHANGE:` | major | minor |
  | `feat` | minor | minor |
  | `fix`, `perf`, `revert` | patch | patch |
  | `docs`, `style`, `refactor`, `test`, `build`, `ci`, `chore` | no versiona | no versiona |
  | título no convencional | no versiona (se avisa) | no versiona (se avisa) |

- Pasar a `1.0.0` (o cualquier salto manual) es una decisión del usuario:
  `--version identity=1.0.0`.

## Script

```bash
S=.agents/skills/semver/scripts/semver.py
python $S plan  --ref origin/dev     # informa: versión actual → nueva, nivel y commits que lo justifican
python $S apply --fecha AAAA-MM-DD   # escribe pyproject.toml y CHANGELOG.md en el árbol de trabajo (HEAD)
python $S tags  --ref origin/main    # tags que faltan en main y los comandos para crearlos
```

Opciones: `--desde <tag>`, `--version COMP=X.Y.Z` (repetible), `--json`, `--repo <ruta>`.
En Windows, correrlo con `PYTHONIOENCODING=utf-8` para que la salida no falle con los acentos.

## Pasos

La release acompaña el paso `dev` → `main` (cierre de etapa o hito). El flujo de ramas no permite
commits directos a `dev` ni a `main`, y el commit de release toca varios componentes, así que entra
como un cambio transversal de `platform`.

1. **Informar (siempre primero).** `git fetch origin` y `python $S plan --ref origin/dev`. Mostrar
   al usuario la tabla de componentes con versión actual → nueva, el nivel y los commits; señalar los
   commits no convencionales y los componentes `pendiente` (versión ya subida sin tag). Si el
   usuario solo quería saber qué versión toca, terminar acá.

2. **Confirmar.** Preguntar si se aplica tal cual o con versiones forzadas (`--version`). No
   seguir sin confirmación.

3. **Aplicar en una rama de release** que sale de `origin/dev`, en un worktree para no tocar el
   árbol de trabajo del usuario:

   ```bash
   git worktree add -b feature/platform/release-<AAAA-MM-DD> <dir> origin/dev
   cd <dir>
   python $S apply --fecha <AAAA-MM-DD> [--version ...]
   uv lock                       # actualiza las versiones de los miembros en uv.lock
   git add -A
   git commit -m "chore(release): identity 0.2.0, payments 0.2.0, ticketera-auth 0.2.0"
   ```

   Revisar el diff (solo `pyproject.toml`, `CHANGELOG.md` de los componentes versionados y
   `uv.lock`) antes de commitear. El commit es `chore`, así que no dispara otro bump en la release
   siguiente.

4. **Push y PRs, con confirmación del usuario antes de cada paso que publica:**
   - push de `feature/platform/release-<fecha>` y PR → `service/platform`;
   - después del merge, PR `service/platform` → `dev`;
   - después del merge, PR `dev` → `main` (o el que ya esté abierto para el cierre de la etapa).

   El cuerpo de los PRs lista las versiones nuevas. Borrar el worktree al terminar.

5. **Tags, cuando `main` ya tiene el commit de release:**

   ```bash
   git fetch origin
   python $S tags --ref origin/main   # imprime los git tag -a ... sobre el commit de main
   ```

   Crear los tags que imprime, mostrarlos y pedir confirmación antes de
   `git push origin <tag> ...`, solo esos tags, nunca `--tags`. Es idempotente: si se vuelve a
   correr, no lista los que ya existen. Los componentes que siguen en `0.1.0` sin tag propio
   quedan cubiertos por `v0.1`.

## Reglas

- No editar versiones ni changelogs a mano: siempre `apply`. Si el resultado no convence, forzar con
  `--version` o corregir los commits antes de la release.
- No commitear, pushear, abrir PRs ni crear tags sin confirmación explícita del usuario.
- No reescribir tags existentes ni usar `--force`.
- El tag de etapa `etapa-<N>` de [CONTRIBUTE.md](../../../CONTRIBUTE.md) es independiente y convive
  con los tags por componente.
- Si `plan` no muestra componentes a versionar, decirlo y no crear la rama de release.
