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
  inexistente; sin columnas nuevas ni `version_evento`. Aplicar `inicio_venta < inicio` en alta,
  edición y publicación, con el mensaje «El inicio de venta debe ser anterior a la fecha y hora del
  evento». Escribir tests unitarios de transiciones,
  textos, reloj fijo, límites horarios (hora ya pasada, instante exacto, venta antes/igual/después
  del inicio) y publicación sin sectores, y verificarlos con `uv run pytest tests/unit`

## 2. Aplicación (`catalog`)

- [x] 2.1 Implementar los cinco casos de uso calculando el filtro en el caso de uso: `None` para
  `admin`, `Principal.user_id` para el propietario y 404 para otro `event_owner`; `listar_por_owner`
  exige `owner_id` real y solo lo usa "Mis eventos" con `event_owner`; la edición/publicación nunca
  escribe `owner_id`, `id` ni `estado`. Escribir tests unitarios con repo en memoria de owner,
  admin sin `event_owner`, owner ajeno 404, 403 de admin en listado propio, 409, paginación,
  límites horarios y propagación de `CatalogoNoDisponible`, y verificarlos con
  `uv run pytest tests/unit`

## 3. Infraestructura y migración (`catalog`)

- [x] 3.1 Implementar los métodos del repositorio con `owner_id: str | None` provisto por el caso
  de uso: `WHERE id = :id AND (:owner_id IS NULL OR owner_id = :owner_id)` en lectura y
  `... AND publicado = false AND (:owner_id IS NULL OR owner_id = :owner_id)` en escritura, todo
  enlazado; `None` nunca llega del request. Cablear en `Container` sin conectar al importar;
  escribir tests unitarios del fake y verificarlos con `uv run pytest tests/unit`
- [x] 3.2 Generar solo la migración del índice `(owner_id, publicado, fecha_inicio, id)` (sin columna
  de zona horaria). Escribir tests de integración con testcontainers de migración, índice,
  downgrade, inyección SQL, doble publicación simultánea, admin sin `event_owner` y 503/500,
  y verificarlos con `uv run pytest -m integration`

## 4. API (`catalog`)

- [x] 4.1 Agregar `EventoGestionIn`, `EventoGestionOut` y `PaginaEventosPropios` con `extra="forbid"`,
  importes como cadena y `estado` derivado; escribir tests unitarios del contrato y del ejemplo de
  respuesta, y verificarlos con `uv run pytest tests/unit`
- [x] 4.2 Agregar el router con `require_roles("event_owner")` en colección y
  `require_roles("admin", "event_owner")` en las tres rutas por `evento_id`; documentar 403 para
  admin en "Mis eventos" y 404 para owner ajeno; registrar en `create_app()`. Escribir tests
  unitarios de OpenAPI y matriz 401/403, y verificarlos con `uv run pytest tests/unit`
- [x] 4.3 Escribir tests de integración HTTP con tokens reales: crear/listar con `event_owner`,
  admin sin `event_owner` 403 en colección pero 200 en detalle/edición/publicación ajena con
  `owner_id` inalterado, owner ajeno 404, borrador visible solo al owner, publicado visible en
  `GET /api/v1/events`, `Origin` inválido 403, token de servicio 403, doble publicación, reintento
  y todos los límites horarios con reloj fijo; verificarlos con `uv run pytest -m integration`

## 5. Interfaz y documentación (`catalog`)

- [x] 5.1 Implementar `/owner/events` y `/owner/events/nuevo` solo para `event_owner`, y
  `/owner/events/{evento_id}` para `event_owner` o `admin`; sin ruta ni enlace `/admin/...`.
  Escribir tests unitarios de estados, roles (admin ve detalle pero no listado), aviso "Sin
  permiso", XSS y persistencia de `owner_id`, y verificarlos con `uv run pytest tests/unit`
- [x] 5.2 Crear `docs/mockups/catalog/owner-events.svg` y actualizar `services/catalog/README.md` y
  la sección "Cómo levantar y verificar" del `README.md` raíz con las rutas, el recorrido del owner
  demo y la limitación "sin sectores"; verificar enlaces y rutas documentadas

## 6. Verificación final

- [x] 6.1 Agregar la entrada en `docs/bitacora.md` y ejecutar `openspec validate
  etapa1-catalog-gestion-eventos --strict` y `openspec validate --specs --strict`. Las dos
  validaciones se ejecutaron el 2026-12-01: change válido y 33 specs válidas.
- [ ] 6.2 **DIFERIDA POR DECISIÓN DE ALCANCE (2026-12-01). No ejecutada.** Desde un clon limpio y
  solo con Docker se debía verificar: login `admin@ticketera.local`, abrir por id un evento ajeno,
  editarlo y publicarlo sin que cambie `owner_id`; con `owner@ticketera.local`, confirmar que el
  listado propio sigue igual y que un segundo owner recibe 404; confirmar que `/admin/events` no
  existe y que los eventos de hoy con hora pasada se rechazan al publicar. Motivo: no existe un
  segundo usuario con rol `event_owner` y el responsable de la feature aceptó el riesgo residual
  respaldado por la cobertura automatizada de API e integración. No se presenta como ejecutada ni
  aprobada.
- [x] 6.3 Ejecutar `uv run pytest` completo de `catalog` (518 casos en verde el 2026-12-01) y
  archivar el change; el PR se abre contra `service/catalog` desde
  `feature/catalog/etapa1-catalog-gestion-eventos-ui`.

## 7. Corrección del formulario y regla temporal estricta (`catalog`)

- [x] 7.1 Agregar primero una prueba de regresión que inspeccione el `on_submit` del componente
  renderizado y demuestre que el alta conectaba `guardar` con `evento_id=""`; verificar que falla
  por esa causa antes de tocar el código de producción
- [x] 7.2 Cablear el componente compartido: `crear` en alta y `guardar` en edición, propagando el
  handler por `_pagina_formulario` y `_estado_formulario`. Cubrir el `on_submit` real de ambas
  páginas, la persistencia con el UUID del `Principal`, el redirect con el `id` creado, la
  aparición en "Mis eventos", la recuperación por id y la conservación del `owner_id`
- [x] 7.3 Validar los siete campos como obligatorios en el formulario, con todos los errores
  simultáneos por campo, campos inválidos resaltados, valores conservados y permanencia en el
  formulario; sin `alert()` ni mensaje único. Mantener el backend sin cambios y `_form_a_datos`
  como envoltorio compatible
- [x] 7.4 Aplicar la regla estricta `inicio_venta < inicio` en crear, editar y publicar, con el
  mensaje «El inicio de venta debe ser anterior a la fecha y hora del evento» junto al campo, en
  `America/Argentina/Buenos_Aires`. Actualizar tests de dominio, casos de uso, DTOs e integración
  para rechazar igualdad y venta posterior
- [x] 7.5 Mostrar el formulario con fondo blanco, contraste oscuro, placeholders, ayudas,
  obligatorios visibles y estética TiketeAR, sin stylesheet nueva ni cambios globales
- [x] 7.6 Persistir las confirmaciones «Evento guardado correctamente como borrador», «Evento
  guardado correctamente.» y «Evento publicado correctamente. Ya es visible en el catálogo público y
  no se puede editar.», visibles tras el redirect del alta y nunca en fallos. Cubrir notificaciones
  y errores en tests
- [x] 7.7 Ejecutar la suite completa de `catalog`, `openspec validate etapa1-catalog-gestion-eventos
  --strict`, `openspec validate --specs --strict` y los dos comandos exactos de Ruff de CI; corregir
  fallos. No reconstruir contenedores, no marcar 6.2/6.3, no archivar ni hacer commit

## 8. Usabilidad, validación de contenido y seguridad de la interfaz (`catalog`)

- [x] 8.1 Actualizar `proposal.md`, `design.md`, el spec delta y este `tasks.md` con los recorridos,
  los textos de confirmación, el modal, la validación de contenido, el cambio de contrato de
  `descripcion`/`direccion`, la notificación one-shot y el hallazgo CSRF confirmado
- [x] 8.2 Actualizar `docs/mockups/catalog/` con la referencia visual oscura, los tres recorridos,
  el formulario con errores, el modal, el detalle publicado y las notificaciones
- [x] 8.3 Agregar primero pruebas de regresión que fallan por: `noValidate`, errores simultáneos y
  dependientes, `aria-invalid`/`aria-describedby`, ausencia de UUID, mensajes, modal, cancelación,
  detalle publicado, notificación one-shot y contenido inválido en dominio/API
- [x] 8.4 Centralizar la normalización y validación de contenido en el dominio; reutilizarla en
  `EventoGestionIn` y en `_validar_formulario`, con `descripcion` y `direccion` obligatorias en alta
  y edición, sin sanitizadores ni dependencias nuevas
- [x] 8.5 Refactorizar `owner_events.py`: superficie oscura, controles claros y legibles, form
  controlado con revalidación, vista de edición separada del detalle publicado, modal con el texto
  aprobado y notificaciones one-shot en estado de Reflex
- [x] 8.6 Implementar los tres recorridos: alta y edición vuelven a Mis eventos, publicación
  confirma y vuelve a Mis eventos, y el administrador sin `event_owner` conserva el acceso por id
- [x] 8.7 Verificar que las confirmaciones no se generen por URL, que no aparezcan en fallos y que
  las ramas de autorización y propiedad sigan cubiertas
- [x] 8.8 Ejecutar la suite completa de `catalog`, `openspec validate etapa1-catalog-gestion-eventos
  --strict`, `openspec validate --specs --strict` y los dos comandos exactos de Ruff de CI
- [x] 8.9 Registrar en el informe final las limitaciones que requieren comprobación manual de
  contraste, cursor e interacción real. No reconstruir `catalog`, no modificar datos activos, no
  marcar 6.1–6.3, no archivar ni hacer commit

## 9. Preservación del borrador ante el vencimiento de la sesión (`catalog`)

- [x] 9.1 Actualizar `proposal.md`, `design.md`, el spec delta y este `tasks.md` con el defecto
  reproducido el 30/11/2026, el comportamiento esperado, el aviso ámbar exacto, el TTL provisional
  de 3600 s, los criterios de aceptación y la matriz de verificación; no archivar el change
- [x] 9.2 Agregar primero pruebas de regresión que fallen con el código anterior: vencimiento entre
  carga y submit sin escrituras, recuperación con y sin `auth_refreshed=1`, autofill presente solo
  en `form_data`, usuario distinto, operación distinta, TTL vencido, evento publicado, cancelación
  explícita, descarte tras éxito y publicación, administrador autorizado, no hidratación al cliente
  y aviso ámbar renderizado
- [x] 9.3 Implementar el borrador backend-only en `FormularioEventoState`: captura de los siete
  campos antes de `_principal_o_respuesta`, vínculo a `user_id` y operación, descarte explícito de
  borradores incompatibles antes de reasignar usuario u operación, restauración solo tras
  autorización y TTL de 3600 s; limpiar el borrador tras éxito, publicación, cancelación explícita
  o expiración y no restaurar ediciones sobre publicados
- [x] 9.4 Distinguir doble submit secuencial de concurrente: el test secuencial conserva el bloqueo
  de `guardando` y el concurrente documenta que el flag no garantiza idempotencia
- [x] 9.5 Ejecutar la suite unitaria de `catalog` y registrar el resultado antes/después; no
  reconstruir Docker en esta intervención
- [x] 9.6 Registrar en `.scratch/etapa1-catalog-gestion-eventos/issues/04-preservacion-borrador-sesion.md`
  los hechos e inferencias del 30/11 y preparar los insumos para el ADR y el informe de testing, sin
  presentar una decisión arquitectónica transversal como aprobada. La entrada en `docs/bitacora.md`
  queda para el archivado (6.1)
- [x] 9.7a Verificación manual en navegador con Identity en TTL 30 del vencimiento entre carga y
  submit, la restauración con el aviso ámbar y la ausencia de cambios netos en `catalog.evento`;
  Identity restaurado a `ACCESS_TOKEN_TTL_SECONDS=900`. La evidencia no demuestra ausencia de
  escrituras intermedias, solo ausencia de cambios netos.
- [ ] 9.7b **DIFERIDA POR DECISIÓN DE ALCANCE (2026-12-01). No ejecutada.** Verificación manual en
  navegador del descarte del borrador por usuario distinto, operación distinta y expiración. Queda
  cubierta solo por tests unitarios; el responsable de la feature aceptó el riesgo residual
  respaldado por esa cobertura. No se presenta como ejecutada ni aprobada.
- [x] 9.7c Dejar fuera de alcance la renovación manual entre pestañas y la limpieza de
  `auth_refreshed=1`; la causa del fallo entre pestañas no se determinó y un segundo vencimiento
  redirige al login.
- [x] 9.8 Autorizado el cierre definitivo el 2026-12-01: archivar el change, hacer un único commit y
  abrir el PR contra `service/catalog`. No sincronizar con `dev`, no incorporar el PR #99 y no
  implementar UX13–UX25 en esta intervención.

## 10. Cierre documental

- [x] 10.1 Crear `docs/adr/0001-preservacion-formulario-renovacion-sesion.md` con la decisión local
  aceptada y la decisión transversal pendiente de consenso. Sin imágenes: la evidencia se registra
  en texto.
- [x] 10.2 Crear `.scratch/etapa1-catalog-gestion-eventos/pruebas.md` con las matrices automatizada y
  manual, los resultados, la evidencia de auditoría, los límites y las pruebas pendientes sin
  declararlas aprobadas.
- [x] 10.3 Actualizar el issue 04 con estado, criterios y referencias cruzadas al ADR y a
  `pruebas.md`, sin duplicar los hechos del incidente.
- [x] 10.4 Registrar en `pruebas.md` el hallazgo de `log_entry` vacío, sin investigarlo ni proponer
  solución en este cierre.
- [x] 10.5 Registrar la discrepancia de hashes como no concluyente.
- [x] 10.6 Dejar UX13–UX25 únicamente como referencia a una feature posterior; la lista se
  proporcionará oportunamente.
- [x] 10.7 Ejecutar `openspec validate etapa1-catalog-gestion-eventos --strict` y
  `openspec validate --specs --strict` sobre el cierre documental.
- [x] 10.8 Mantener la entrada de `docs/bitacora.md` para el archivado (`6.1`), según
  `CONTRIBUTE.md`.
- [x] 10.9 Registrar `6.2` y `9.7b` como verificaciones manuales diferidas por decisión de alcance,
  con su justificación y el riesgo residual aceptado por el responsable de la feature, sin
  presentarlas como ejecutadas ni aprobadas.
- [x] 10.10 Registrar los resultados finales aceptados: 518 tests de `catalog` en verde (0 fallidos,
  0 omitidos), Ruff limpio y ambas validaciones de OpenSpec válidas; infraestructura y datos activos
  sin cambios.
