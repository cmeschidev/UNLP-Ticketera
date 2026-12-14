# Tasks

## 1. ticketera-ui

- [x] 1.1 Sumar `ticketera-estadisticas` a `packages/ticketera-ui/pyproject.toml` (dependencia y
  `[tool.uv.sources]`) y regenerar `uv.lock`.
- [x] 1.2 Crear `ticketera_ui/estadisticas.py` con:
  - las vistas;
  - `formatear` y `hora`;
  - `vista_de_indicadores` y `vista_de_estado`;
  - `tarjeta_servicio`, movida literalmente desde el panel del dashboard.

  Tests unitarios con:
  - los formatos de la spec;
  - la hora en UTC−3;
  - `vista_de_estado`;
  - la compilación de la tarjeta.

## 2. Dashboard

- [x] 2.1 Reemplazar las vistas, `formatear`, `hora` y los componentes de la tarjeta en `panel.py` por
  los de `ticketera_ui.estadisticas`. `vista_de_servicios` usa `vista_de_indicadores`. Los tests del
  dashboard siguen pasando.

## 3. Documentación

- [x] 3.1 README de `ticketera-ui`: explicar el módulo `estadisticas`, con un ejemplo de mini dashboard
  (`vista_de_estado` y `tarjeta_servicio`).

## 4. Verificación

- [x] 4.1 Correr `ruff check`, `ruff format --check`, los tests de `ticketera-ui` y del dashboard, y
  `openspec validate --specs --strict`.
- [x] 4.2 Verificar en Docker, en un proyecto aparte y con los puertos corridos, que el panel del
  dashboard se ve igual que antes:
  - salud;
  - chips;
  - números;
  - tablas;
  - horas;
  - un servicio no disponible con su motivo.
  Resultado (2026-12-14): sin diferencias visuales. Se compararon capturas con Chrome headless (Playwright):
  - antes: el panel de `service/platform` sin este change;
  - después: este change mergeado con `dev` y `service/notifications` en un worktree, para que identity
    y notifications publiquen números y tablas.

  Las tarjetas, los chips, el badge de salud, los textos y las horas son iguales. Se ven los números con
  unidad y nota ("—" y "sin pendientes"), las tablas de identity y notifications, y sales detenido como
  "no disponible" con "error de conexión".
- [x] 4.3 Dar de baja el proyecto de verificación.
