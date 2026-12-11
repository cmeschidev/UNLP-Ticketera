# Tasks

## 1. Domain (catalog)

- [x] 1.1 Extender `Sector` con `asientos_por_fila`, validaciones por tipo y límites de capacidad (numerado <= 10.000, general <= 100.000). — Evidencia: `services/catalog/catalog/domain/sector.py`.
- [x] 1.2 Agregar entidad/valor `Asiento` y función pura de generación determinista (UUID5, A..Z/AA.., filas configurables con 10 bajo la restricción transitoria, última fila parcial). — Evidencia: `services/catalog/catalog/domain/sector.py` (`Asiento`, `asientos_de`, `nombre_de_fila`, `id_de_asiento`).
- [x] 1.3 Extender `Evento` para crear/actualizar/reemplazar sectores solo en borrador y validar publicación con >= 1 sector válido. — Evidencia: `services/catalog/catalog/domain/evento.py` (`crear_borrador`, `reemplazar_sectores`, `validar_publicacion`).
- [x] 1.4 Agregar errores de dominio para sectores inválidos, ids ajenos/duplicados y mutación de publicado. — Evidencia: `services/catalog/catalog/domain/errors.py` (`SectorInvalido`, `SectorNoPertenece`, `SectorDuplicado`, `PublicacionInvalida`).
- [x] 1.5 Tests unitarios de dominio: validaciones, generación, compatibilidad UUID5, inmutabilidad y publicación. — Evidencia: `tests/unit/test_domain_sector.py`, `tests/unit/test_domain_evento.py`.

## 2. Infrastructure (catalog)

- [x] 2.1 Agregar `asientos_por_fila` a `SectorRow` y crear `AsientoRow` con FK, unique `(sector_id,fila,numero)` e índice. — Evidencia: `services/catalog/catalog/infrastructure/models.py`.
- [x] 2.2 Actualizar `RepositorioEventos` y `sql.py` para crear/editar atómicamente evento+sectores+asientos (reemplazo completo, conservar ids existentes). — Evidencia: `services/catalog/catalog/infrastructure/sql.py` (transacción única, `_reemplazar_sectores`).
- [x] 2.3 Implementar lectura de sectores/asientos para detalle de gestión y preview (primeras 3 filas, hasta 10 asientos). — Evidencia: `services/catalog/catalog/infrastructure/sql.py` (`obtener_por_id`), `presentation/api/schemas.py` y `presentation/pages/owner_events.py`.
- [x] 2.4 Tests de integración de repositorio: atomicidad, reemplazo, ausencia/presencia de `sectores`, cascade, bloqueo/concurrencia con publicación, rollback total ante sector ajeno o fallo de persistencia y orden de creación. — Evidencia: `tests/integration/test_repositorio_eventos_sql_integracion.py`.

## 3. Migration (catalog)

- [x] 3.1 Crear migración Alembic aditiva (`down_revision=a3d8f2c6e9b1`) con columna, check, tabla `asiento` e índice. — Evidencia: `services/catalog/alembic/versions/b7e4c2a9d1f6_sectores_con_asientos.py`.
- [x] 3.2 Implementar backfill: `asientos_por_fila=10` para numerados existentes y generación de asientos con algoritmo compatible con Sales. — Evidencia: `b7e4c2a9d1f6_sectores_con_asientos.py` (`upgrade`, UUID5 namespace `5a1e5c47-0000-4000-8000-00000000a51e`).
- [x] 3.3 Agregar verificación automatizada (test/script de solo lectura) de conteos e ids esperados para sectores existentes. — Evidencia: `tests/integration/test_migrations.py` (1200 asientos, ids comparados contra `sales.domain.listado`).
- [x] 3.4 Documentar runbook de pre-check (backup, sin reservas activas, sin pagos pendientes) y rollback seguro. — Evidencia: `openspec/changes/etapa2-catalog-gestion-sectores-asientos/design.md`, sección de rollout/rollback.

## 4. Application / API (catalog)

- [x] 4.1 Actualizar `CrearEvento` para aceptar sectores opcionales y persistir atómicamente. — Evidencia: `services/catalog/catalog/application/use_cases.py`; `POST /api/v1/owner/events` acepta `sectores` opcionales.
- [x] 4.2 Actualizar `EditarEvento` para aceptar `sectores` opcional (`None` conserva, lista reemplaza) y aplicar transacción única. — Evidencia: `use_cases.py`, `infrastructure/sql.py`; `PUT /api/v1/owner/events/{evento_id}`.
- [x] 4.3 Actualizar `PublicarEvento` para exigir al menos un sector válido. — Evidencia: `use_cases.py` y `domain/evento.py::validar_publicacion`.
- [x] 4.4 Actualizar schemas (`EventoGestionIn` único para alta y edición, `SectorGestionIn/Out`, `EventoGestionOut`) y validaciones de campo. — Evidencia: `services/catalog/catalog/presentation/api/schemas.py`.
- [x] 4.5 Aplicar autorización: dueño gestiona sectores; admin puede editar metadatos sin `sectores`; admin con `sectores` => 403. — Evidencia: `use_cases.py` y `presentation/api/owner_events.py`.
- [x] 4.6 Tests de API: creación atómica, edición atómica, conservación por ausencia de `sectores`, 403/404/409/422, y OpenAPI actualizado. — Evidencia: `tests/unit/test_owner_events_api.py`, `tests/unit/test_owner_events_schemas.py`, `tests/integration/test_owner_events_api_integracion.py`.

## 5. Presentation UI (catalog)

- [x] 5.1 Extender formulario de alta/edición con sección de sectores (VIP inicial editable/eliminable, 10 asientos por fila deshabilitado). — Evidencia: `services/catalog/catalog/presentation/pages/owner_events.py`.
- [x] 5.2 Implementar preview informativa (primeras 3 filas, hasta 10 asientos, leyenda de totales). — Evidencia: `presentation/pages/owner_events.py` (`_preview_de`).
- [x] 5.3 Integrar guardado único con manejo de error sin éxito parcial y conservación de valores. — Evidencia: `presentation/pages/owner_events.py` (`crear`/`guardar`, `_sectores_para_guardar`).
- [x] 5.4 Extender borrador backend-only para incluir sectores y restaurarlos tras refresh de sesión. — Evidencia: `presentation/pages/owner_events.py` (`_capturar_borrador`, `_restaurar_borrador`).
- [x] 5.5 Mostrar sectores en solo lectura para eventos publicados; admin sin edición de sectores. — Evidencia: `presentation/pages/owner_events.py` (`puede_editar_sectores`, vista de solo lectura).
- [x] 5.6 Tests UI/funcionales de formulario: alta, edición, validaciones, preview, borrador recuperado, regresión Etapa I. — Evidencia: `tests/unit/test_pages_owner_events_sectores.py`, `test_pages_owner_events.py`, `test_pages_eventos.py`.

## 6. Security and preservation checks

- [x] 6.1 Tests de seguridad API: BOLA/IDOR de sector ajeno, ids inexistentes, ids duplicados, payload manipulado. — Evidencia: `tests/integration/test_owner_events_api_integracion.py`.
- [x] 6.2 Tests de autorización/inmutabilidad por API directa: owner ajeno, admin con `sectores`, evento publicado. — Evidencia: `tests/integration/test_owner_events_api_integracion.py`.
- [x] 6.3 Tests de entrada maliciosa/inyección en campos de sector (nombre/precio/capacidad/ids) verificando rechazo y no efecto. — Evidencia: `tests/integration/test_owner_events_api_integracion.py`.
- [x] 6.4 Verificación de preservación: ids de asientos backfilleados iguales a los generados por Sales para sectores existentes. — Evidencia: `tests/integration/test_migrations.py` (comparación con `sales.domain.listado`).

## 7. Verification

- [x] 7.1 Ejecutar `uv run pytest` de `services/catalog` y tests afectados. — Evidencia: `uv run pytest tests/unit -q` → 653 passed; `uv run pytest tests/integration -q` → 144 passed (797 en total).
- [x] 7.2 Ejecutar `openspec validate etapa2-catalog-gestion-sectores-asientos --strict`. — Evidencia: validación estricta sin errores.
- [x] 7.3 Verificar consistencia proposal/design/specs/tasks y ausencia de conflictos con specs/changes activos. — Evidencia: revisión de artefactos y `openspec validate --strict`.
- [x] 7.5 Actualizar docs de modelo de datos/README cuando se implemente el change (no en esta etapa). — Evidencia: `docs/modelo-de-datos/` (diccionario, convenciones, matriz, relaciones, decisiones y README).
- [x] 7.6 Actualizar el `Purpose` de `openspec/specs/catalog/event-management/spec.md` para reflejar que la gestión ahora incluye sectores y asientos, y el de la nueva capability si corresponde. — Evidencia: `openspec/specs/catalog/event-management/spec.md` (Purpose actualizado).

## Aplazamientos

- **Verificación desde clon limpio (antes tarea 7.4):** queda fuera del alcance de este change y
  se ejecutará al cierre de la Etapa II, cuando se libere espacio en disco. Consiste en verificar
  desde un clon limpio que `docker compose up --build` levanta el sistema y que la gestión de
  sectores funciona. No se ejecutó ni se registra como completada.
