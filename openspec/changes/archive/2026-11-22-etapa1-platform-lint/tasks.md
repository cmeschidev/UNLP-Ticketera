# Tasks

## 1. platform: configuración y dependencia

- [x] 1.1 Crear `feature/platform/etapa1-platform-lint` desde `service/platform` sincronizada con `dev`, y verificar con `git log origin/dev..HEAD` que no falta nada de `dev`
- [x] 1.2 Agregar ruff en un grupo `lint` (`uv add --group lint ruff`) y `[tool.uv] default-groups = ["dev", "lint"]` en el `pyproject.toml` raíz; verificar que `uv sync` lo instala, que `uv run ruff --version` muestra la versión de `uv.lock` y que `uv run --frozen --only-group lint ruff --version` funciona sin instalar los servicios
- [x] 1.3 Agregar `[tool.ruff]`, `[tool.ruff.lint]`, `flake8-bugbear.extend-immutable-calls` e `isort.known-first-party` según el design (decisión 2); verificar que `uv run ruff check` desde la raíz y desde `services/payments/` reporta los mismos hallazgos para los archivos de payments, y que un archivo de prueba con `Depends(...)` como valor por defecto no se reporta como `B008` mientras un `# noqa` sin código sí se reporta como `PGH004`

## 2. Todos los miembros: reformateo y correcciones automáticas (commit 1)

- [x] 2.1 Correr `uv run ruff format .` y `uv run ruff check --fix .` (solo correcciones seguras) y verificar que `uv run ruff format --check .` pasa y que solo quedan los hallazgos que necesitan revisión manual (`BLE001`, `B017`, `B023`, `SIM105`, `SIM117`, `E741`)
- [x] 2.2 Revisar en el diff que ningún import con efecto secundario (modelos SQLModel, páginas Reflex, `noqa: F401`) se haya borrado y que no haya cambios fuera de formato, imports y anotaciones; verificar con `git diff --stat` y una lectura de los archivos con imports borrados
- [x] 2.3 Correr las suites completas, unitarias e integración, de identity, catalog, sales, payments y de los cuatro paquetes (`uv run pytest` en cada carpeta) y verificar que pasan todas sin tocar ningún test; commitear como `style: formato y correcciones automáticas de ruff`
- [x] 2.4 Crear `.git-blame-ignore-revs` con el hash del commit 2.3 y verificar que `git blame --ignore-revs-file .git-blame-ignore-revs` sobre un archivo reformateado muestra los autores anteriores

## 3. Todos los miembros: correcciones manuales (commit 2)

- [x] 3.1 packages (`ticketera-logging`, `ticketera-assets`, `ticketera-auth`, `ticketera-dbtools`): resolver los hallazgos con el criterio del design (decisión 4), con `noqa: <regla> - <motivo>` donde capturar todo es parte del contrato; verificar que `uv run ruff check packages` pasa y que las suites de los cuatro paquetes pasan
- [x] 3.2 identity: resolver los hallazgos (health checks y relay del outbox con `noqa` justificado, excepciones concretas en el resto, `B017` en tests); verificar con `uv run ruff check services/identity` y su suite completa
- [x] 3.3 catalog y sales: resolver los hallazgos de sus health checks y tests; verificar con `uv run ruff check services/catalog services/sales` y sus suites
- [x] 3.4 payments: resolver los hallazgos (health checks, tareas periódicas, `B017` del test del circuit breaker, `B023`/`SIM`); verificar con `uv run ruff check services/payments` y su suite completa, incluidos los tests de integración
- [x] 3.5 Verificar que `uv run ruff check .` y `uv run ruff format --check .` pasan sobre todo el repositorio y que `git grep -nE "noqa(\s*$|[^:])"` no encuentra `noqa` genéricos; commitear como `fix: correcciones del linter de ruff`

## 4. platform: CI y documentación (commit 3)

- [x] 4.1 Crear `.github/workflows/lint.yml` según el design (decisión 5): `pull_request` contra `main`, `dev` y `service/**`, `permissions: contents: read`, concurrencia por PR, `actions/checkout` y `astral-sh/setup-uv` fijadas por SHA con su versión en un comentario, `persist-credentials: false`, `ruff check --output-format=github` y `ruff format --check --diff`; verificar la sintaxis con `actionlint` (vía `uvx` o docker) si está disponible, o revisando el YAML contra la documentación de las acciones
- [x] 4.2 Actualizar `CONTRIBUTE.md`: ruff antes de commitear en "Tests", la extensión de VS Code con formateo al guardar, el check `lint` en "CI" y en "Protección de ramas en GitHub" como obligatorio, `.git-blame-ignore-revs`, y qué hacer con una rama abierta que entra en conflicto por formato; verificar que cada comando documentado corre como está escrito
- [x] 4.3 Pushear la rama, abrir el PR a `service/platform` y verificar en GitHub que el check `lint` corre y pasa; además, con un commit temporal en una rama descartable (un import sin usar y un archivo mal formateado), verificar que falla, que muestra las anotaciones en el diff y que un push siguiente cancela la ejecución anterior; borrar después la rama descartable y su PR

## 5. Verificación integral

- [x] 5.1 Desde un clon limpio de la rama y solo con Docker, correr `docker compose up --build` (las imágenes de a una si hace falta memoria) y verificar que los siete contenedores quedan `healthy`, que `docker compose exec payments sh -c "command -v ruff"` no encuentra ruff en ninguna imagen de servicio, y que los flujos del README funcionan: login en identity, páginas de catalog y sales con sesión, y en payments `/simulador`, checkout, pago aprobado y liquidación

## Workflow follow-up

- Archivar el change con su entrada en `docs/bitacora.md`, sincronizar la spec nueva `platform/code-quality` y correr `openspec validate --specs --strict`.
- Después del merge en `dev`, pedirle al dueño del repo que marque `ruff` como check obligatorio en la protección de `main`, `dev` y `service/*`.
