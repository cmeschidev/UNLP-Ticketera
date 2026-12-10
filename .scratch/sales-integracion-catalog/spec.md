# Spec: integración de sales con los eventos de catalog

Status: blocked

Etapa I. Surge de la revisión de sales contra catalog del 2026-11-23 (ver `docs/sales/modelo-de-datos.md`,
puntos abiertos 1 a 3).

## Problem Statement

Sales vende entradas de un evento demo propio (ids numéricos 900001, 900101, 900102) porque el
contrato que espera de catalog (`GET /api/v1/events/{id}/sales-configuration` con asientos y el aviso
`PUT /api/v1/events/{id}/inventory`) no existe. Catalog guarda ids de texto (`VARCHAR(36)`, hoy
`e-1`, `s-1`) y `owner_id` de texto (`VARCHAR(64)`, hoy `o-1`), mientras sales los guarda como BIGINT
y UUID. Así sales no puede vender ningún evento real del catálogo, y la landing de catalog no tiene a
dónde enlazar la compra.

## Solution

Sales adopta los ids de catalog como texto opaco y toma los eventos reales del listado público de
catalog (`GET /api/v1/events`), completando de forma provisoria los datos que catalog todavía no
tiene. El evento demo de sales desaparece. Cuando catalog publique los datos que faltan (ver
"Pendientes de catalog"), sales reemplaza cada dato provisorio por el real.

## Etapas

1. **Etapa 0, housekeeping (sin change):** fix del botón "Actualizar" de `/compra/{id}` (el admin
   no puede refrescar una compra ajena), limpieza de ramas locales y PR de la documentación.
2. **Etapa 1, `etapa1-sales-ids-catalog`:** `evento_id`, `sector_evento_id` y `asiento_evento_id`
   a `VARCHAR(36)` y `owner_id` a `VARCHAR(64)` (10 columnas en 7 tablas, con migración de
   Alembic), tipos del dominio, schemas de la API, rutas, páginas y outbox. Sin cambio de
   comportamiento; el evento demo sigue, con ids de texto.
3. **Etapa 2, `etapa1-sales-eventos-catalog`:** sincronización periódica desde
   `GET /api/v1/events` (todas las páginas), idempotente, con los datos provisorios de abajo.
   Un sector no baja su capacidad por debajo de lo vendido o reservado; un evento que deja de
   estar en el listado detiene su venta sin borrarse; un precio nuevo aplica solo a reservas
   nuevas. Se quitan el evento demo y `SALES_DEMO_SEED`.
4. **Etapa 3, `etapa1-sales-contrato-catalog`:** depende de catalog. Reemplaza los datos
   provisorios por los reales a medida que catalog cierre sus pendientes.

## Datos provisorios de sales (Etapa 2)

| Dato | Provisorio | Se reemplaza con |
|---|---|---|
| Fin del evento | inicio + `SALES_DURACION_EVENTO_HORAS` (3 h por defecto) | issue 04 |
| Asientos de un sector numerado | generados desde la capacidad, filas de 10 (A1..A10, B1..B10, ...) | issue 06 |
| Ventana de venta | de `inicio_venta` al inicio del evento | issue 05 |
| Estado | en venta mientras el evento está en el listado | issue 07 |
| Aviso de cambios | consulta periódica del listado | issue 08 |
| Owner del evento | `SALES_OWNER_PROVISORIO_ID` (el listado no expone `owner_id`) | issue 02 |

## Pendientes de catalog

Un issue por pendiente en `issues/`:

1. [Ids de evento y sector en formato UUID](issues/01-ids-uuid.md)
2. [owner_id igual al id de usuario de identity](issues/02-owner-id-de-identity.md)
3. [Consulta de un evento por id](issues/03-consulta-por-id.md)
4. [Fin del evento](issues/04-fin-del-evento.md)
5. [Fin de la venta](issues/05-fin-de-la-venta.md)
6. [Asientos de los sectores numerados](issues/06-asientos-numerados.md)
7. [Estados del evento](issues/07-estados-del-evento.md)
8. [Aviso de cambios a sales](issues/08-aviso-de-cambios.md)
9. [Reglas de edición con la venta abierta](issues/09-edicion-con-venta-abierta.md)
10. [Moneda del precio](issues/10-moneda-del-precio.md)

El 02 es el más urgente: con `owner_id = o-1`, payments no tiene a quién liquidar el dinero de una
venta.

## Out of Scope

- La landing de catalog y el indicador de agotado (dependen de esta integración, pero son de catalog).
- Métricas y dashboard de sales (spec `dashboard-de-estado`).

## Comments

- 2026-12-03: estado `blocked`. Las etapas 1 y 2 están hechas (`etapa1-sales-ids-catalog` y `etapa1-sales-eventos-catalog`, archivados). La etapa 3, `etapa1-sales-contrato-catalog`, espera que catalog publique los datos que hoy sales completa de forma provisoria (fin del evento, asientos, owner), que dependen del contrato de eventos de catalog.
- 2026-12-03: el contrato de eventos pasó a la Etapa II como `etapa2-catalog-contrato-eventos`, así que la etapa 3 de esta spec también queda para la Etapa II. En la Etapa I sales sigue con la sincronización periódica y los datos provisorios. Los issues 03, 04, 07 y 08 quedan listos para esa etapa.
