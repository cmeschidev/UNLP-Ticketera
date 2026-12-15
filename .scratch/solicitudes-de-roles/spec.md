# Spec: solicitudes de roles en identity

Status: done

Etapa I (cierra el flujo de `event_owner` del lado de identity). Surge de una entrevista con
`/grill-me` del 2026-11-24. Implementada por el change `etapa1-identity-solicitudes-roles`, archivado el
mismo día: ante una diferencia, vale `openspec/specs/identity/`. Esta spec incluye los ajustes hechos
durante el change (ver "Comments").

## Problem Statement

Hoy una persona solo llega a ser event owner si un administrador la busca en identity y le asigna el
rol a mano: no hay forma de que alguien que cumplió las condiciones para publicar eventos quede a la
espera de una aprobación, ni de que el administrador vea quiénes están esperando. El mismo problema va
a aparecer con cualquier rol futuro. Además, solo `admin` puede asignar roles, así que no se puede
delegar esa tarea en alguien que administre únicamente identity, y la interfaz permite asignar dos
roles fijos: los demás solo se asignan por API.

## Solution

Cada rol tiene un servicio dueño (catalog, para `event_owner`) que define las condiciones, pide los
datos, los valida y los guarda. Cuando se cumplen, ese servicio le pide a identity que se apruebe el rol
para el usuario. El administrador ve las solicitudes pendientes en una página de identity, con un
resumen y un link al detalle en el servicio, y las aprueba o las rechaza; al aprobar, identity asigna el
rol. El servicio se entera de la decisión por un evento o consultando sus solicitudes, y puede quitar el
rol en el momento si las condiciones dejan de cumplirse. Identity no conoce las condiciones ni copia los
datos, así que sumar un rol es habilitar a un servicio para administrarlo.

El administrador sigue pudiendo asignar cualquier rol sin solicitud, ahora también desde la interfaz. Y
un `identity:admin` puede hacer esa tarea para los roles comunes, sin poder crear administradores.

## User Stories

1. Como servicio dueño de un rol, quiero pedirle a identity que se apruebe el rol para un usuario que cumplió mis condiciones, para que un administrador lo decida.
2. Como servicio dueño de un rol, quiero incluir un resumen, un link al detalle y una referencia propia, para que el administrador tenga con qué decidir sin que yo entregue los datos del usuario.
3. Como servicio dueño de un rol, quiero reenviar una solicitud pendiente sin duplicarla, para poder reintentar ante una falla y actualizar el resumen, el link y la referencia.
4. Como servicio dueño de un rol, quiero cancelar una solicitud mía que sigue pendiente, para retirarla si el usuario modifica o retira sus datos.
5. Como servicio dueño de un rol, quiero volver a pedir el rol después de un rechazo o una cancelación, para que el usuario pueda corregir y reintentar.
6. Como servicio dueño de un rol, quiero enterarme por un evento de la aprobación, el rechazo o la cancelación, para seguir mi flujo sin consultar todo el tiempo.
7. Como servicio dueño de un rol, quiero consultar mis solicitudes y su estado, para recuperarme si perdí un evento.
8. Como servicio dueño de un rol, quiero un error claro si el usuario ya tiene el rol, no existe o está inactivo, para informarlo en mis páginas.
9. Como responsable de la seguridad, quiero que un servicio solo pueda pedir y quitar los roles para los que está habilitado, para que catalog no pueda administrar, por ejemplo, un rol de payments.
10. Como responsable de la seguridad, quiero que ningún servicio pueda pedir ni quitar el rol `admin`, para que solo una persona administradora lo maneje.
11. Como responsable de la seguridad, quiero que un servicio no vea ni cancele las solicitudes de otro, para que cada uno maneje solo lo suyo.
12. Como administrador, quiero ver las solicitudes pendientes con el usuario, el rol, el servicio que la pidió, el resumen, el link al detalle y la fecha, para decidir cada una.
13. Como administrador, quiero filtrar las solicitudes por estado y por rol, para encontrar la que busco.
14. Como administrador, quiero aprobar una solicitud, para que el usuario reciba el rol en ese momento.
15. Como administrador, quiero rechazar una solicitud sin dar explicaciones, para resolverla rápido.
16. Como administrador, quiero ver quién decidió cada solicitud y cuándo, para tener el historial.
17. Como administrador, quiero ver en la página de usuarios cuántas solicitudes están pendientes, para enterarme de que hay trabajo sin entrar a otra página.
18. Como administrador, quiero que si otro administrador decidió antes que yo se me avise y valga la primera decisión, para que no haya decisiones contradictorias.
19. Como administrador, quiero asignar un rol sin que haya una solicitud, para resolver los casos que no pasan por un servicio.
20. Como administrador, quiero que al asignar un rol directamente se cierre como aprobada la solicitud pendiente de ese rol, para que no quede pidiendo algo que el usuario ya tiene.
21. Como administrador, quiero asignar desde la interfaz, en un popup, cualquier rol válido, incluidos los de un servicio, para no depender de la API.
22. Como administrador, quiero quitar desde la interfaz cualquiera de los roles que tiene un usuario, para corregir una asignación.
23. Como administrador, quiero que al desactivar una cuenta se rechacen sus solicitudes pendientes, para que no quede nada por decidir sobre una cuenta que no se puede usar.
24. Como administrador, quiero las mismas operaciones por API, para poder automatizarlas.
25. Como administrador de identity (`identity:admin`), quiero ver los usuarios y las solicitudes, y aprobar, rechazar, asignar y quitar roles comunes, para hacerme cargo de esa tarea sin ser `admin`.
26. Como administrador, quiero que un `identity:admin` no pueda asignar, quitar ni aprobar el rol `admin` ni ningún `<servicio>:admin`, para que nadie más pueda crear administradores.
27. Como administrador, quiero que un `identity:admin` no pueda modificar las cuentas que tienen `admin` o `identity:admin`, ni desactivar ni reactivar cuentas, para que no pueda dejarme sin acceso.
28. Como administrador de identity, quiero ver en la interfaz solo las acciones que puedo hacer, para no encontrarme con errores.
29. Como usuario aprobado, quiero que el rol esté disponible al renovar mi sesión, para empezar a usarlo sin esperar a que venza mi token.
30. Como integrante del equipo, quiero habilitar a un servicio para administrar un rol nuevo solo con configuración, para extender el mecanismo sin cambiar código ni migrar la base.
31. Como integrante del equipo, quiero que los eventos no lleven el resumen, el link ni datos personales, para no repartir esa información entre servicios.
32. Como servicio dueño de un rol, quiero quitárselo a un usuario en el momento y sin aprobación, para que deje de usarlo cuando ya no cumple mis condiciones.
33. Como servicio dueño de un rol, quiero repetir la baja sin efectos, para poder reintentar ante una falla.
34. Como administrador, quiero ver el detalle de una solicitud sin salir de la página y desde ahí abrir el trámite en el servicio, para decidir con toda la información.
35. Como administrador, quiero activar o desactivar una cuenta desde su estado en el listado, para no buscar la acción aparte.

## Implementation Decisions

- **Identity no conoce condiciones ni datos:** el servicio dueño del rol las define, las valida y guarda los datos. Identity recibe únicamente el resultado: "aprobar este rol para este usuario".
- **Agregado `SolicitudRol`:** id, usuario, rol, servicio solicitante, resumen (hasta 500 caracteres), link al detalle, referencia opcional del servicio, estado, fecha de creación y de última actualización, y quién decidió y cuándo. Tabla nueva en el schema de identity.
- **Estados:** `pendiente` → `aprobada` (admin), `rechazada` (admin, o automática al desactivar la cuenta) o `cancelada` (el servicio solicitante). Los tres últimos son finales. No hay motivo de la decisión, ni obligatorio ni opcional.
- **Una pendiente por usuario y rol:** garantizada con un índice único parcial sobre las pendientes, no solo por código. Reenviar desde el mismo servicio mientras está pendiente devuelve la misma solicitud y actualiza resumen, link y referencia. Después de un rechazo o una cancelación se puede crear otra sin espera; las anteriores quedan como historial.
- **Contrato para los servicios** (token de servicio, con el rol de servicio `identity:role_manager`):
  - crear o reenviar: 201 la primera vez, 200 el reenvío; 403 si el servicio no está habilitado para ese rol; 404 usuario inexistente; 409 si la cuenta está inactiva, ya tiene el rol u otro servicio tiene una pendiente de ese rol; 422 por datos inválidos;
  - cancelar una propia: 200; repetir la cancelación responde igual; 404 si no es suya; 409 si ya está aprobada o rechazada;
  - consultar las propias, por id y en listado con filtros y paginado;
  - quitar un rol a un usuario: 200, indicando si lo tenía; repetir la baja responde 200 sin cambios; 403 si el servicio no está habilitado para ese rol; 404 usuario inexistente.
- **Baja por el servicio:** directa, sin solicitud ni aprobación, y solo sobre los roles habilitados. Actúa aunque el rol lo haya asignado un administrador o la cuenta esté inactiva, porque solo reduce permisos. Publica `RolRevocado` con `svc:<client_id>` como autor y no toca solicitudes.
- **Habilitación rol por rol:** cada cliente de servicio declara en la configuración los roles que puede pedir y quitar (`SERVICE_CLIENT_<ID>_MANAGED_ROLES`), junto a su secreto y sus roles actuales. En compose, catalog queda habilitado para `event_owner`. Una configuración con un rol inválido o con `admin`, o sin el rol `identity:role_manager` en el cliente, impide arrancar.
- **Link al detalle:** URL absoluta cuyo origen está en la lista de orígenes permitidos que identity ya usa para `next`. Se abre en una pestaña nueva, desde el popup del detalle. El resumen se muestra siempre como texto escapado.
- **Contrato para administradores** (token de usuario): listar con filtros por estado y rol y paginado, ver una, aprobar y rechazar. Aprobar o rechazar una ya decidida responde 409 con el estado actual.
- **Aprobar:** en una transacción, bloquea al usuario, relee la solicitud, la pasa a `aprobada`, agrega el rol y registra los eventos en el outbox. Si el usuario ya tenía el rol, la solicitud se cierra igual y no se publica otro `RolAsignado`.
- **Asignación directa:** `PUT` de roles conserva su contrato; si hay una pendiente de ese rol la cierra como `aprobada` por quien asignó, en la misma transacción. Si no hay, no se crea ninguna. Quitar un rol no modifica solicitudes.
- **Desactivar una cuenta:** en la misma transacción, sus pendientes pasan a `rechazada`, con quien desactivó como autor de la decisión. Reactivarla no las recupera.
- **Concurrencia:** toda operación que cambia roles, estado de la cuenta o solicitudes bloquea primero la fila del usuario (`SELECT ... FOR NO KEY UPDATE`, que no frena los logins) y después relee la solicitud, porque compiten creación, decisiones, cancelación, baja, asignación directa y desactivación; gana la primera. El índice único es la garantía final de una sola pendiente. Las repeticiones son idempotentes por usuario y rol, sin `Idempotency-Key`.
- **Permisos:** una única regla del dominio decide, para un actor, un rol y una cuenta, si se puede asignar, quitar o aprobar. La usan los casos de uso y las páginas:

  | Acción | `admin` | `identity:admin` |
  |---|---|---|
  | Ver usuarios y solicitudes | sí | sí |
  | Asignar, quitar, aprobar o rechazar roles comunes | sí | sí |
  | Asignar, quitar, aprobar o rechazar `admin` y cualquier `<servicio>:admin` | sí | no |
  | Modificar cuentas que tienen `admin` o `identity:admin` ajenas | sí | no |
  | Desactivar y reactivar cuentas | sí | no |

  Un rol común es todo el que no es `admin` ni termina en `:admin`. `identity:admin` puede asignarse a sí mismo un rol común y decidir una solicitud propia. Un `admin` sigue sin poder quitarse su propio `admin` ni desactivarse. La regla se evalúa con los roles del token, como el resto de la autorización.
- **Por qué `<servicio>:admin` queda solo para `admin`:** un `identity:admin` es administrador solo de identity. Si pudiera asignar esos roles a otros, llegaría a ellos con una segunda cuenta.
- **Eventos nuevos (versión 1, por outbox):** `SolicitudRolCreada`, `SolicitudRolAprobada`, `SolicitudRolRechazada` y `SolicitudRolCancelada`, con id de la solicitud, usuario, rol, servicio solicitante, referencia y, si corresponde, quién decidió, en un stream propio (`identity:events:solicitud_rol`). Sin resumen, link, email ni datos personales. Un reenvío no publica eventos. `RolAsignado` no cambia.
- **Token:** sin cambios. El rol aparece al renovar la sesión; el servicio que recibe el evento puede mandar al usuario al endpoint de renovación existente.
- **Interfaz:**
  - página `/admin/solicitudes`, para `admin` e `identity:admin`: pendientes por defecto, filtros por estado y rol, "Aprobar" y "Rechazar" en las pendientes que el actor puede decidir, e historial con el email de quien decidió y cuándo. "Ver detalle" abre un popup con los datos de la solicitud y el link al trámite en el servicio;
  - en `/admin/usuarios`, un link con la cantidad de pendientes junto a los filtros, el estado de la cuenta como botón para activarla o desactivarla, un botón para quitar cada rol y "Asignar rol", según lo que el actor puede hacer. El popup de asignación pide el servicio y el nombre del rol o, para toda la plataforma, ofrece los roles de negocio que la cuenta no tiene;
  - el usuario común no ve nada de las solicitudes en identity.
- **Degradación:** identity no llama a otros servicios en este flujo. Si Redis no responde, las operaciones se completan y los eventos salen cuando vuelve, como hoy.
- **Mockups:** `/admin/solicitudes` y `/admin/usuarios` actualizado.

## Testing Decisions

- **Qué es un buen test:** prueba lo que un servicio o un administrador ve y puede hacer por la API o la página (respuestas, estados, roles resultantes, eventos publicados), no la estructura interna.
- **Seam 1, API de identity (principal):** tests de integración con PostgreSQL y Redis reales y la app servida: crear, reenviar, cancelar, consultar y quitar roles con token de servicio; servicio sin habilitación, sin el rol de servicio o sobre solicitudes ajenas; token de usuario en los endpoints de servicio y al revés; usuario inexistente, inactivo o que ya tiene el rol; pedir `admin`; aprobar y rechazar; la tabla de permisos completa, incluido el intento de un `identity:admin` de darse `admin` o `payments:admin`, de aprobar una solicitud de `<servicio>:admin` y de modificar la cuenta de un `admin`; desactivación con pendientes; y el contenido exacto de cada evento. Un test del OpenAPI verifica los endpoints nuevos.
- **Concurrencia (mismo seam):** dos solicitudes simultáneas del mismo usuario y rol dejan una pendiente; dos decisiones simultáneas, una decisión y una cancelación, una aprobación y una asignación directa, y una aprobación y una desactivación, y una baja y una asignación dejan un solo resultado, el rol una sola vez y sin eventos repetidos.
- **Seam 2, regla de permisos (dominio puro):** todas las combinaciones de actor (`admin`, `identity:admin`, ambos, otro), tipo de rol (común, `admin`, `<servicio>:admin`) y cuenta (propia, ajena común, ajena `admin`, ajena `identity:admin`).
- **Seam 3, State de las páginas:** `/admin/solicitudes` (listado, filtros, aprobar, rechazar, ya decidida, sin permiso, sin sesión) y `/admin/usuarios` (contador, campo de rol con rol válido e inválido, quitar roles y acciones visibles según el actor).
- **Configuración:** los roles que puede administrar cada cliente de servicio, con los tests de configuración de clientes existentes (vacío, uno, varios, inválido, `admin`).
- **Migración:** tabla e índice único parcial, ida y vuelta, en los tests de migraciones existentes.
- **Prior art:** los tests de roles de la API de usuarios (asignaciones concurrentes, outbox), los de tokens de servicio y los de páginas de administración de identity.
- **Verificación con Docker:** desde una copia limpia, pedir `event_owner` con el token de servicio de catalog, verlo en `/admin/solicitudes`, aprobarlo y comprobar que el usuario tiene el rol al renovar su sesión.

## Out of Scope

- **Catalog:** las condiciones para ser event owner, los datos (por ejemplo, fiscales) y su validación, la página de detalle y la reacción al evento. Van en un change de catalog, necesario para cerrar el flujo completo.
- Que el usuario pida un rol directamente en identity, o vea ahí sus solicitudes.
- Motivos de la decisión y mensajes entre el administrador y el usuario.
- Emails o avisos al usuario y al administrador: identity todavía no expone el contacto que necesita notifications.
- Límites de insistencia después de un rechazo: los decide cada servicio.
- Roles con vencimiento, aprobación por más de una persona o por el servicio dueño del rol.
- Permisos nuevos para los demás `<servicio>:admin`.
- Cambios en la emisión o la vigencia del token.

## Further Notes

- **Modifica reglas vigentes de `identity/role-management`:** hoy asignar y quitar roles exige `admin`; pasa a aceptar `identity:admin` con los límites de la tabla. También cambia la asignación, que puede cerrar una solicitud, y la desactivación, en `identity/user-accounts`.
- **Spec del dashboard** (`.scratch/dashboard-de-estado/spec.md`): decía que los `<servicio>:admin` no tienen permisos de escritura. Se actualizó: `identity:admin` es la excepción.
- **Menú de usuario** (`.scratch/menu-usuario/spec.md`): `identity:admin` ya ve "Identity" en "Servicios", que lleva a `/admin/usuarios`; con este change puede usar esa página.
- El change es solo de identity. La habilitación de catalog en compose es configuración del cliente de servicio que ya existe.
- Orden sugerido: dominio (solicitud y regla de permisos), persistencia y migración, casos de uso, API de servicios, API de administración, páginas, configuración y documentación.

## Comments

- 2026-11-24: ajustes decididos al proponer e implementar el change, todos del usuario salvo el bloqueo y el límite de longitud:
  - se agregó la baja por el servicio, directa y solo sobre los roles habilitados;
  - `identity:role_requester` pasó a `identity:role_manager` y `_REQUESTABLE_ROLES` a `_MANAGED_ROLES`, porque el permiso ahora también quita;
  - el bloqueo es sobre el usuario y con `FOR NO KEY UPDATE`, en lugar de sobre la solicitud;
  - un rol tiene hasta 64 caracteres (422);
  - interfaz: detalle y asignación en popups, estado como botón, link junto a los filtros y email de quien decidió.
- Sigue faltando el change de catalog, fuera de esta spec.
- 2026-12-03: estado `done` para esta spec, que es solo de identity (`etapa1-identity-solicitudes-roles`, archivado). El change de catalog, `etapa1-catalog-solicitud-event-owner`, sigue pendiente y necesita su propia spec.
- 2026-12-05: decisión del usuario, la Etapa I cierra sin el change de catalog. Pasa a la Etapa II como `etapa2-catalog-solicitud-event-owner`; hasta entonces, el rol `event_owner` lo asigna un administrador desde identity.
- 2026-12-15: la Etapa II cierra sin el change de catalog, que pasa a la Etapa III como `etapa3-catalog-solicitud-event-owner`. El rol `event_owner` lo sigue asignando un administrador desde identity.
