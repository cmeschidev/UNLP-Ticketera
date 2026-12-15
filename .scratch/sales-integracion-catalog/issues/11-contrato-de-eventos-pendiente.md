# Alinear el contrato de eventos de Catalog con el equipo

Status: ready-for-agent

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
- 2026-12-14 (cierre de la Etapa II, Q6 decidida): pasa a la Etapa III. El enunciado no pide el
  contrato asíncrono de catalog en la Etapa II. El change `etapa2-catalog-contrato-eventos-a-etapa3`
  quita de `catalog/event-contract` los requisitos del stream, el outbox, el orden y el versionado, y
  fija `version_evento` en `1` en la consulta individual. En la Etapa III vuelven como un change
  propio de catalog: stream `catalog.evento`, outbox transaccional y `version_evento` persistido,
  junto con la reprogramación y la cancelación.
