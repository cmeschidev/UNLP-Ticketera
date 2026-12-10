# Proposal

## Why

payments retiene el dinero de cada evento hasta que el evento termina más N días, y para eso
necesita saber cuándo termina un evento, a qué owner pertenece y si se reprogramó o se canceló.
Hoy ese dato llega solo como un snapshot que manda sales al crear el intento de pago, así que una
reprogramación o una cancelación no le llega a payments y el admin tiene que corregirla a mano.
Este change fija el contrato que catalog le ofrece a los
demás servicios: qué eventos de dominio publica sobre un evento y qué endpoint permite consultarlo.

## What Changes

- Contrato de los eventos de dominio de catalog sobre el ciclo de vida de un evento:
  `catalog.evento.publicado`, `catalog.evento.reprogramado` y `catalog.evento.cancelado`, en el
  stream de Redis `catalog.evento`, con payload versionado y escritos con outbox transaccional.
- Orden y versión por evento (`version_evento` creciente), para que un consumidor descarte un
  mensaje viejo que llega tarde.
- Endpoint de consulta `GET /api/v1/eventos/{evento_id}` para servicios con el rol
  `catalog:reader` (y usuarios `admin`), con `owner_id`, estado, inicio, fin y versión.
- Reglas de compatibilidad del contrato: qué cambios son compatibles y cuáles exigen una
  versión nueva.
- Solo el contrato: la entidad `Evento` (creación, diseño, asientos numerados y zonas) se
  especifica en el change de gestión de eventos, que es el que implementa este contrato. Este
  change no agrega código.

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

- **catalog:** el change de gestión de eventos deberá implementar este contrato (outbox, relay
  al stream `catalog.evento` y el endpoint de consulta). Hasta entonces catalog no publica nada.
- **payments:** podrá consumir `catalog.evento` para crear, reprogramar y bloquear la retención
  de fondos de cada evento, en lugar de depender solo del snapshot de sales y de correcciones
  manuales del admin. También podrá usar el endpoint para verificar el owner de un evento.
- **sales:** podrá consumir los mismos eventos (por ejemplo, para dejar de vender un evento
  cancelado).
- **Dependencias:** el rol `catalog:reader` para servicios requiere los tokens servicio a
  servicio (client credentials en identity y su soporte en el paquete de autenticación
  compartido), que se especifican en sus propios changes de identity y platform.
- **Plan de rollback:** el change solo agrega una spec. Revertirlo es revertir su commit (o no
  mergear la rama) y no afecta código, datos ni contenedores. Si el contrato ya estuviera
  implementado, retirarlo exige primero que ningún servicio consuma `catalog.evento` ni llame al
  endpoint.
