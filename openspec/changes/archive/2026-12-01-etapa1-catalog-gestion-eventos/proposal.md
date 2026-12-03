# Proposal

## Why

`catalog` ya publica un catálogo de solo lectura con eventos demo y `GET /api/v1/events`
(`etapa1-catalog-listar-eventos`), pero no ofrece ninguna forma de que un `event_owner` cree,
edite, consulte los propios ni publique eventos. Hoy el único estado existe en la semilla
(`owner_id` `o-1`/`o-2`/`o-3`) y la visibilidad se decide en la migración. Identity ya define el
rol `event_owner`, emite el `sub` en el token y `catalog` valida ese token con el JWKS, así que la
gestión puede construirse dentro del bounded context de `catalog` sin tocar otros servicios.

Pertenece a la **Etapa I (Core)** de `docs/requerimientos.pdf`: cubre "event owners (diseño y
publicación de eventos)" y el entregable de APIs funcionales y mockups. La venta, los asientos, la
caché, las recomendaciones, las colas de venta y los eventos de dominio quedan fuera de este change.

## What Changes

- Nueva capability `catalog/event-management` con el ciclo mínimo `borrador -> publicado`.
- `POST /api/v1/owner/events`: crea un borrador; exige `event_owner`; `owner_id` se toma del
  `Principal`, nunca del cuerpo.
- `GET /api/v1/owner/events`: listado paginado de eventos propios, con borradores y publicados,
  reservado a `event_owner`.
- `GET /api/v1/owner/events/{evento_id}`, `PUT /api/v1/owner/events/{evento_id}` y
  `POST /api/v1/owner/events/{evento_id}/publish`: detalle, edición y publicación, con verificación
  de propiedad en el caso de uso.
- Edición, detalle y publicación permitidos al propietario `event_owner` o a un usuario con rol
  `admin`. `admin` es administrador global: no necesita `event_owner`, puede consultar, editar y
  publicar cualquier evento, y SHALL NOT modificar `owner_id`. La creación y el listado "Mis
  eventos" siguen siendo exclusivos de `event_owner`; no se agrega panel global de administración.
- Borradores creados con todos los campos obligatorios ya cargados; no se permiten borradores
  parciales. Se editan nombre, descripción, lugar, dirección, fecha de inicio, hora de inicio e
  inicio de venta. No se modelan sectores, asientos ni inventario.
- Regla temporal estricta en alta, edición y publicación, con fecha y hora completas en la zona de
  referencia explícita `America/Argentina/Buenos_Aires`: `inicio_venta < inicio`, comparados como
  timestamps; se rechazan la igualdad y la venta posterior con el texto «El inicio de venta debe ser
  anterior a la fecha y hora del evento». `inicio_venta` sin zona horaria se rechaza con 422. Un
  evento sin sectores puede publicarse, con `precio_desde: null`; la venta no está incluida en este
  change.
- `publicado` sigue siendo la única fuente de verdad de visibilidad. El DTO de gestión expone
  `estado` derivado (`"borrador"` / `"publicado"`); no se agrega columna `estado`, `zona_horaria`,
  `version_evento`, outbox ni mensajes.
- Persistencia: se mantienen el tipo y la longitud de los IDs (`id` `varchar(36)` con UUID4,
  `owner_id` `varchar(64)` con el `sub` del JWT). La única migración nueva agrega el índice
  `(owner_id, publicado, fecha_inicio, id)` para el listado propio.
- Seguridad: middleware y JWKS existentes; `require_roles` por rol; filtro de propiedad elegido
  por el caso de uso (`None` solo para admin verificado, nunca desde el request); 404 para eventos
  ajenos; `owner_id` inyectado en el body se rechaza con 422; errores 401/403/404/409/422/503/500
  documentados y mensajes genéricos.
- Concurrencia: `UPDATE ... WHERE id = :id AND publicado = false AND (:owner_id IS NULL OR
  owner_id = :owner_id)` para editar y publicar, de modo que dos publicaciones simultáneas den un
  200 y un 409. No se agrega `Idempotency-Key`: son operaciones de gestión del propio recurso, no
  compras ni pagos.
- Sin integración con Sales ni Payments, sin `sales-configuration`, sin stream `catalog.evento`,
  sin imágenes y sin cambios de Docker, puertos ni healthchecks.
- Interfaz Reflex mínima del organizador en `/owner/events`, `/owner/events/nuevo` y
  `/owner/events/{evento_id}` (esta última también para admin por id), con sesión de identity y
  textos visibles en español, más su mockup. El formulario es un componente compartido cuyo
  `on_submit` se cablea a `crear` en el alta y a `guardar` en la edición: antes el alta también
  llamaba a `guardar` con `evento_id=""` y terminaba en «Evento no encontrado».
- El formulario muestra los siete campos como obligatorios (marca `*`, texto «Los campos marcados
  con * son obligatorios», placeholder y ayuda). La superficie del contenedor es oscura; solo los
  inputs y el textarea son claros, con texto oscuro, placeholders grises legibles y estados
  normal, foco, inválido, deshabilitado y solo lectura con contraste suficiente. Se usan
  `default_value`/`value` estables y revalidación al corregir, sin parpadeos ni saltos del cursor.
- `descripcion` (1–1000) y `direccion` (1–300) pasan a ser obligatorias en la interfaz y en el
  contrato HTTP de alta y edición; se mantienen los límites de `nombre` y `lugar` (1–200). Este es
  un cambio de contrato aprobado: un cuerpo que omite esos campos o los envía `null` responde 422.
  Las respuestas conservan `descripcion` y `direccion` como nullable para compatibilidad con
  eventos ya persistidos y con el contrato público.
- La validación de contenido vive en el dominio y la reutilizan la API y la interfaz: se normaliza
  NFC, se recortan los extremos y se rechazan vacío, NUL, caracteres de control no permitidos y
  contenido exclusivamente simbólico. Se permiten Unicode, acentos, puntuación legítima,
  apóstrofos, comillas y saltos de línea en `descripcion`. No se agregan sanitizadores ni
  dependencias: SQL parametrizado y renderizado como texto siguen siendo la defensa contra
  inyección.
- El `<form>` usa `noValidate`: la validación nativa no bloquea al handler ni muestra burbujas
  duplicadas. Los siete errores se muestran a la vez, cada uno bajo su campo, con resaltado,
  `aria-invalid` y `aria-describedby`; los valores se conservan y la revalidación dependiente
  actualiza el error de `inicio_venta` al cambiar fecha, hora o venta. No se usan `alert()` ni
  mensajes nativos bloqueantes.
- Los recorridos son: Mis eventos → Nuevo evento → Guardar borrador → Mis eventos, con
  «Evento guardado correctamente»; Mis eventos → borrador → Editar → Guardar cambios → Mis
  eventos, con «Cambios guardados correctamente»; Mis eventos → borrador → Publicar → Mis
  eventos, con «Evento publicado». El alta ya no redirige al detalle. Un evento publicado se
  consulta como texto de solo lectura, sin inputs deshabilitados ni UUID del propietario en la UI.
- La publicación se confirma en un modal con título «¿Publicar evento?», texto
  «[Nombre del evento] estará disponible en el catálogo público» y botones «Cancelar» y
  «Publicar evento». Cancelar no modifica el evento.
- Las confirmaciones son transitorias one-shot: se guardan en el estado de Reflex, se consumen al
  cargar Mis eventos y no se generan manipulando la URL ni reaparecen en visitas posteriores. Un
  administrador sin `event_owner` conserva su acceso por id y ve la confirmación en el detalle, sin
  ser redirigido a un listado que no puede consultar.
- Preservación del borrador ante el vencimiento de la sesión (alternativa A, solo `catalog`): el
  submit captura los siete campos, incluidos los valores de autofill que solo existen en
  `form_data`, en un borrador backend-only antes de resolver la sesión. El borrador se liga al
  `user_id` ya autorizado y a la operación concreta (`nuevo` o `detalle:<evento_id>`), no se hidrata
  al cliente, se descarta si el usuario, la operación o la vigencia no coinciden y se restaura solo
  tras verificar autorización, identidad y operación. TTL provisional: 3600 segundos. Al recuperar
  se muestra el aviso ámbar «Recuperamos los datos de tu formulario. Revisalos y volvé a guardar.» y
  no se ejecuta ninguna escritura automática. Se descarta tras éxito, publicación, cancelación
  explícita o expiración, y no se restauran ediciones sobre eventos publicados. No se modifica
  `ticketera-auth`, Identity ni otros servicios, y no se resuelve la persistencia de
  `auth_refreshed=1`. La captura del borrador no aporta idempotencia al alta.
- Seguridad: se confirma la protección existente de SQL parametrizado, render escapado,
  `extra="forbid"`, autorización por rol/propiedad, `Origin` de la API y del websocket de eventos
  de Reflex en modo producción (`deploy_url` `http://localhost:3002`). No se modifica
  `ticketera-auth`. La protección contra reenvíos secuenciales sigue en la interfaz con el flag
  `guardando`; no se agrega idempotencia al alta. El flag no evita dos submits concurrentes, que
  pueden ejecutar el caso de uso más de una vez: se documenta como limitación y no se presenta como
  idempotencia.
- Convención de nomenclatura: rutas técnicas en inglés (`/api/v1/owner/...`) y tag OpenAPI
  `owner-events`; dominio, casos de uso, repositorios y DTOs en español (`CrearEvento`,
  `EventoGestionOut`, `PaginaEventosPropios`); campos JSON en español e idénticos a los del
  contrato público, más `estado` y `owner_id` en la vista de gestión.

## Etapa y requisitos

Etapa I (Core). Cubre el diseño y la publicación de eventos por el organizador y la consulta de sus
propios eventos. No cubre venta, disponibilidad, caché (Etapa II) ni búsqueda avanzada, colas ni
recomendaciones (Etapa III).

## Capabilities

### New Capabilities
- `catalog/event-management`: creación, edición, consulta propia y publicación de eventos de
  `catalog`, con autorización por rol y propiedad, validaciones de publicación y visibilidad pública.

### Modified Capabilities
- Ninguna. `catalog/event-catalog`, `catalog/service-base` y `platform/service-auth` conservan
  sus requirement y escenarios actuales.

## Impact

- `services/catalog/`: `domain/` (fábrica de borrador, `editar_basico`, `publicar`,
  `validar_publicacion` y errores), `application/` (cinco casos de uso y puerto ampliado),
  `infrastructure/` (migración del índice y métodos SQL), `presentation/api/` (cinco rutas, DTOs y
  OpenAPI) y `presentation/pages/` (tres rutas y sus States, sin panel global de administración).
- Tests unitarios de dominio, casos de uso, DTOs y States; tests de integración con PostgreSQL y
  Redis vía testcontainers para propiedad, estados, publicación, concurrencia, límites horarios y
  matriz de acceso.
- Documentación: mockup en `docs/mockups/catalog/`, `services/catalog/README.md`, sección "Cómo
  levantar y verificar" del `README.md` raíz y entrada en `docs/bitacora.md` al archivar.
- `docker-compose.yml`, `.env.example`, Identity, Sales, Payments y Redis Streams no cambian.

## Rollback

Revertir el commit del change retira los endpoints, los casos de uso, las páginas y el índice. La
migración se revierte con `reflex db downgrade` a la revisión anterior: solo elimina el índice
nuevo. Los eventos ya creados conservan `publicado` y siguen apareciendo o no en
`GET /api/v1/events` según ese valor; borrarlos sería una limpieza de datos explícita, no parte del
rollback automático. No hay consumidores nuevos ni contratos cross-service que desinstalar.
