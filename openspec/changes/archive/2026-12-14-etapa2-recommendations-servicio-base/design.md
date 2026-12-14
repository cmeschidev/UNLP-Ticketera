## Context

Los incrementos 1 (localidad estructurada en catalog) y 2 (contratos internos de sales con el
rol `sales:recommendations_reader`) ya están en `dev` o en este árbol. El diseño aprobado pide
un microservicio nuevo, independiente, con las convenciones de los existentes (notifications es
la referencia más reciente: capas, container perezoso, `settings` por entorno, Alembic vía
Reflex, health sin dependencias duras).

## Decisiones

- **Estructura espejo de notifications, sin Redis.** Mismos nombres de módulo y patrones
  (`Container` con propiedades perezosas, `SqlUnitOfWork`, `RelojDelSistema`, router
  `health`/`sesion`), pero sin redis, cola ni workers: este incremento no tiene nada que
  consumir ni entregar en segundo plano, y la caché del motor todavía no existe.
- **Identidad solo desde el token.** `GET`/`PUT /preferencias` y `POST /vistas` usan
  `current_user`; el cuerpo no admite `usuario_id`. Un token de servicio recibe 403: las
  preferencias son de la persona, no de un cliente.
- **Preferencias: una fila por usuario, tipos como JSONB.** La PK es `usuario_id`; `tipos` es
  un array JSONB (la lista vigente de catalog, duplicada en el dominio como valores estables:
  el servicio no importa el dominio de catalog). El `PUT` es reemplazo completo (upsert);
  zona vacía/`null` la quita. Sin fila, el `GET` devuelve defaults en vez de 404: es el estado
  inicial legítimo de un usuario nuevo.
- **Vistas: la PK es la deduplicación.** `(usuario_id, evento_id, minuto)` con el minuto
  truncado en UTC en el dominio; `registrar` es `INSERT … ON CONFLICT DO NOTHING …
  RETURNING` (con psycopg, `rowcount` no es confiable; mismo criterio que notifications).
  La respuesta es idempotente dentro del minuto: 200 con la misma vista.
- **Ventana de 24 h y retención de 30 días.** `recientes(usuario, desde)` sirve la actividad
  de las últimas 24 h que el motor consumirá después (índice `(usuario_id, vista_en)`). La
  retención (`RECOMMENDATIONS_RETENCION_VISTAS_DIAS`, default 30) se aplica con un `DELETE`
  indexado al registrar cada vista: sin tarea periódica, costo acotado por request de
  escritura, y el dato vencido no se necesita para ningún cálculo (la ventana es de 24 h).
- **Schema y aprovisionamiento como el resto.** `db-init` crea usuario+schema desde
  `SERVICES` (+ `RECOMMENDATIONS_DB_PASSWORD`); la migración inicial crea también `log_entry`
  para `LOG_TO_DB`.
- **Cliente de servicio aprovisionado, sin uso todavía.** El compose registra
  `recommendations` en identity con `catalog:reader` y `sales:recommendations_reader`; el
  container ya expone `service_tokens`, pero ningún código lo usa en este incremento.

## Fuera de alcance

Motor de recomendación, caché propia, interfaz del dashboard y clientes HTTP a catalog/sales
(los tres llegan en incrementos siguientes, en ese orden).
