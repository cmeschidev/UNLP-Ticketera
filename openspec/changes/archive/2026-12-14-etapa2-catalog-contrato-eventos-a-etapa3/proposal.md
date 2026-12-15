## Why

La spec `catalog/event-contract` exige que catalog publique `catalog.evento.publicado` en un Redis
Stream, con outbox transaccional, orden, entrega al menos una vez y versionado. Nada de eso está
implementado. La sincronización con sales que sí se entregó es HTTP: un aviso al publicar más la
consulta individual por id. La consulta devuelve `version_evento` fijo en `1`, sin persistirlo.

En el cierre de la Etapa II (grill-me del 2026-12-14, Q6) se decidió pasar el contrato asíncrono a la
Etapa III. Las razones:
- El enunciado no lo pide en la Etapa II.
- La comunicación asíncrona entre servicios ya está demostrada en identity, payments y notifications.
- La Etapa III trae colas y procesamiento asíncrono, que es el contexto natural para retomarlo.

Hay que ajustar la spec para que describa lo entregado. Si no, la Etapa II cerraría con requisitos
vigentes que no se cumplen.

## What Changes

- **Se quitan** de `catalog/event-contract` los seis requisitos del contrato asíncrono:
  - el stream de publicación;
  - el envoltorio de los mensajes;
  - los datos del payload;
  - la publicación transaccional;
  - el orden y la entrega al menos una vez;
  - la compatibilidad del contrato.

  Pasan a la Etapa III, donde volverán como un change propio de catalog, junto con la
  reprogramación y la cancelación.
- **Se modifica** la consulta individual `GET /api/v1/events/{evento_id}`: `version_evento` queda
  especificado como lo que es hoy, un valor fijo en `1`, porque un evento publicado no cambia (no se
  edita ni se reprograma). Se mantiene en la respuesta para que el contrato HTTP no cambie.
- Se actualiza a mano el Purpose de la spec: describe el contrato HTTP y quita la frase "no habrá
  Etapa III", que quedó desactualizada.
- Se actualizan los textos que hablan del contrato como pendiente de alineación: `docs/arquitectura.md`
  y el issue `.scratch/sales-integracion-catalog/issues/11`, que pasa a la Etapa III.
- No hay cambios de código ni de API: el endpoint, sus campos y la autorización no cambian.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `catalog/event-contract`: se quitan los requisitos del stream asíncrono y se precisa
  `version_evento` en la consulta individual.

## Impact

- **Specs:** `openspec/specs/catalog/event-contract/spec.md`, incluido su Purpose.
- **Documentación:** `docs/arquitectura.md`, `.scratch/sales-integracion-catalog/issues/11` y el índice
  `.scratch/README.md`.
- **Código:** ninguno. `catalog` ya responde `version_evento: 1`; sales y payments no consumen ningún
  stream de catalog.
- **Servicios:** catalog, sales (consumidor de la consulta) y payments (consumidor previsto, sin uso
  hoy). Ningún contenedor ni puerto cambia en `docker-compose.yml`.

## Etapa y requisitos

Etapa II de `docs/requerimientos.pdf`, como parte de su cierre. Mantiene cubierto el desafío técnico
"Arquitectura de microservicios": la comunicación síncrona catalog → sales sigue especificada en esta
spec, en `catalog/event-management` y en `sales/inventory-sync`. La asíncrona sigue cubierta por los
streams de identity, payments y notifications. El contrato asíncrono de catalog pasa a la Etapa III
("Escalabilidad: colas de venta, devoluciones...").

## Rollback

Es un cambio solo de documentación y spec. Para revertirlo:
1. Revertir el commit del change.
2. Restaurar `openspec/specs/catalog/event-contract/spec.md` desde
   `openspec/changes/archive/2026-12-11-etapa2-catalog-contrato-eventos/`.

No hay datos ni despliegues que deshacer.
