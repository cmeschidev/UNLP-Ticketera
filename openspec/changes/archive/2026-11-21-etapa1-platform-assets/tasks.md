# Tasks

Microservicio: `platform` (infraestructura compartida, Etapa I). Branch:
`feature/platform/etapa1-platform-assets`, desde `feature/platform/etapa1-platform-auth`
(`service/platform` todavía no tiene integrados los changes anteriores).

## 1. Directorio `assets/`

- [x] 1.1 Crear `assets/` en la raíz con `brand/logo.svg`, `brand/favicon.svg`, `styles/ticketera.css` (variables CSS de colores y tipografía) y `README.md` (qué va y qué no, rutas `/shared/...`, no editar las copias de los servicios, solo recursos livianos); verificar que los SVG son XML válido

## 2. Paquete `ticketera-assets`

- [x] 2.1 Crear `packages/ticketera-assets/` (layout `src/`, módulo `ticketera_assets`, sin dependencias) con `tests/unit/`; verificar que `uv sync --all-packages` lo instala y que `uv.lock` se actualizó
- [x] 2.2 Implementar `find_shared_assets(start)` (variable `TICKETERA_SHARED_ASSETS_DIR` o primer directorio superior con `uv.lock` y `assets/`) y `sync_shared_assets(service_dir)` (copia por contenido, escritura atómica, borrado de archivos y directorios sobrantes, advertencia sin excepción si no hay origen). Escribir tests unitarios de cada escenario de la spec: primera sincronización, variable de entorno, sin cambios (fechas de modificación iguales), archivo modificado, archivo borrado, sincronizaciones simultáneas con hilos y origen inexistente; verificar con `uv run pytest` en el paquete
- [x] 2.3 Crear `packages/ticketera-assets/README.md` con la convención para los servicios (`rxconfig.py`, `.gitignore`, Dockerfile y rutas `/shared/...`); verificar que los fragmentos usan solo nombres exportados en `ticketera_assets/__init__.py`

## 3. Documentación y verificación

- [x] 3.1 Agregar `assets/` y `ticketera-assets` a la estructura del monorepo en `README.md` y una sección sobre los assets compartidos; verificar que los enlaces apuntan a archivos existentes
- [x] 3.2 Ejecutar `uv sync --locked` y `uv run pytest` en los paquetes; verificar que todo pasa
- [x] 3.3 Ejecutar `docker compose build` y verificar que el sistema se construye igual que antes del change (no agrega contenedores)
- [x] 3.4 Ejecutar `openspec validate etapa1-platform-assets --strict` y `openspec validate --specs --strict`; verificar que no hay errores

## Workflow follow-up

- Agregar la entrada del change en `docs/bitacora.md` y archivar con `/opsx:archive etapa1-platform-assets`.
- Abrir el PR de `feature/platform/etapa1-platform-assets` contra `service/platform`.
- Seguir con `etapa1-catalog-base`, el primer servicio que usa los assets compartidos.
