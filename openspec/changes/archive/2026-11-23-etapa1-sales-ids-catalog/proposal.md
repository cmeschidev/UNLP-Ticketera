# Proposal

## Why

Sales guarda los ids que vienen de catalog (`evento_id`, `sector_evento_id`, `asiento_evento_id`)
como BIGINT y el `owner_id` del evento como UUID, pero catalog usa ids de texto (`VARCHAR(36)`, hoy
`e-1`, `s-1`) y `owner_id` de texto (`VARCHAR(64)`, hoy `o-1`). Con esos tipos sales no puede
guardar ningún evento real del catálogo. Es la Etapa 1 del plan de
`.scratch/sales-integracion-catalog/spec.md`, y conviene hacerla ahora, mientras la base de sales
solo tiene el evento demo y sus compras de prueba.

**Etapa:** I (Core) de `docs/requerimientos.pdf`. Prepara la compra de entradas (numeradas y por
zona) de los eventos que publican los event owners en catalog; no agrega funcionalidad nueva.

## What Changes

- **BREAKING** Los ids de catalog pasan a ser texto en toda la API de sales (`/api/v1`): parámetros
  de ruta `{event_id}`, cuerpos (`evento_id`, `sector_evento_id`, `asiento_evento_id` de
  `POST /api/v1/reservations`) y respuestas (disponibilidad, reservas, órdenes y tickets) los
  envían como strings JSON. Un id SHALL tener de 1 a 36 caracteres entre letras, dígitos, `-` y `_`;
  otro formato, o un número JSON, responde 422. Se mantiene `/api/v1` (ver design D1).
- El `owner_id` del evento pasa a ser texto de hasta 64 caracteres, como en catalog y payments.
- Migración de Alembic: 10 columnas en 7 tablas cambian de tipo, convirtiendo los datos existentes.
  El downgrade solo vuelve atrás si todos los ids siguen siendo numéricos y los owners UUID; si no,
  falla con un mensaje que indica qué valores lo impiden.
- Los payloads del outbox (`ReservaCreada`, `ReservaVencida` y los de órdenes) llevan los ids como
  strings.
- El evento demo sigue, con sus ids como texto (`"900001"`, `"900101"`, `"900102"`, asientos
  `"9001001"`...), y las páginas `/eventos/{id}`, `/reservas/{id}`, `/compra/{id}` y
  `/mis-entradas` funcionan igual.
- Sin cambio de comportamiento: reservas, checkout, pagos y tickets hacen lo mismo que antes.

Fuera de alcance: tomar los eventos reales del listado de catalog y quitar el evento demo (Etapa 2,
`etapa1-sales-eventos-catalog`), y el contrato definitivo con catalog (Etapa 3).

## Capabilities

### New Capabilities
<!-- Ninguna. -->

### Modified Capabilities
- `sales/inventory-sync`: los ids de catalog y el `owner_id` se guardan como texto, con un formato
  definido; la notificación acepta ids de texto y rechaza los de formato inválido.
- `sales/availability`: el `event_id` de la consulta es texto y los ids de la respuesta son strings.
- `sales/reservations`: el cuerpo de la reserva lleva los ids de catalog como strings.

## Impact

- **Código:** `services/sales/` en todas sus capas: tipos del dominio (inventario, configuración,
  reservas, compras, puertos), repositorios SQL, cliente de catalog, schemas y routers de la API,
  páginas de Reflex, evento demo y outbox.
- **Datos:** una migración de Alembic en el schema `sales` (tipos, FKs e índices). Las bases
  locales existentes se migran sin `docker compose down -v`.
- **API:** cambio de tipo de los ids de catalog en `/api/v1` (BREAKING). Hoy solo los usan las
  páginas de sales; ningún otro servicio consume esos endpoints.
- **Otros servicios:** ninguno. Payments ya recibe `evento_id` y `owner_id` como texto.
- **Infraestructura y docs:** sin variables ni contenedores nuevos. `SALES_DEMO_OWNER_ID` sigue
  aceptando el UUID actual. Se actualizan `docs/sales/modelo-de-datos.md`, los `curl` del README y
  `services/sales/README.md`.

## Rollback

- Revertir el merge del change y aplicar el downgrade de la migración
  (`alembic downgrade -1` dentro del contenedor de sales) antes de volver a la imagen anterior.
- El downgrade funciona mientras los ids sigan siendo numéricos, que es el caso hasta la Etapa 2
  (solo existe el evento demo). Si ya se guardaron ids de texto, el downgrade falla sin cambiar nada
  y la vuelta atrás requiere borrar esos eventos (o recrear la base local con
  `docker compose down -v`).
