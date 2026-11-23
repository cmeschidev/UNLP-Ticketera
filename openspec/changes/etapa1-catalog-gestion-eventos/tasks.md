# Tasks

Microservicio: `catalog`, **Etapa 1 (Core)**. Branch:
`feature/catalog/etapa1-catalog-gestion-eventos`, creada desde `service/catalog`. Artefactos:
`proposal.md`, `design.md`, `specs/catalog/event-management/spec.md` y este `tasks.md`.

Convención cerrada: rutas `/api/v1/owner/...`, tag `owner-events`, rutas de Reflex
`/owner/events...`; dominio, casos de uso, repositorios y DTOs en español; `estado` derivado
`"borrador"`/`"publicado"` desde `publicado`; `owner_id` desde `Principal.user_id`; campos JSON
iguales a `EventoOut` más `estado` y `owner_id`; envoltura `items`/`page`/`size`/`total`.

## 0. OpenSpec y decisiones (`catalog`)

- [x] 0.1 Confirmar las decisiones abiertas restantes (zona horaria de referencia
  `America/Argentina/Buenos_Aires`, borradores completos, `publicado` como único estado,
  publicación sin sectores, last-write-wins, UI incluida, semilla demo sin reasignar, campo
  `direccion`); el rol global de `admin` ya quedó aprobado. No ejecutar comandos que modifiquen
  el repositorio hasta la aprobación

## 1. Dominio (`catalog`)

- [x] 1.1 Agregar `crear_borrador`, `editar_basico`, `publicar`, `validar_publicacion` y los errores,
  con `ZONA_REFERENCIA = ZoneInfo("America/Argentina/Buenos_Aires")`, comparación de `inicio` y
  `inicio_venta` como timestamps completos, rechazo de `inicio_venta` naive y hora local
  inexistente; sin columnas nuevas ni `version_evento`. Escribir tests unitarios de transiciones,
  textos, reloj fijo, límites horarios (hora ya pasada, instante exacto, venta igual/antes/después
  del inicio) y publicación sin sectores, y verificarlos con `uv run pytest tests/unit`

## 2. Aplicación (`catalog`)

- [ ] 2.1 Implementar los cinco casos de uso calculando el filtro en el caso de uso: `None` para
  `admin`, `Principal.user_id` para el propietario y 404 para otro `event_owner`; `listar_por_owner`
  exige `owner_id` real y solo lo usa "Mis eventos" con `event_owner`; la edición/publicación nunca
  escribe `owner_id`, `id` ni `estado`. Escribir tests unitarios con repo en memoria de owner,
  admin sin `event_owner`, owner ajeno 404, 403 de admin en listado propio, 409, paginación,
  límites horarios y propagación de `CatalogoNoDisponible`, y verificarlos con
  `uv run pytest tests/unit`

## 3. Infraestructura y migración (`catalog`)

- [ ] 3.1 Implementar los métodos del repositorio con `owner_id: str | None` provisto por el caso
  de uso: `WHERE id = :id AND (:owner_id IS NULL OR owner_id = :owner_id)` en lectura y
  `... AND publicado = false AND (:owner_id IS NULL OR owner_id = :owner_id)` en escritura, todo
  enlazado; `None` nunca llega del request. Cablear en `Container` sin conectar al importar;
  escribir tests unitarios del fake y verificarlos con `uv run pytest tests/unit`
- [ ] 3.2 Generar solo la migración del índice `(owner_id, publicado, fecha_inicio, id)` (sin columna
  de zona horaria). Escribir tests de integración con testcontainers de migración, índice,
  downgrade, inyección SQL, doble publicación simultánea, admin sin `event_owner` y 503/500,
  y verificarlos con `uv run pytest -m integration`

## 4. API (`catalog`)

- [ ] 4.1 Agregar `EventoGestionIn`, `EventoGestionOut` y `PaginaEventosPropios` con `extra="forbid"`,
  importes como cadena y `estado` derivado; escribir tests unitarios del contrato y del ejemplo de
  respuesta, y verificarlos con `uv run pytest tests/unit`
- [ ] 4.2 Agregar el router con `require_roles("event_owner")` en colección y
  `require_roles("admin", "event_owner")` en las tres rutas por `evento_id`; documentar 403 para
  admin en "Mis eventos" y 404 para owner ajeno; registrar en `create_app()`. Escribir tests
  unitarios de OpenAPI y matriz 401/403, y verificarlos con `uv run pytest tests/unit`
- [ ] 4.3 Escribir tests de integración HTTP con tokens reales: crear/listar con `event_owner`,
  admin sin `event_owner` 403 en colección pero 200 en detalle/edición/publicación ajena con
  `owner_id` inalterado, owner ajeno 404, borrador visible solo al owner, publicado visible en
  `GET /api/v1/events`, `Origin` inválido 403, token de servicio 403, doble publicación, reintento
  y todos los límites horarios con reloj fijo; verificarlos con `uv run pytest -m integration`

## 5. Interfaz y documentación (`catalog`)

- [ ] 5.1 Implementar `/owner/events` y `/owner/events/nuevo` solo para `event_owner`, y
  `/owner/events/{evento_id}` para `event_owner` o `admin`; sin ruta ni enlace `/admin/...`.
  Escribir tests unitarios de estados, roles (admin ve detalle pero no listado), aviso "Sin
  permiso", XSS y persistencia de `owner_id`, y verificarlos con `uv run pytest tests/unit`
- [ ] 5.2 Crear `docs/mockups/catalog/owner-events.svg` y actualizar `services/catalog/README.md` y
  la sección "Cómo levantar y verificar" del `README.md` raíz con las rutas, el recorrido del owner
  demo y la limitación "sin sectores"; verificar enlaces y rutas documentadas

## 6. Verificación final

- [ ] 6.1 Agregar la entrada en `docs/bitacora.md` y ejecutar `openspec validate etapa1-catalog-gestion-eventos --strict` y `openspec validate --specs --strict`
- [ ] 6.2 Desde un clon limpio y solo con Docker, verificar además: login `admin@ticketera.local`,
  abrir por id un evento ajeno, editarlo y publicarlo sin que cambie `owner_id`; con
  `owner@ticketera.local`, confirmar que el listado propio sigue igual y que un segundo owner
  recibe 404; confirmar que `/admin/events` no existe y que los eventos de hoy con hora pasada se
  rechazan al publicar
- [ ] 6.3 Ejecutar `uv run pytest` completo de `catalog`; archivar el change y abrir el PR contra `service/catalog`
