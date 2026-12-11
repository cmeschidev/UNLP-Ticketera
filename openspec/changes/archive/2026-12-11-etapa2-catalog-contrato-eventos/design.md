# Design

## Context

El motivo está en `proposal.md` (Why). Este change fija solo el contrato; no agrega código, tablas
ni contenedores. El estado actual que el contrato tiene que respetar:

- **Catalog:** el agregado `Evento` (`catalog/event-management`) tiene ids string, `owner_id`
  string (UUID de identity), un flag `publicado` y fechas de inicio y fin locales
  (`fecha_inicio`/`hora_inicio` y `fecha_fin`/`hora_fin` opcionales) en
  `America/Argentina/Buenos_Aires`. Un evento publicado no se edita ni se vuelve a publicar.
- **Avisos actuales:** al publicar, catalog llama a `PUT /api/v1/events/{evento_id}/inventory` de
  sales con su cliente de servicio, best-effort (`etapa2-catalog-layouts-y-publicacion`). No hay
  outbox ni stream en catalog, y el evento no tiene contador de versión.
- **API de catalog:** en inglés, bajo `/api/v1`: `GET /api/v1/events` (público) y
  `/api/v1/owner/events/...` (owner).
- **Streams del sistema:** uno por agregado, con nombre `<servicio>.<agregado>` (`sales.cortesia`,
  `payments.pago`), y el envoltorio común `event_id`, `event_type`, `version`, `occurred_at`,
  `request_id`, `data`.
- **Autorización entre servicios:** tokens de servicio de identity (`identity/service-clients`,
  `platform/service-auth`). sales ya tiene `catalog:reader`.

## Goals / Non-Goals

**Goals:**
- Un contrato que el change que lo implemente pueda cumplir con el modelo actual de catalog. La
  única excepción es `version_evento`: ese change agrega al evento un contador de versión, que hoy
  valdría siempre 1 y también sirve como bloqueo optimista.
- Que la Etapa III sume reprogramación y cancelación sin romper a los consumidores de la Etapa II.

**Non-Goals:**
- Implementar el outbox, el relay o el endpoint (lo hace un change posterior de catalog).
- Reemplazar el aviso HTTP a sales: los dos conviven.
- Definir cómo consumen payments y sales el stream (cada uno en su propio change).

## Decisions

### D1. Un stream por agregado: `catalog.evento`

Todos los tipos de mensaje de un evento van al mismo stream, que respeta el orden por evento
(`version_evento`) sin coordinar varios streams. Sigue la convención `<servicio>.<agregado>` de
`sales.cortesia` y `payments.pago`.

*Alternativa descartada:* un stream por tipo (`catalog.evento.publicado`, ...). Obliga al
consumidor a leer varios streams y reordenar los mensajes de un mismo evento.

### D2. Envoltorio común y `version_evento` en `data`

El envoltorio es el del sistema. `version` versiona el esquema del payload; `version_evento`
(en `data`) versiona el evento de catalog, para que un consumidor descarte un mensaje viejo que
llega tarde. En la Etapa II hay un solo mensaje por evento (publicar), siempre con `version_evento` 1;
el campo entra ahora para que la Etapa III ordene reprogramaciones y cancelaciones sin cambiar
`version` del contrato.

*Alternativa descartada:* usar el id del mensaje de Redis como orden. Depende del relay y no
sobrevive a un reenvío.

### D3. Fechas en UTC y `fin` opcional

`inicio` y `fin` se convierten a UTC desde la hora de Argentina en que se cargan, para que ningún
consumidor tenga que conocer la zona de catalog. `fin` es `null` si el evento no tiene fecha de
fin (eventos anteriores o del dataset), y cada consumidor decide su criterio: sales ya usa
inicio + una duración configurada.

*Alternativa descartada:* que catalog complete un fin provisorio. Mezclaría un dato inventado con
uno cargado por el owner, y la duración razonable depende del consumidor.

### D4. Consulta por id: `GET /api/v1/events/{evento_id}`

| | |
|---|---|
| Método y ruta | `GET /api/v1/events/{evento_id}` (tag `events`) |
| Roles | `catalog:reader` (token de servicio) o `admin` |
| 200 | `evento_id`, `owner_id`, `nombre`, `estado`, `inicio`, `fin` (o `null`), `version_evento` |
| 401 / 403 | sin token / token sin esos roles |
| 404 | evento inexistente o en borrador (no revela borradores) |

En inglés, como el resto de la API de catalog (issue 03 de `sales-integracion-catalog`). Lleva
`owner_id`, así que no es público; si hiciera falta un detalle público para clientes, irá en otra
ruta con sus propios campos.

*Alternativa descartada:* `/api/v1/eventos/{evento_id}`. Mezcla idiomas en la misma API.

### D5. Compatibilidad

Son compatibles, sin cambiar `version`: campos nuevos en `data`, tipos de mensaje nuevos y valores
nuevos de `estado` que llegan con su tipo de mensaje. Los consumidores ignoran lo que no conocen.
Quitar o renombrar un campo, o cambiar su tipo o significado, exige `version` nuevo. Así la Etapa
III agrega `catalog.evento.reprogramado` y `catalog.evento.cancelado` sin romper la Etapa II.

### D6. Convivencia con el aviso HTTP a sales

El aviso `PUT .../inventory` sigue siendo el camino de sales en la Etapa II. Cuando sales consuma
el stream, un change de sales decidirá si deja el aviso; este contrato no lo obliga.

## Risks / Trade-offs

- [El contrato se escribe antes de implementarse y puede no encajar con el outbox real] → se
  ajustó al modelo actual de catalog (ids, fechas, `publicado`) y lo valida el change que lo
  implemente antes de archivarse.
- [Dos caminos de aviso hacia sales (HTTP y stream)] → el stream todavía no existe; cuando exista,
  sales elige uno en su propio change.
- [`estado` con un solo valor en la Etapa II parece de más] → se mantiene para que la Etapa III no
  necesite `version` 2.

## Migration Plan

Sin despliegue: agrega una spec. No cambia `docker-compose.yml`, contenedores, puertos ni datos
demo. Rollback: revertir el commit del change.
