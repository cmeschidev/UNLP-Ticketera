# Tasks

Todo el change es del microservicio `sales` (rama `feature/sales/etapa1-sales-integracion-catalog`).
Cada grupo deja pasar `uv run ruff check services/sales`, `uv run ruff format --check services/sales`
y los tests que nombra antes de seguir con el próximo.

## 1. sales / domain: mapeo del listado con datos provisorios

- [ ] 1.1 Crear `domain/listado.py` con `EventoListado`/`SectorListado` y `ParametrosProvisorios(duracion, owner_id)`, y `configuracion_desde_listado(evento, provisorios)` según design D2 (inicio en UTC−3, fin, ventana, estado `HABILITADO`, tipo, owner); verificar con tests unitarios de los escenarios "Fechas del evento" y "Owner provisorio" y de eventos inválidos (venta que empieza después del inicio, campos faltantes, id de sector inválido → `ConfiguracionInvalida`)
- [ ] 1.2 Generar los asientos de un sector numerado desde la capacidad (filas A..Z, AA.. de 10; ids `uuid5` estables por sector, fila y número); verificar con tests de capacidad 25 (A1..A10, B1..B10, C1..C5), 0, 260+ (fila `AA`), ids de 36 caracteres, estables entre llamadas y distintos entre sectores

## 2. sales / application: sincronización desde el listado

- [ ] 2.1 Agregar al puerto `CatalogoDeEventos` el método `listar() -> ListadoDeCatalog(eventos, completo)` y la fuente en memoria `FuenteFija(config)` para `SincronizarInventario` (design D3); hacer que un evento local `CANCELADO` no se reactive; verificar con los tests de `test_casos_inventario.py` adaptados y uno nuevo de "Evento cancelado"
- [ ] 2.2 Crear `SincronizarCatalogo` (ciclo): sincroniza cada evento del listado, saltea con aviso los inválidos y los de cambio comercial, y suspende los `HABILITADO` ausentes solo con `listado.completo` (design D3 y D5, con `suspender` en el puerto del repositorio); verificar con tests unitarios de primer ciclo, ciclo repetido sin cambios, evento inválido que no frena a los demás, cambio comercial con aviso, evento despublicado → `SUSPENDIDO`, vuelve → `HABILITADO`, `CANCELADO` sin cambios y listado incompleto sin suspensiones
- [ ] 2.3 Quitar `SembrarEventoDemo` y `domain/demo.py` (design D6) y adaptar los tests que los usaban; verificar con `uv run --package sales pytest services/sales/tests/unit -q` en verde

## 3. sales / infrastructure

- [ ] 3.1 Reescribir `catalog_client.py` como cliente del listado (design D1): paginación con `size=100` hasta `total` y tope de páginas, sin `Authorization`, clasificación de errores actual, `completo` falso si falta una página, y `obtener_configuracion(evento_id)` sobre el listado (404 → `EventoNoEncontrado`); generalizar `CatalogoResiliente` (reintentos + breaker); verificar con `test_catalog_client.py` reescrito (listado en 3 páginas, sin token en el request, 5xx/timeout, 4xx, cuerpo fuera de contrato, circuito abierto, evento no listado)
- [ ] 3.2 Implementar en `sql.py` `suspender(evento_id, ahora)` (solo `HABILITADO` → `SUSPENDIDO`) y la lectura de los ids de eventos `HABILITADO`; verificar con tests de integración en `test_repositorio.py`, incluida una suspensión que espera a una reserva en curso (`FOR SHARE`)
- [ ] 3.3 Agregar los settings `CATALOG_SYNC_INTERVALO_SEGUNDOS`, `SALES_DURACION_EVENTO_HORAS`, `SALES_OWNER_PROVISORIO_ID` y `CATALOG_UI_URL`, y quitar `SALES_DEMO_SEED`/`SALES_DEMO_OWNER_ID` (design D7) en `settings.py`, el container, `docker-compose.yml` y `.env.example`; verificar con `test_settings.py` (defaults y valores inválidos) y `docker compose config`

## 4. sales / presentation

- [ ] 4.1 Reemplazar la siembra del demo en el `lifespan` por la `TareaPeriodica` "sincronizacion_catalog" y adaptar `PUT /api/v1/events/{event_id}/inventory` para que use el listado sin pedir token propio (design D4); verificar con tests de integración: el `lifespan` crea los eventos de un catalog simulado y reintenta si catalog falla, y los escenarios de la notificación (`e-1` creado, no listado → 404, inválido → 502, catalog caído → 503, notificaciones simultáneas)
- [ ] 4.2 "Mis entradas" sin tickets enlaza al catálogo (`CATALOG_UI_URL` + `/events`) en lugar del evento demo; verificar con `test_pages.py`/test de la página

## 5. Documentación

- [ ] 5.1 Actualizar el README raíz (pasos 11 a 14 con el evento `e-1` de catalog y sus sectores `s-1`/`s-2`, y la tabla de variables), `services/sales/README.md`, `docs/sales/modelo-de-datos.md` (sincronización desde el listado y datos provisorios marcados como tales) y el `## Purpose` de `openspec/specs/sales/inventory-sync/spec.md` (sin el evento demo); verificar ejecutando los `curl` del README contra el stack del grupo 6
- [ ] 5.2 Agregar a `.scratch/sales-integracion-catalog/issues/02-owner-id-de-identity.md` que el listado no expone `owner_id` y en `spec.md` que la Etapa 2 usa owner provisorio; registrar en `docs/bitacora.md` la entrada del change (decisiones D1 a D7)

## 6. Verificación integral

- [ ] 6.1 Correr la suite completa de sales con la base y Redis (`uv run --package sales pytest services/sales/tests -q`), `uv run ruff check .`, `uv run ruff format --check .` y `openspec validate etapa1-sales-eventos-catalog --strict`; verificar que todo pasa
- [ ] 6.2 Con Docker: `docker compose up --build -d --wait` y comprobar que sales sincroniza `e-1`, `e-2` y `e-3` (disponibilidad con 100 asientos generados en "Platea numerada" de `e-1`), que una compra completa de `e-1` funciona con payments y que `900001`, si existía, queda `SUSPENDIDO` con sus tickets visibles
- [ ] 6.3 Desde un clon limpio y solo con Docker: `docker compose up --build` levanta todo el sistema y los pasos de sales del README ("Cómo levantar y verificar") funcionan como están escritos

## Workflow follow-up

- Commit de implementación: `feat(sales)!: eventos reales de catalog sin el evento demo`.
- Archivar con `/opsx:archive etapa1-sales-eventos-catalog`.
- Push de `feature/sales/etapa1-sales-integracion-catalog` y PR a `service/sales` con las dos etapas.
