# ADR-0001 — Preservación del formulario ante el vencimiento de la sesión en Reflex

- **Estado:** aceptada para `catalog` como decisión local. La decisión transversal queda pendiente de consenso del equipo.
- **Fecha:** 2026-12-01
- **Change:** [`etapa1-catalog-gestion-eventos`](../../openspec/changes/archive/2026-12-01-etapa1-catalog-gestion-eventos/proposal.md)
- **Ámbito:** formularios de alta y edición de eventos de `services/catalog`. `ticketera-auth` e Identity aparecen como contexto, no como componentes modificados.

## 1. Contexto y problema

Reflex mantiene el estado de la página en el backend y recibe los eventos del navegador por una conexión persistente. La sesión la resuelve `ticketera-auth` contra Identity. Cuando el access token vence entre la carga del formulario y el submit, el handler redirige a renovar; el reenvío posterior llega sin el cuerpo del formulario y la página se recarga con los campos vacíos.

El problema se reprodujo el 2026-11-30 con `ACCESS_TOKEN_TTL_SECONDS=30`: un submit de alta con los siete campos disparó la renovación en el mismo segundo y volvió a `/owner/events/nuevo/?auth_refreshed=1` sin datos. No se creó ninguna fila. Los hechos completos, las inferencias y la evidencia están en [`issues/04`](../../.scratch/etapa1-catalog-gestion-eventos/issues/04-preservacion-borrador-sesion.md); este ADR no repite esa evidencia.

El problema relevante no es la renovación en sí, sino dos efectos combinados: la pérdida del input ya escrito y el riesgo de reintentar una escritura que no es idempotente.

## 2. Causa técnica identificada

- `crear` y `guardar` resuelven la sesión con `_principal_o_respuesta` antes de sincronizar `form_data`. Si el token ya venció, el redirect descarta el último cuerpo enviado.
- Al volver, `on_load_nuevo` y `on_load_detalle` inicializan el formulario y no existe una copia previa que restaurar.
- El estado de Reflex usa el state manager DISK (`rxconfig` sin `redis_url`): un campo backend-only sobrevive la recarga dentro de la misma sesión de Reflex.
- Los valores autocompletados por el navegador pueden existir solo en `form_data`: no disparan `on_change` y el estado puede no reflejarlos.
- Aritmética del token: `exp = iat + TTL`. La validación acepta hasta `exp + LEEWAY_SECONDS` (30). El leeway extiende la ventana de aceptación, **no** modifica el valor de `exp`. La cookie `Max-Age=TTL` puede desaparecer antes de que el header del handshake deje de ser aceptado. Con TTL 30, la ventana efectiva ronda los 60 segundos.

## 3. Alternativas consideradas

| Alternativa | Qué resuelve | Ventajas | Desventajas | Resultado |
|---|---|---|---|---|
| **A. Borrador backend-only en el estado de Reflex** | Recupera el input tras renovar, sin reintentar la escritura | No expone datos en el navegador; no toca auth; no exige idempotencia; se liga a usuario y operación; captura autofill | Específica de Reflex y del state manager; TTL propio; hay que replicarla para otros formularios; no cubre la pérdida de la sesión de Reflex | **Implementada en `catalog`** |
| **B. Borrador en `localStorage`/`sessionStorage`** | Recupera el input desde el navegador | Simple; sobrevive recargas y pestañas | Expone datos a otro usuario del mismo navegador; política de limpieza propia; superficie XSS; vínculo débil con usuario y operación; ya descartado para tokens | Descartada |
| **C. Reintento automático de la escritura tras renovar** | Completa el submit sin intervención | Mejor experiencia si funciona | Alta y edición no son idempotentes; sin `Idempotency-Key` puede duplicar; el cuerpo ya se perdió; requiere cambios en auth y en el caso de uso | Descartada para este change |
| **D. Subir el TTL o el leeway** | Reduce la probabilidad de vencer | Cambio mínimo | No resuelve el caso general; alarga la exposición; empeora la revocación; no cubre redes lentas, suspensión ni cambio de reloj | Descartada |
| **E. Renovación proactiva** (refrescar antes de que venza, al montar el formulario o antes de habilitar el submit) | Evita muchos vencimientos | Sin pérdida de datos en el caso cubierto; no requiere cambiar la escritura | No elimina la carrera entre el chequeo y el submit; exige coordinación entre pestañas; puede multiplicar refresh; una pestaña dormida igual vence; cambia el flujo de auth | No adoptada; candidata transversal |
| **F. Actualización de credenciales en conexiones persistentes** (rotar el token de la conexión de Reflex sin redirigir) | Ataca la causa: la conexión sobrevive al vencimiento | Continuidad sin recarga; una sola sesión | Requiere coordinar Reflex con `ticketera-auth` y el handshake; riesgo de sesiones demasiado largas si falla la revocación; complejidad de seguridad; no hay soporte listo | No adoptada; decisión transversal pendiente |
| **G. Mutaciones mediante HTTP con renovación controlada** (endpoint que valide sesión, refresque y aplique una política explícita de reintento/idempotencia) | Separa la mutación del estado de UI y permite reintentos acotados | Trazabilidad HTTP; idempotencia posible; política de sesión explícita | Cambia la arquitectura de las páginas Reflex; duplica validación; exige CSRF/Origin, idempotencia y manejo de sesión; no es un cambio localizado | No adoptada; candidata transversal |
| **H. Mecanismo genérico en `ticketera-auth`/platform** | Una solución para todos los servicios | Consistencia y una sola política | Requiere consenso, contrato y pruebas multi-servicio; el borrador tiene semántica de negocio que auth no conoce (qué campos, qué operación) | Pendiente de consenso |

Las alternativas E, F y G no son mutuamente excluyentes: podrían combinarse con A o reemplazarla si el equipo define una política transversal. Ninguna de ellas se implementó en este change.

## 4. Decisión local implementada

Se implementó la alternativa A, exclusivamente en `catalog`:

- El borrador se declara backend-only con `_borrador`, `_usuario_autorizado` y `_operacion_autorizada`; Reflex 0.11.0 los excluye de `base_vars` y los serializa en el state manager DISK.
- `crear` y `guardar` capturan los siete campos desde `form_data` **antes** de resolver la sesión, con cadenas vacías para los ausentes, y sellan `usuario_id`, operación (`nuevo` o `detalle:<evento_id>`) y `guardado_en`.
- `on_load_nuevo` y `on_load_detalle`, ya autorizados, descartan el borrador si el usuario, la operación o la vigencia no coinciden, **antes** de reasignar identidad y operación. Nunca se reetiquetan datos de otra sesión.
- La restauración ocurre solo después de autorizar y cargar el evento, con usuario y operación coincidentes y TTL vigente. Restaura los siete campos, limpia errores y mensaje, y muestra el aviso ámbar exacto: «Recuperamos los datos de tu formulario. Revisalos y volvé a guardar.».
- El borrador se descarta tras alta o edición exitosa, tras publicar, al pulsar «Descartar» y al detectar expiración. En un evento ya publicado no se restaura ninguna edición pendiente: se descarta y la vista queda de solo lectura.
- La renovación solo redirige: no hay escrituras automáticas, no se guardan tokens en `localStorage`/`sessionStorage`, no se sube el TTL de Identity y no se modifica `ticketera-auth`.
- El TTL del borrador es provisional: 3600 segundos.

## 5. Justificación de la solución localizada

La alternativa A es el cambio más pequeño que resuelve el caso reproducido sin abrir un contrato entre servicios. Conserva la privacidad del borrador, no reintenta escrituras no idempotentes, funciona con autofill y se puede verificar con tests de handlers sin Docker ni navegador. Además es reversible: si el equipo adopta una política transversal, el borrador local puede retirarse sin haber cambiado auth ni Identity.

La solución **no** pretende resolver el problema general de renovación de sesión en Reflex. Solo garantiza que el input no se pierda en los formularios de gestión de eventos de `catalog` cuando la sesión vence entre la carga y el submit.

## 6. Consecuencias y limitaciones

**Consecuencias positivas**

- El usuario no pierde los siete campos ni el autofill en el caso reproducido.
- El borrador no se hidrata al cliente ni se comparte entre usuarios u operaciones.
- No se agregan reintentos ni claves de idempotencia que el sistema todavía no soporta.

**Limitaciones y deuda explícita**

- Depende del state manager DISK. Si se pierde el estado de Reflex, se cambia de worker o se configura un backend sin persistencia, el borrador se pierde.
- El TTL de 3600 s es provisional y no es una política de producto.
- Solo cubre los formularios de alta y edición de `catalog`; no se generaliza a otros servicios ni a otros formularios.
- `auth_refreshed=1` no se limpia con TTL 30: un segundo vencimiento manda al login. Queda fuera de alcance.
- La renovación manual entre pestañas falló en la prueba del 30/11 (ambos formularios quedaron vacíos). La causa no se determinó y queda fuera de alcance.
- `guardando` solo bloquea reenvíos secuenciales. Dos submits concurrentes pueden ejecutar el caso de uso más de una vez; **no hay idempotencia** y no se presenta como resuelta.
- La evidencia de cancelación del modal es manual y no permite afirmar ausencia demostrada de escrituras intermedias; solo se verificó que no hubo cambios netos en la base.
- Las tablas `catalog.log_entry`, `identity.log_entry` y `sales.log_entry` están vacías, por lo que no hay traza de aplicación persistida. Es un hallazgo pendiente, no se investiga ni se corrige en este cierre.
- La comparación de hashes del snapshot de eventos no es concluyente: no se recuperó el procedimiento original. Ver el documento de pruebas.

## 7. Decisión transversal pendiente de consenso

Nada de lo siguiente está aprobado. Son preguntas que el equipo debe resolver antes de generalizar la solución:

1. ¿El mecanismo de preservación de formularios pertenece a `ticketera-auth`/platform o a cada servicio?
2. ¿Se adopta renovación proactiva (E), actualización de credenciales en conexiones persistentes (F), mutaciones HTTP con renovación controlada (G), o una combinación?
3. ¿Cómo se coordina la renovación entre pestañas y qué semántica debe tener `auth_refreshed`?
4. ¿Qué política de TTL y leeway se adopta? El leeway extiende la aceptación, no el valor de `exp`.
5. ¿Se introduce idempotencia real (`Idempotency-Key` u otro mecanismo) para habilitar reintentos automáticos?
6. ¿Qué garantía de persistencia se exige al state manager antes de confiar en un borrador backend-only?
7. ¿Cómo se prueba en navegador real y multi-pestaña, y con qué evidencia se acepta el cierre?

## 8. Referencias

- Hechos e inferencias del incidente: [`issues/04`](../../.scratch/etapa1-catalog-gestion-eventos/issues/04-preservacion-borrador-sesion.md)
- Requisito y escenarios: [`spec.md`](../../openspec/specs/catalog/event-management/spec.md) — «Preservación del borrador ante el vencimiento de la sesión»
- Decisión y límites del change: [`design.md`](../../openspec/changes/archive/2026-12-01-etapa1-catalog-gestion-eventos/design.md) — sección 14
- Matriz de pruebas y evidencia: [`pruebas.md`](../../.scratch/etapa1-catalog-gestion-eventos/pruebas.md)
- Ciclo de documentación: [`CONTRIBUTE.md`](../../CONTRIBUTE.md)
