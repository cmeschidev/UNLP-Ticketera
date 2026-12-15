# Alinear el contrato de eventos de Catalog con el equipo

Status: needs-triage

La sincronización de inventario individual está entregada por HTTP. Quedan abiertos, sin
retirar ni declarar satisfechos, los requisitos de
[`catalog/event-contract`](../../../openspec/specs/catalog/event-contract/spec.md) de Redis
Streams (`catalog.evento`), publicación vía outbox transaccional y versionado incremental
del evento. El endpoint individual devuelve `version_evento: 1`, sin persistir ni incrementar
esa versión.

## Comments

- 2026-12-14: `needs-triage`. Separado del cierre del aviso HTTP y la consulta directa para
  acordar con el equipo alcance, publicación, consumo e idempotencia antes de implementar.
- 2026-12-14 (cierre de la Etapa II): sin decidir todavía (consulta en curso). Propuesta: Redis Streams, outbox y versionado a la Etapa III, y ajustar `catalog/event-contract` a la sincronización HTTP antes de cerrar la Etapa II.
