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
- Publicación validada con fecha y hora completas en una zona horaria de referencia explícita:
  `inicio` posterior al momento actual e `inicio_venta` <= `inicio`, ambos comparados como
  timestamps; `inicio_venta` sin zona horaria se rechaza con 422. Un evento sin sectores puede
  publicarse, con `precio_desde: null`; la venta no está incluida en este change.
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
  textos visibles en español, más su mockup.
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
