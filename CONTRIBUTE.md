# Cómo contribuir

Este documento describe el flujo de trabajo del repositorio: branches, changes de OpenSpec,
tests, cierre de etapas y documentación. Se mantiene actualizado cada vez que el flujo cambia.

## Branches

| Branch | Contenido | Se actualiza con |
|---|---|---|
| `main` | Versión estable entregada. Cada entrega lleva un tag `etapa-<N>`. | PR **solo desde `dev`**. |
| `dev` | Integración de todos los microservicios: acá se prueba el sistema completo antes de entregar (sale de `main`). | PR desde `service/<servicio>` cuando el servicio está estable. |
| `service/<servicio>` | Rama de integración de un microservicio (sale de `dev`). | PR desde sus `feature/<servicio>/...`. |
| `feature/<servicio>/<change>` | Un change de OpenSpec (sale de `service/<servicio>`). | Commits del change. |

El recorrido de un cambio es `feature/<servicio>/<change>` → `service/<servicio>` → `dev` → `main`.

- No se hacen commits ni pushes directos a `main`, `dev` ni `service/*`: todo entra por PR.
- A `main` solo entra `dev`: ningún `service/*` ni `feature/*` se mergea directo en `main`. A
  `dev` solo entran ramas `service/*`, y a cada `service/<servicio>`, solo sus
  `feature/<servicio>/...`. El workflow [`flujo-de-ramas`](.github/workflows/flujo-de-ramas.yml)
  rechaza cualquier PR que no respete este recorrido.
- La infraestructura compartida que no pertenece a ningún microservicio (workspace uv,
  `docker-compose.yml`, `packages/`, CI, convenciones del repositorio) es el pseudo-servicio
  `platform`: usa `service/platform` y `feature/platform/<change>`.

Para empezar un change:

```bash
git switch service/<servicio>
git pull
git switch -c feature/<servicio>/<change>
```

### Protección de ramas en GitHub

El workflow solo marca el PR como fallido: **hoy GitHub no impide el merge ni los pushes
directos**, porque la protección de ramas no está disponible en un repositorio privado de una
cuenta gratuita. Hasta entonces, no mergear un PR con el check `origen-del-pr` en rojo y no
pushear directo a `main`, `dev` ni `service/*`. Lo mismo vale para el check `ruff` del workflow
`lint`.

Si el repositorio pasa a GitHub Pro o a público, un administrador configura una vez, en
**Settings → Rules → Rulesets**, una regla para `main`, `dev` y `service/*` con:

- **Require a pull request before merging** (bloquea los pushes directos);
- **Require status checks to pass**, con los checks `origen-del-pr` (workflow `flujo-de-ramas`)
  y `ruff` (workflow `lint`);
- **Block force pushes**.

## Changes y etapas

Los requerimientos de [`docs/requerimientos.pdf`](docs/requerimientos.pdf) se entregan en tres
etapas. Cada etapa se implementa como varios changes chicos de OpenSpec:

- **Un change por microservicio.** Si una funcionalidad abarca varios servicios, se divide en
  un change por servicio.
- **Nombre:** `etapa<N>-<servicio>-<tema>`, por ejemplo `etapa1-platform-base` o
  `etapa1-identity-auth`.
- **Branch:** `feature/<servicio>/etapa<N>-<servicio>-<tema>`, por ejemplo
  `feature/platform/etapa1-platform-base`.

## Ciclo de OpenSpec

1. **Proponer:** `/opsx:propose <change>` genera `proposal.md`, las specs delta, `design.md` y
   `tasks.md` en `openspec/changes/<change>/`. Se revisan y ajustan antes de implementar
   (`/opsx:explore` sirve para pensar alternativas; `/opsx:update` para revisar el plan).
2. **Implementar:** `/opsx:apply <change>` recorre `tasks.md`. Cada tarea incluye sus tests y se
   marca como hecha solo cuando su verificación pasa.
3. **Archivar:** `/opsx:archive <change>`, desde el feature branch, cuando todas las tareas están
   hechas y todos los tests pasan. Antes de archivar:
   - agregar la entrada del change en [`docs/bitacora.md`](docs/bitacora.md);
   - ejecutar `openspec validate --specs --strict`.

   El archivo hace un único commit con el código, los tests, las specs sincronizadas, la entrada
   de la bitácora y el archivo del change. Después (requiere [GitHub CLI](https://cli.github.com/)):

   ```bash
   git push -u origin feature/<servicio>/<change>
   gh pr create --base service/<servicio>
   ```

Comandos útiles: `openspec list` (changes activos), `openspec status --change <change>` y
`openspec validate <change> --strict`.

## Skills de agentes

Los skills (`SKILL.md`) del proyecto viven en **`.agents/skills/<nombre>/`**, la única fuente.
Es la carpeta estándar de [`npx skills`](https://skills.sh/), así que los usan también otros
clientes (Codex, Cursor, Gemini CLI, ...).

- **Claude Code** no busca skills en `.agents/`: para cada uno hay un puntero en
  `.claude/skills/<nombre>/SKILL.md`, con el mismo `name` y `description` y un cuerpo que manda a
  leer y seguir `.agents/skills/<nombre>/SKILL.md`. Los scripts, licencias y demás archivos del
  skill están solo en `.agents/`.
- **Al agregar o modificar un skill:** se edita en `.agents/skills/`. Si cambian su `name` o su
  `description`, se actualiza también el frontmatter del puntero.
- **Excepción:** los skills `openspec-*` los genera el CLI de OpenSpec (`openspec init` /
  `openspec update`) en `.claude/skills/` y se dejan ahí.
- **Skills de terceros:** se copian sin cambios, con su `LICENSE` y el commit de origen en el
  mensaje del commit. Antes de instalar un skill, se leen completos su `SKILL.md` y sus scripts
  (ver el skill `skill-finder`).

## Tests

Requisitos: [uv](https://docs.astral.sh/uv/) y, para los tests de integración, Docker.

```bash
uv sync --all-packages       # una vez, desde la raíz
cd packages/ticketera-dbtools  # o la carpeta del servicio o paquete
uv run pytest                # unitarios e integración
uv run pytest -m "not integration"  # solo unitarios (sin Docker)
uv run pytest -m integration        # solo integración
```

- Cada servicio y paquete tiene `tests/unit/` (sin base de datos ni red) y
  `tests/integration/` (con dependencias en contenedores, marcados con `integration`).
- Todo change que agrega o modifica comportamiento incluye los tests que lo cubren, y todos los
  tests deben pasar antes de archivar.
- Los tests de integración levantan PostgreSQL efímero con
  [testcontainers](https://testcontainers.com/); no usan la base del `docker-compose.yml`.

### Lint y formato (ruff)

Todo el código Python sigue una única configuración de [ruff](https://docs.astral.sh/ruff/),
definida en el `pyproject.toml` raíz y válida para todos los servicios y paquetes. `uv sync`
instala ruff con la versión fijada en `uv.lock`. Antes de commitear, desde la raíz o desde la
carpeta de un servicio:

```bash
uv run ruff check --fix   # lint, con las correcciones automáticas seguras
uv run ruff format        # formato
uv run ruff check && uv run ruff format --check   # lo mismo que verifica la CI
```

- **Excepciones:** una regla se desactiva solo en la línea afectada, con su código y el motivo:
  `except Exception:  # noqa: BLE001 - el relay no tiene que morir`. Un `# noqa` sin código es
  un error.
- **Editor:** en VS Code, la extensión **Ruff** (`charliermarsh.ruff`) muestra los hallazgos y
  formatea al guardar con `"editor.formatOnSave": true` y
  `"[python]": {"editor.defaultFormatter": "charliermarsh.ruff"}`. Usa la configuración
  del repositorio.
- **`git blame`:** el reformateo inicial está en [`.git-blame-ignore-revs`](.git-blame-ignore-revs).
  Para que `git blame` lo saltee: `git config blame.ignoreRevsFile .git-blame-ignore-revs` (GitHub
  lo hace solo).
- **Ramas abiertas con conflictos de formato:** correr `uv run ruff format` y
  `uv run ruff check --fix` en la rama, commitear, y recién después mergear la rama destino. Los
  conflictos que queden son cambios reales.

## CI

- [`flujo-de-ramas`](.github/workflows/flujo-de-ramas.yml): en cada PR contra `main`, `dev` o
  `service/*`, verifica que la rama de origen respete el recorrido de la sección "Branches".
- [`lint`](.github/workflows/lint.yml): en cada PR contra `main`, `dev` o `service/*`, el check
  `ruff` corre `ruff check` y `ruff format --check` con la versión de `uv.lock`, y marca los
  hallazgos como anotaciones en el diff del PR. Instala solo ruff, sin las dependencias de los
  servicios, así que tarda segundos. Un push nuevo cancela la ejecución anterior del mismo PR.

> **Pendiente:** el resto de la CI se define en el change `etapa1-platform-ci`. Ejecutará en cada
> PR `uv sync --locked --all-packages`, los tests de los miembros afectados y
> `openspec validate --specs --strict`, y un PR no podrá mergearse si falla.

## Cierre de etapa y tags

Una etapa se cierra cuando:

1. todos sus changes están archivados;
2. cada `service/*` involucrado está mergeado en `dev`;
3. desde un clon limpio de `dev`, el sistema completo levanta con `docker compose up --build`,
   siguiendo la sección "Cómo levantar y verificar" del [README](README.md);
4. `dev` está mergeado en `main` por PR;
5. [`docs/bitacora.md`](docs/bitacora.md) tiene la entrada de resumen de la etapa.

Entonces se crea el tag sobre `main` (desde el PR mergeado, no con un commit directo):

```bash
git switch main
git pull
git tag etapa-<N>
git push origin etapa-<N>
```

El trabajo de la etapa N+1 no se mergea de `dev` a `main` antes de que exista el tag `etapa-<N>`.

### Versiones de los componentes (semver)

Cada servicio y paquete del workspace tiene su versión semántica en su `pyproject.toml`, su
`CHANGELOG.md` y un tag `<componente>-vX.Y.Z` en `main` (por ejemplo `identity-v0.2.0`). La versión
se calcula a partir de los commits convencionales que tocaron su carpeta desde su último tag. Un
cambio incompatible (`!` o `BREAKING CHANGE:`) sube el major (el minor en 0.x), `feat` sube el
minor y `fix`/`perf`/`revert` el patch. Los demás tipos no versionan.

La release acompaña el paso `dev` → `main`. La prepara el skill
[`semver`](.agents/skills/semver/SKILL.md): el commit `chore(release)` entra por
`feature/platform/release-<fecha>` → `service/platform` → `dev` → `main`, y los tags se crean sobre
`main` después del merge. Para ver qué versión toca sin cambiar nada:

```bash
python .agents/skills/semver/scripts/semver.py plan --ref origin/dev
```

## Bitácora de documentación

[`docs/bitacora.md`](docs/bitacora.md) tiene una entrada por change archivado y una por cierre
de etapa, con este formato:

```markdown
## AAAA-MM-DD — <change> (Etapa <N>)

**Resumen:** qué se hizo, en una o dos oraciones.

**Decisiones:**
- decisión tomada y por qué.

**Problemas:**
- problema encontrado y cómo se resolvió (o "Ninguno").
```

Las entradas se agregan al final, en orden cronológico.
