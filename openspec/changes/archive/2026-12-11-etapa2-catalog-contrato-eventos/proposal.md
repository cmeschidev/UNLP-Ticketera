# Proposal

## Why

payments retiene el dinero de cada evento hasta que el evento termina más N días, y para eso
necesita saber cuándo termina un evento, a qué owner pertenece y si se reprogramó o se canceló.
Hoy ese dato llega solo como un snapshot que manda sales al crear el intento de pago, así que una
reprogramación o una cancelación no le llega a payments y el admin tiene que corregirla a mano.
Este change fija el contrato que catalog le ofrece a los
demás servicios: qué eventos de dominio publica sobre un evento y qué endpoint permite consultarlo.

El 2026-12-10 el alcance se recortó a la publicación: la reprogramación y la cancelación pasan a la
Etapa III (minuta del 2026-12-09), donde se agregarán al mismo stream como tipos de mensaje nuevos,
compatibles con este contrato.

## What Changes

- Contrato del evento de dominio `catalog.evento.publicado`, en el stream de Redis
  `catalog.evento`, con payload versionado y escrito con outbox transaccional.
- Orden y versión por evento (`version_evento` creciente), para que un consumidor descarte un
  mensaje viejo que llega tarde.
- Endpoint de consulta `GET /api/v1/events/{evento_id}` para servicios con el rol
  `catalog:reader` (y usuarios `admin`), con `owner_id`, estado, inicio, fin y versión.
- Reglas de compatibilidad del contrato: qué cambios son compatibles (campos y tipos de mensaje
  nuevos) y cuáles exigen una versión nueva.
- **Fuera de alcance (Etapa III):** `catalog.evento.reprogramado`, `catalog.evento.cancelado`, los
  estados cancelado y suspendido, y las devoluciones que dependen de ellos.
- Solo el contrato: la entidad `Evento` (creación, diseño, asientos numerados y zonas) ya está
  especificada en `catalog/event-management`, y este contrato lo implementará un change posterior
  de catalog. Este change no agrega código.

## Etapa y requisitos

Etapa II de `docs/requerimientos.pdf`. Se propuso para la Etapa I y el 2026-12-03 se pasó a la II:
la Etapa I cierra con la sincronización periódica de sales desde `GET /api/v1/events` y los datos
provisorios que sales completa (fin del evento, owner), y el contrato llega junto con el servicio de
notificaciones, que también reacciona a eventos de dominio. Cubre la integración de "event owners
(diseño y publicación de eventos)" y "compra de tickets": que los servicios que cobran y venden
conozcan el ciclo de vida de los eventos publicados sin leer la base de catalog. Prepara las
devoluciones de la Etapa III, que dependen de saber si un evento se canceló.

## Capabilities

### New Capabilities
- `catalog/event-contract`: eventos de dominio que catalog publica sobre el ciclo de vida de un
  evento y endpoint de consulta de un evento para otros servicios, con sus reglas de
  autorización, orden, entrega y compatibilidad.

### Modified Capabilities
- Ninguna.

## Impact

- **catalog:** un change posterior de catalog implementará este contrato (outbox, relay al stream
  `catalog.evento` y el endpoint de consulta). Hasta entonces catalog solo avisa a sales por HTTP
  cuando publica un evento (`PUT /api/v1/events/{evento_id}/inventory`, best-effort, de
  `etapa2-catalog-layouts-y-publicacion`); ese aviso sigue vigente y el stream no lo reemplaza.
- **payments:** podrá consumir `catalog.evento` para crear la retención de fondos de cada evento
  con el fin y el owner reales, en lugar de depender solo del snapshot de sales. También podrá usar
  el endpoint para verificar el owner de un evento. Reprogramar o bloquear la retención llega en la
  Etapa III.
- **sales:** podrá consumir los mismos eventos; dejar de vender un evento cancelado llega en la
  Etapa III.
- **Dependencias:** usa el rol `catalog:reader` y los tokens de servicio que ya existen
  (`identity/service-clients` y `platform/service-auth`); sales ya tiene ese rol.
- **Plan de rollback:** el change solo agrega una spec. Revertirlo es revertir su commit (o no
  mergear la rama) y no afecta código, datos ni contenedores. Si el contrato ya estuviera
  implementado, retirarlo exige primero que ningún servicio consuma `catalog.evento` ni llame al
  endpoint.
