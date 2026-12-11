# Tasks

Todo el change es del microservicio `sales` (rama `feature/sales/etapa1-sales-integracion-catalog`).
Cada grupo deja pasar `uv run ruff check services/sales`, `uv run ruff format --check services/sales`
y los tests que nombra antes de seguir con el prÃ³ximo.

## 1. sales / domain: tipo de los ids de catalog

- [x] 1.1 Agregar el tipo `IdCatalogo` (str validado con `^[A-Za-z0-9_-]{1,36}$`, design D2) y la validaciÃ³n de `owner_id` como texto de 1 a 64 (D3) en el dominio, reemplazando `_id` en `configuracion.py`; verificar con tests unitarios nuevos de formatos vÃ¡lidos (`e-1`, UUID, `900001`) e invÃ¡lidos (vacÃ­o, 37 caracteres, espacio, `/`, `int`)
- [x] 1.2 Cambiar a `str` los ids de catalog y a `str` el `owner_id` en `configuracion.py`, `inventario.py`, `reservas.py` (incluido el hash de idempotencia, D5), `compras.py`, `puertos.py` y `demo.py` (ids `"900001"`, `"900101"`, `"900102"`, asientos `"9001001"`..., D6); verificar con `uv run --package sales pytest services/sales/tests/unit -q` despuÃ©s de adaptar las fÃ¡bricas de `tests/unit/fabricas.py` y los tests de dominio

## 2. sales / application

- [x] 2.1 Cambiar las firmas de `application/inventario.py`, `reservas.py` y `compras.py` a `evento_id: str` y `owner_id` texto (`SembrarEventoDemo` guarda `str(settings.demo_owner_id)`); verificar con los tests de casos de uso (`test_casos_inventario.py`, `test_casos_reservas.py`, `test_casos_compras.py`) en verde

## 3. sales / infrastructure: migraciÃ³n y persistencia

- [x] 3.1 Crear la revisiÃ³n de Alembic posterior a `b7d1c4e9a2f0` (D4): borrar y recrear las FKs a `estado_venta_evento.evento_id`, pasar las 9 columnas de ids a `VARCHAR(36)` y `owner_id` a `VARCHAR(64)` con `USING ::text`, y convertir a string los ids de catalog en `outbox.datos`; verificar con un test de integraciÃ³n que siembra datos numÃ©ricos con la revisiÃ³n anterior, aplica la nueva y comprueba ids, FKs, Ã­ndices Ãºnicos (incluido `uq_sales_ticket_asiento_evento`) y el outbox
- [x] 3.2 Implementar el downgrade con la verificaciÃ³n previa (D4): si hay ids no numÃ©ricos u owners que no son UUID, error que nombra tabla, columna y valor, sin cambios; verificar con tests de integraciÃ³n del downgrade exitoso con datos numÃ©ricos y del rechazo con un evento `e-1`
- [x] 3.3 Actualizar `infrastructure/models.py` (columnas `String(36)`/`String(64)` y FKs) y los repositorios `sql.py`, `reservas_sql.py` y `compras_sql.py`; verificar con `tests/integration/test_repositorio_*.py` usando ids de texto (los contadores `itertools.count(...)` de los tests pasan a prefijos de texto) y que `alembic check` no detecte diferencias entre modelos y migraciones
- [x] 3.4 Adaptar `infrastructure/catalog_client.py` para leer ids y `owner_id` como texto sin `int()`/`uuid.UUID()`, rechazando con `CATALOG_INVALID_CONFIGURATION` un id fuera del formato; verificar con `test_catalog_client.py` (ids de texto, id invÃ¡lido)

## 4. sales / presentation: API

- [x] 4.1 Cambiar `EventId` en `presentation/api/inventario.py` a `str` con `pattern` (D2) y los schemas de `schemas.py` (`SincronizacionOut`, `AsientoOut`, `SectorOut`, `DisponibilidadOut`, `ItemIn`, `ItemReservaOut`, `ReservaIn`, `ReservaOut`, `OrdenOut`, `TicketOut`, `TicketDetalleOut`) a `str` con `strict=True` en las entradas, con ejemplos de texto; verificar con `test_api.py` e integraciÃ³n: ids como strings en las respuestas, 404 para `abc`, 422 para un id de 37 caracteres y para `"evento_id": 900001` (escenarios de los deltas de `sales/availability`, `sales/inventory-sync` y `sales/reservations`), y que `/openapi.json` documente los ids como `string`
- [x] 4.2 Verificar idempotencia y concurrencia con ids de texto: reintento idÃ©ntico de `POST /api/v1/reservations` con la misma clave (200, misma reserva) y `test_compras_concurrencia.py`/tests de concurrencia de reservas en verde

## 5. sales / presentation: pÃ¡ginas

- [x] 5.1 Cambiar `evento_id` a `str` en los States de `evento.py`, `reserva.py`, `compra.py` y `mis_entradas.py`, validar el segmento de `/eventos/{id}` con el formato de D2 (D7) y concatenar strings en los links; verificar con `test_pages.py`, `test_pagina_compra.py` y `test_pagina_entrada.py` en verde y un test nuevo de `/eventos/e-1` (id de texto aceptado) y `/eventos/<37 caracteres>` (no encontrado)

## 6. DocumentaciÃ³n

- [x] 6.1 Actualizar `docs/sales/modelo-de-datos.md` (tipos de las columnas, punto abierto 1 resuelto del lado de sales), `services/sales/README.md` y los `curl` del README raÃ­z con los ids como strings; verificar ejecutando los `curl` del README contra el stack del grupo 7
- [x] 6.2 Registrar en `docs/bitacora.md` la entrada del change (decisiones D1 a D7 y el riesgo del hash de idempotencia); verificar que la entrada nombra el change y la etapa

## 7. VerificaciÃ³n integral

- [x] 7.1 Correr la suite completa de sales con la base y Redis levantados (`uv run --package sales pytest services/sales/tests -q`) y `openspec validate etapa1-sales-ids-catalog --strict`; verificar que todo pasa
- [x] 7.2 Sobre la base local existente (sin `down -v`): `docker compose up --build -d --wait` y comprobar que sales aplica la migraciÃ³n, que las compras y tickets anteriores siguen en `/mis-entradas`, y que una reserva y compra nueva del evento demo funciona de punta a punta con payments
- [x] 7.3 Desde un clon limpio y solo con Docker: `docker compose up --build` levanta todo el sistema y los pasos de sales del README ("CÃ³mo levantar y verificar") funcionan como estÃ¡n escritos

## Workflow follow-up

- Commit de implementaciÃ³n: `refactor(sales)!: ids de catalog como texto`.
- Archivar con `/opsx:archive etapa1-sales-ids-catalog` (sincroniza los deltas en `openspec/specs/sales/`).
- Seguir con la Etapa 2 (`etapa1-sales-eventos-catalog`) en la misma rama.
