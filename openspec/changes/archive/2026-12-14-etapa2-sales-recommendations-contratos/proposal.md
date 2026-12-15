## Why

El microservicio `recommendations` (diseño aprobado, incrementos siguientes) necesita dos
insumos que solo sales conoce: qué compró cada usuario y cuántas entradas se vendieron por
evento. Hoy no hay forma de obtenerlos sin leer la base de sales, lo que el diseño prohíbe.

## What Changes

- `GET /api/v1/usuarios/{usuario_id}/historial`: compras confirmadas por evento (cantidad de
  entradas y última compra), incluyendo eventos pasados. Las reservas pendientes y las compras
  no confirmadas no cuentan: solo tickets `VALIDO`.
- `GET /api/v1/estadisticas/eventos`: entradas efectivamente vendidas por evento (tickets
  `VALIDO`), para popularidad.
- Ambos exigen token de servicio con el rol `sales:recommendations_reader` y agregan en SQL
  en una sola consulta cada uno, sobre la lectura de solo lectura existente.
- Sin cambios en reservas, pagos, inventario ni en la caché en desarrollo (ADR-0003).
