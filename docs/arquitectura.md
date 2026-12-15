# Arquitectura de tiketeAR — Etapa II

El [diagrama Excalidraw](arquitectura.excalidraw) conserva la vista histórica de la Etapa I.
La topología integrada y validada de la Etapa II es la siguiente:

| N.º | Servicio | Responsabilidad | Interfaz / API |
|---|---|---|---|
| 1 | Identity | Cuentas, sesiones, roles y clientes de servicio | `3001` / `8001` |
| 2 | Catalog | Eventos publicados, lugar, configuración comercial y landing | `3002` / `8002` |
| 3 | Sales | Inventario de venta, reservas, compras y entradas | `3003` / `8003` |
| 4 | Payments | Cobro, checkout, ledger y liquidaciones | `3004` / `8004` |
| 5 | Notifications | Envío y seguimiento de avisos | `3005` / `8005` |
| 6 | Recommendations | Preferencias, vistas y motor de recomendaciones | `3006` / `8006` |
| 7 | Dashboard | Estado y estadísticas del sistema para administración | `3007` / `8007` |

## Recommendations y sus contratos

- **Navegador → Catalog → Recommendations:** la landing `/events` renderiza los bloques
  del motor; el backend de Catalog reenvía la sesión si existe y consulta el motor por HTTP.
  El público puede explorar por localidad sin sesión; preferencias y vistas requieren una cuenta.
- **Recommendations → Identity, Catalog y Sales:** Identity emite los tokens. El cliente
  `recommendations` lee el listado de Catalog con `catalog:reader`, y el historial y los
  vendidos de Sales con `sales:recommendations_reader`. No accede a bases de otros servicios.
- **Persistencia y caché:** `db-init` aprovisiona el usuario y schema `recommendations` en
  PostgreSQL; allí persisten preferencias y vistas. Redis conserva candidatos, vendidos y
  resultados, no sustituye su fuente. Ver [ADR-0003](adr/0003-estrategia-de-cache.md) y
  [ADR-0005](adr/0005-estrategia-de-recomendacion-hibrida-de-eventos.md).
- **Catalog → Sales:** el aviso HTTP al publicar dispara una consulta individual por ID
  para sincronizar inventario. La reconciliación periódica mantiene el listado paginado.

Dashboard, Simulador y RedisInsight conservan sus roles operativos; el Simulador y RedisInsight
se habilitan mediante perfiles. En la Etapa II, Catalog se integra con Sales solo por HTTP: el
aviso al publicar y la consulta individual. El contrato asíncrono de eventos de Catalog (Redis
Streams, outbox transaccional y versionado incremental) pasa a la Etapa III. `version_evento` vale
`1` en la consulta individual porque un evento publicado no cambia; no es una versión persistida.

Ver [validación y límites de la entrega](validacion-recommendations-etapa2.md).
