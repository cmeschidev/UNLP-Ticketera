# I4 — Preservación del borrador ante el vencimiento de la sesión

Status: done
Change OpenSpec: [`etapa1-catalog-gestion-eventos`](../../../openspec/changes/archive/2026-12-01-etapa1-catalog-gestion-eventos/proposal.md)
Spec: [`catalog/event-management`](../../../openspec/specs/catalog/event-management/spec.md)
Origen: reproducción controlada del 2026-11-30 con Identity en `ACCESS_TOKEN_TTL_SECONDS=30`
Prioridad: alta

## Contexto

Durante la prueba con TTL corto de Identity, un submit del formulario de alta se perdió al vencer la
sesión: el envío disparó la renovación del token, la página volvió con `auth_refreshed=1` y el
formulario apareció vacío. No se creó ningún evento. El change incorpora la alternativa A,
exclusivamente en `catalog`, para conservar y recuperar el borrador sin reintentar escrituras.

## Hechos (evidencia del 2026-11-30)

- Identity se recreó con `ACCESS_TOKEN_TTL_SECONDS=30`; `healthy`, variable aplicada y
  `load_settings()=30`. Se conservaron `identity-keys`, `pgdata`, `redisdata`, montajes, imagen e
  IDs del resto de contenedores; `alembic current = heads = 9b41e7c05a2d` y `catalog.evento` con
  ocho filas baseline.
- El frame `crear` se emitió a las 20:55 ART con los siete campos, incluidas claves duplicadas
  `evento_`/`evento-`.
- En el mismo segundo, `GET /api/v1/auth/refresh` respondió 302 con
  `next=http://localhost:3002/owner/events/nuevo/`. El login previo había sido a las 23:50:06Z.
- La página volvió a `/owner/events/nuevo/?auth_refreshed=1` con el formulario vacío y no hubo alta.
- PostgreSQL conservó ocho filas y ninguna con el nombre de prueba: el snapshot quedó idéntico al
  baseline.
- El TTL efectivo de aceptación fue de unos 60 s: `exp = iat + 30` y la validación admite hasta
  `exp + LEEWAY_SECONDS` (30). La cookie `Max-Age=30` desaparece antes, pero el header del handshake
  sigue válido.
- `FormularioEventoState` usa el state manager DISK (`rxconfig` sin `redis_url`), por lo que el
  estado sobrevive la recarga de la página dentro de la misma sesión de Reflex.

## Inferencias (no verificadas de punta a punta)

- `crear` y `guardar` resuelven la sesión con `_principal_o_respuesta` antes de `_sincronizar_campos`;
  el redirect de renovación descarta el último `form_data`.
- Al volver, `on_load_nuevo` limpia el formulario y no queda ningún borrador que restaurar.
- Los valores autocompletados por el navegador solo existen en `form_data` al enviar, porque no
  disparan `on_change` y el estado puede no reflejarlos.
- Un campo declarado backend-only con `_backend` en Reflex 0.11.0 queda fuera de `base_vars` (no se
  hidrata al cliente) y sí se serializa en el state manager DISK. Verificado con un State mínimo:
  `_b` aparece en `__fields__` con `_backend=True`, no aparece en `base_vars` y sí en
  `__getstate__()`; el delta enviado al cliente no lo incluye.

## Decisión implementada (no es una decisión arquitectónica transversal)

La decisión y sus alternativas están en el
[ADR-0001](../../../docs/adr/0001-preservacion-formulario-renovacion-sesion.md); acá se registra la
implementación concreta en `catalog`.

Alternativa A, solo en `catalog`:

- Borrador backend-only declarado con campos privados: `_borrador`, `_usuario_autorizado` y
  `_operacion_autorizada`.
- Captura de los siete campos desde `form_data` antes de resolver la sesión, con `usuario_id`,
  operación (`nuevo` o `detalle:<evento_id>`) y `guardado_en`.
- Descarte explícito del borrador incompatible (otro usuario, otra operación o TTL vencido) **antes**
  de reasignar usuario y operación. Nunca se reetiquetan datos ajenos.
- Restauración solo tras autorización, identidad y operación coincidentes; aviso ámbar exacto:
  «Recuperamos los datos de tu formulario. Revisalos y volvé a guardar.».
- TTL provisional: 3600 s.
- Descarte tras alta o edición exitosa, publicación, cancelación explícita («Descartar») o
  expiración. No se restauran ediciones sobre eventos publicados.
- La renovación de sesión solo redirige: no ejecuta escrituras automáticas.
- No se modifican `ticketera-auth`, Identity ni otros servicios; no se resuelve la persistencia de
  `auth_refreshed=1`; no se sube el TTL de Identity; no se guardan tokens en
  `localStorage`/`sessionStorage`.

## Matriz de pruebas de regresión

Resumen de escenarios. La matriz completa, con nombres exactos de tests, límites y evidencia, está en
[`pruebas.md`](../pruebas.md).

Primero se agregaron las pruebas y se las ejecutó contra el código anterior: fallaron porque el
estado no tenía `_borrador` (`KeyError: '_borrador'`) y porque los handlers no capturaban ni
restauraban nada. Después de la implementación, la suite unitaria de `catalog` quedó en **98
passed** (`uv run pytest services/catalog/tests/unit/test_pages_owner_events.py -q`; suite unitaria
completa: 425 passed).

- Vencimiento entre carga y submit: conserva los siete campos, no escribe y sella usuario/operación.
- Recuperación tras renovar, con y sin `auth_refreshed=1`.
- Autofill presente únicamente en `form_data`.
- Usuario distinto: descarta sin restaurar ni reetiquetar.
- Operación distinta: descarta y no pisa el otro evento.
- TTL vencido (3600 s o más): descarta.
- Evento publicado: no restaura la edición pendiente.
- Cancelación explícita: limpia borrador, aviso y campos, y no reaparece.
- Éxito de alta y de publicación: descarta borrador y aviso.
- Administrador autorizado: recupera su edición y conserva el `owner_id`.
- No hidratación: `_borrador`, `_usuario_autorizado` y `_operacion_autorizada` tienen
  `_backend=True` y no están en `base_vars`.
- Aviso ámbar renderizado en el formulario.
- Sesión cambiada sin recargar: si el submit llega sin identidad verificable (por ejemplo, un
  usuario sin permiso), el borrador recién capturado se descarta en lugar de quedar bajo el usuario
  anterior.
- Doble submit secuencial bloqueado por `guardando`; doble submit concurrente documentado como no
  idempotente (puede ejecutar el caso de uso dos veces). No se afirma idempotencia.

## Cierre documental

- Decisión local, alternativas y decisión transversal pendiente:
  [ADR-0001](../../../docs/adr/0001-preservacion-formulario-renovacion-sesion.md).
- Matriz de pruebas, resultados y limitaciones: [`pruebas.md`](../pruebas.md).
- La entrada en `docs/bitacora.md` queda para el archivado (`6.1`), según `CONTRIBUTE.md`.
- La verificación manual del 30/11 cubrió el vencimiento, la restauración con aviso ámbar y la
  ausencia de cambios netos en la base. El descarte por usuario, operación y expiración en navegador
  sigue pendiente (`9.7b`).
- La decisión transversal **no** está aprobada: el ADR solo registra la solución local de `catalog`.

## Criterios de aceptación

- [x] OpenSpec actualizado con el defecto, el comportamiento esperado, los criterios y las tareas de
  verificación, sin archivar.
- [x] Pruebas de regresión agregadas antes de la corrección y fallando con el código anterior.
- [x] Implementación de la alternativa A en `catalog`, con TTL 3600 y aviso ámbar exacto.
- [x] Suite unitaria de `catalog` en verde.
- [x] Verificación manual en navegador del vencimiento, la restauración con aviso ámbar y la
  ausencia de cambios netos en la base, con Identity en TTL 30.
- [x] Descarte por usuario y por operación en navegador (`9.7b`), verificado el 2026-12-14. El descarte
  por expiración (TTL fijo de 3600 s) queda cubierto solo por los tests unitarios.
- [x] Restauración de Identity a `ACCESS_TOKEN_TTL_SECONDS=900` al cerrar el ciclo de pruebas.
- [x] Entrada en `docs/bitacora.md`: la cubre la entrada del cierre de la Etapa II.

## Comments

- 2026-11-30: incidente reproducido con evidencia de navegador, logs de Identity y PostgreSQL.
- 2026-11-30: alternativa A aprobada solo para `catalog`; pruebas de regresión e implementación
  completadas, 98 tests unitarios de páginas y 425 de la suite unitaria en verde. Queda la
  verificación manual y la restauración del TTL de Identity.
- 2026-12-01: Identity restaurado a `ACCESS_TOKEN_TTL_SECONDS=900`. Verificación manual parcial:
  edición y persistencia, notificación one-shot, cancelación del modal, privacidad del borrador,
  publicación, detalle de solo lectura, visibilidad pública y sincronización con Sales. Cliente
  denegado en las tres rutas de gestión; admin denegado en colección y alta, con detalle permitido.
  No hay segundo usuario `event_owner`. Queda pendiente el descarte por usuario/operación/expiración
  en navegador (`9.7b`). Documentos de cierre: `docs/adr/0001-...` y `pruebas.md`.
- 2026-12-01: **cierre definitivo autorizado por el responsable de la feature.** Validación final
  aceptada: 518 tests de `catalog` en verde (0 fallidos, 0 omitidos), Ruff limpio y ambas
  validaciones de OpenSpec válidas. `9.7b` y `6.2` quedan **diferidas por decisión de alcance, no
  ejecutadas**, con el riesgo residual aceptado y respaldo en la cobertura automatizada. No se
  realizaron más pruebas manuales. Change archivado; ADR-0001 y `pruebas.md` actualizados.
- 2026-12-03: estado normalizado de `cerrado-verificacion-manual-diferida` a `ready-for-human`. La implementación y los tests están; falta repetir a mano la prueba con `ACCESS_TOKEN_TTL_SECONDS=30` y confirmar que el formulario recupera el borrador.
- 2026-12-14 (cierre de la Etapa II): entra en el cierre de la Etapa II: prueba con Playwright en un entorno aparte con identity en `ACCESS_TOKEN_TTL_SECONDS=30`; si pasa, se cierra el issue.
- 2026-12-14: **verificado con Playwright y cerrado.** Entorno aparte (`origin/dev` en `71caf22`,
  puertos +10000, volúmenes nuevos) con identity en `ACCESS_TOKEN_TTL_SECONDS=30` y sesión real
  (cookies `access_token` y `refresh_token` del login). Resultado: 12/12, con el chequeo 1a
  confirmado en los logs de identity:
  1. Mismo owner y misma operación: completa el alta, espera 68 s (TTL de 30 s más 30 s de
     tolerancia), guarda. La página pasa por `GET /api/v1/auth/refresh` (302 en los logs de
     identity), vuelve con `auth_refreshed=1`, muestra el aviso ámbar exacto y los 12 campos
     restaurados. No se creó ningún evento. Al volver a guardar se crea exactamente uno.
  2. Otro `event_owner` en la misma pestaña, con el borrador del primero ya capturado y la
     renovación cortada: formulario vacío, sin aviso, sin eventos nuevos.
  3. Otra operación: el borrador capturado en el alta no aparece en el detalle de otro evento, que
     muestra sus propios datos. Al volver al alta, el borrador ya fue descartado.
  - El descarte por expiración no se probó en navegador. El TTL es una constante de 3600 s
    (`TTL_BORRADOR_SEGUNDOS`); lo cubren los tests unitarios.
  - Observación sin reproducir: en una corrida, la primera carga en frío de la UI tardó más de
    30 s. La renovación de esa carga terminó en el login. Con la UI ya cargada, el flujo funcionó
    en las corridas siguientes.
