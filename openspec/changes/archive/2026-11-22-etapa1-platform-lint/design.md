# Design

## Context

- El workspace uv tiene la raíz `ticketera` (`package = false`), con un grupo `dev` de pytest,
  testcontainers, fastapi y httpx, y ocho miembros en `services/*` y `packages/*`. Ningún
  `pyproject.toml` tiene `[tool.ruff]`.
- **Medición con ruff 0.8.6**, línea de 120, reglas `E,F,W,I,UP,B,SIM,BLE`, sobre los 246
  archivos:
  - `ruff format` reformatea 90 (con línea de 100 serían 174).
  - `E501`: 216 líneas largas. Casi todas son strings de mensajes, textos de páginas Reflex y
    comentarios que el formateador no corta.
  - `I001`: 127 imports desordenados. Se corrigen solos.
  - `B008`: 51. Todos son `Depends(...)`, `Query(...)`, `Header(...)` de FastAPI.
  - `UP007` y `UP035`: 24 anotaciones `Optional`/`Union` e imports de `typing`. Se corrigen solos.
  - `BLE001`: 10 `except Exception`, en los health checks y en los relays y tareas periódicas.
  - Además: 4 `SIM117`, 4 `SIM300`, 3 `B017`, 3 `SIM105`, 1 `B023`, 1 `E741` y 3 menores
    corregibles.
- Ya hay 33 `# noqa` con código (`E402`, `F401`, `BLE001`, `S102`, `E731`) y ninguno genérico.
- La única CI es `flujo-de-ramas.yml`, con `permissions: {}`, sin acciones de terceros, que corre
  en `pull_request` contra `main`, `dev` y `service/**`.
- `.vscode/` está en `.gitignore`.

**Microservicios afectados:** ninguno cambia de comportamiento, contratos, roles, endpoints,
eventos ni datos. Se reformatea y corrige código de todos (identity, catalog, sales, payments) y
de los cuatro paquetes. No hay agregados, eventos de dominio, caché, concurrencia sobre datos ni
interacciones nuevas entre servicios.

## Goals / Non-Goals

**Goals:**
- Una sola configuración en el `pyproject.toml` raíz, que cumpla los requisitos de
  [`platform/code-quality`](specs/platform/code-quality/spec.md).
- Dejar el repositorio en cero hallazgos sin cambiar comportamiento, con un historial que permita
  revisar el reformateo aparte de las correcciones.
- Un check `lint` en la CI que sea rápido (sin instalar las dependencias de los servicios) y seguro.

**Non-Goals:**
- Chequeo de tipos (mypy o pyright). Queda para otro change de `platform/code-quality`.
- Reglas de seguridad (`S`), de docstrings (`D`) o de nombres (`N`). Se pueden sumar después,
  de a una.
- Hooks de pre-commit: agregan otra herramienta y otra instalación por clon. El check de la CI y
  la extensión del editor cubren la necesidad.
- La CI de tests y de `openspec validate` (change `etapa1-platform-ci`). Este change agrega solo el
  workflow de lint, que ese change puede absorber o dejar aparte.

## Decisions

### 1. Ruff como herramienta única de lint y formato

Ruff reemplaza flake8, isort, pyupgrade y black con una sola herramienta y una sola configuración,
y tarda milisegundos sobre todo el repo. Es de Astral, como uv, y el código ya usa sus códigos en
los `noqa`.

*Alternativas:* black + flake8 + isort (tres herramientas, tres configuraciones, más lento) y
pylint (lento y ruidoso, sin formateador).

### 2. Configuración en el `pyproject.toml` raíz

```toml
[tool.ruff]
line-length = 120
target-version = "py312"
extend-exclude = ["**/.web", "**/reflex.lock", "openspec"]

[tool.ruff.lint]
select = ["E", "F", "W", "I", "UP", "B", "SIM", "BLE", "PGH004"]
ignore = ["E501"]

[tool.ruff.lint.flake8-bugbear]
extend-immutable-calls = [
    "fastapi.Depends", "fastapi.Query", "fastapi.Header", "fastapi.Path",
    "fastapi.Body", "fastapi.Form", "fastapi.Cookie", "fastapi.Security",
    # fábricas de ticketera-auth que devuelven un Depends
    "ticketera_auth.require_roles", "ticketera_auth.require_service",
    "ticketera_auth.fastapi.require_roles", "ticketera_auth.fastapi.require_service",
]

[tool.ruff.lint.isort]
known-first-party = [
    "identity", "catalog", "sales", "payments",
    "ticketera_auth", "ticketera_logging", "ticketera_dbtools", "ticketera_assets",
]
```

- **Una sola configuración para todo el repo:** ruff toma el `pyproject.toml` más cercano que
  tenga `[tool.ruff]` e ignora los que no lo tienen. Los miembros no tienen la sección, así que
  desde cualquier carpeta se aplica la de la raíz, y un servicio nuevo la hereda sin hacer nada.
- **Línea de 120:** es el estilo actual del código. Con 100 se reformatearían 174 archivos y
  se cortarían muchas firmas y llamadas que hoy se leen bien en una línea.
- **`openspec/` excluido:** ruff (desde la 0.17) también formatea los bloques de código Python
  de los Markdown. En los README eso deja los ejemplos consistentes con el código, pero los
  artefactos de OpenSpec, sobre todo los archivados, son historia y no se reformatean.
- **`E501` ignorada:** el formateador ya mantiene el código en 120. Lo que queda son strings y
  comentarios largos, y cortarlos a mano empeora la lectura y no evita ningún bug. Es la
  configuración recomendada por ruff cuando se usa su formateador.
- **`PGH004`:** prohíbe los `noqa` sin código de regla.
- **`extend-immutable-calls`:** los `Depends` de FastAPI se evalúan una vez por diseño del
  framework. Marcarlos con `noqa` uno por uno serían 51 comentarios de ruido.
- **`known-first-party`:** el orden de imports queda igual desde la raíz que desde un miembro.
  Sin esto, ruff clasificaría `payments` o `ticketera_auth` como terceros según desde dónde
  se lo corra.
- **Formateador:** valores por defecto de ruff, compatibles con black (comillas dobles, espacios).
  No se configura nada más.

### 3. Ruff en un grupo `lint` propio, por defecto en `uv sync`

`uv add --group lint ruff`, más `[tool.uv] default-groups = ["dev", "lint"]` en la raíz:

- **Local:** `uv sync` lo instala junto con pytest, y `uv run ruff ...` usa la versión de `uv.lock`.
- **CI:** `uv run --frozen --only-group lint ruff ...` instala solo ruff, sin las dependencias de
  los servicios ni testcontainers, y el job dura unos segundos.
- **Imágenes:** los Dockerfiles corren `uv sync --locked --package <servicio> --no-dev`, que
  instala las dependencias del servicio y no los grupos de la raíz, así que ruff no debería entrar.
  Como `default-groups` podría cambiar ese comportamiento, se verifica en la imagen construida. Si
  ruff aparece, se agrega `--no-default-groups` a los Dockerfiles.

*Alternativas:* meterlo en el grupo `dev`, que obliga a la CI a instalar todo `dev`; o usar
`uvx ruff@X.Y.Z`, que fija la versión en dos lugares (el workflow y la documentación) en vez de en
el lockfile.

### 4. Reformateo y correcciones en commits separados

1. **Config y reformateo.** `[tool.ruff]`, el grupo `lint` y `uv.lock`, más `ruff format .` y
   `ruff check --fix .` solo con correcciones seguras (`I001`, `UP`, `W291`, `E401`, `F401`,
   `SIM300`). Es puro reformateo: el diff no cambia el AST salvo en imports y anotaciones.
2. **Correcciones manuales**, revisadas una por una, según el criterio de abajo.
3. **CI y documentación.** `.github/workflows/lint.yml` y `CONTRIBUTE.md`.

Hay un archivo `.git-blame-ignore-revs` en la raíz con el hash del commit 1, para que
`git blame` (y GitHub) salteen el reformateo.

**Criterio para los hallazgos manuales:**
- **`BLE001`:** queda con `# noqa: BLE001 - <motivo>` donde capturar todo es parte del contrato:
  - los health checks, que tienen que responder "no listo" ante cualquier falla de la base o Redis;
  - los relays y tareas periódicas, que no deben morir;
  - el logging, que no debe romper el servicio;
  - `ticketera_assets.sync`, que re-lanza la excepción.

  En el resto se captura la excepción concreta.
- **`B017`** (`pytest.raises(Exception)`): se usa la excepción concreta. Si es genérica a
  propósito, como en el test del circuit breaker con fallas variadas, va `noqa` con el motivo.
- **`SIM105`, `SIM117`:** se aplican (`contextlib.suppress`, `with` combinados) salvo que empeoren
  la lectura.
- **`B023`, `E741`:** se corrigen siempre (capturar la variable del loop, renombrar `l`).

Cada corrección se valida corriendo las suites del miembro tocado.

### 5. Workflow `lint`

```yaml
name: lint
on:
  pull_request:
    branches: [main, dev, "service/**"]
permissions:
  contents: read
concurrency:
  group: lint-${{ github.event.pull_request.number }}
  cancel-in-progress: true
jobs:
  ruff:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@<sha>        # v4, fijada por commit
        with: { persist-credentials: false }
      - uses: astral-sh/setup-uv@<sha>      # fijada por commit
      - run: uv run --frozen --only-group lint ruff check --output-format=github .
      - if: ${{ !cancelled() }}        # informa el formato aunque falle el paso anterior
        run: uv run --frozen --only-group lint ruff format --check --diff .
```

- **Fijar las acciones por SHA:** una acción de terceros con tag móvil puede cambiar sin aviso.
  Los SHA se buscan al implementar y se anotan con su versión.
- **Permisos:** solo lectura, y `persist-credentials: false` para que el token no quede disponible
  en el job. El workflow nunca hace push. No interpola datos del PR en scripts: `flujo-de-ramas`
  usa la misma regla.
- **Salida:** `--output-format=github` hace que los hallazgos aparezcan como anotaciones en el
  diff del PR, y `--diff` muestra cómo quedaría formateado cada archivo.
- **Concurrencia:** un push nuevo cancela la ejecución anterior del mismo PR.
- **Checks obligatorios:** se documenta en `CONTRIBUTE.md` que `ruff` (el job de `lint`) se suma a
  los checks obligatorios de `main`, `dev` y `service/*`. Lo configura el dueño del repo en GitHub.

```mermaid
sequenceDiagram
    participant Dev as Desarrollador
    participant GH as GitHub
    participant CI as Job lint (ubuntu)
    Dev->>GH: push a la rama del PR
    GH->>CI: pull_request (cancela la ejecución previa del PR)
    CI->>CI: checkout (sin credenciales) + setup-uv
    CI->>CI: uv run --frozen --only-group lint ruff check
    CI->>CI: ruff format --check --diff
    CI-->>GH: estado del check + anotaciones por línea
    GH-->>Dev: merge bloqueado si falla (check obligatorio)
```

### 6. Uso local y documentación

`CONTRIBUTE.md` suma:
- en "Tests", correr `uv run ruff check --fix` y `uv run ruff format` antes de commitear;
- la extensión `charliermarsh.ruff` de VS Code con formateo al guardar. Va como recomendación en
  el documento, porque `.vscode/` está ignorado;
- el check `lint` en la sección CI;
- `.git-blame-ignore-revs` y `git config blame.ignoreRevsFile .git-blame-ignore-revs`.

### 7. Docker Compose

Sin cambios: no hay contenedores, puertos, healthchecks ni datos de demo nuevos. La verificación
final reconstruye las imágenes desde un clon limpio para confirmar que el reformateo no rompió el
arranque.

## Risks / Trade-offs

- **Una corrección "segura" cambia el comportamiento.** Por ejemplo, `F401` borra un import que se
  usaba por efecto secundario, como el registro de modelos de SQLModel o de páginas de Reflex.
  → Esos imports ya llevan `noqa: F401`. Después del commit 1 corren todas las suites (unitarias e
  integración) y se levanta el sistema con Docker.
- **Conflictos de formato en ramas abiertas.** → Hoy no hay ramas de features con código abiertas.
  `CONTRIBUTE.md` explica cómo rebasear: correr `uv run ruff format` en la rama y mergear.
- **Reflex compila las páginas Python a JS en el build**, y un cambio de sintaxis en
  `presentation/pages/` podría alterar la compilación. → El reformateo no cambia el AST. Igual,
  la verificación final reconstruye las imágenes y recorre las páginas.
- **Actualizar ruff puede traer reglas o formato nuevos.** → La versión está fijada en `uv.lock`.
  Actualizarla es un PR propio que corre `ruff format` y `ruff check` y revisa el diff.
- **Una regla molesta lleva a llenar el código de `noqa`.** → Toda excepción nombra la regla y el
  motivo. Si una regla junta muchos `noqa`, se discute desactivarla en la configuración en vez de
  silenciarla línea por línea.

## Migration Plan

1. Rama `feature/platform/etapa1-platform-lint` desde `service/platform`, sincronizada con `dev`.
2. Los tres commits de la decisión 4, con las suites de tests verdes después de cada uno.
3. PR → `service/platform` → `dev`. El check `lint` corre por primera vez en ese PR.
4. El dueño del repo agrega `ruff` a los checks obligatorios de la protección de ramas.
5. **Rollback:** revertir el merge. Para desactivar solo el bloqueo, quitar el check de la
  protección de ramas o borrar `lint.yml`.

## Open Questions

- ¿Conviene que el change `etapa1-platform-ci` absorba `lint.yml` en un único workflow `ci`?
  Se decide al proponer ese change. No afecta este.
