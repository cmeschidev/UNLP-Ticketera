## Why

Ahora que Sales puede leer la distribución desde el listado, Catalog puede publicar su
configuración real sin alterar los identificadores de asientos existentes.

## What Changes

- Exponer `asientos_por_fila` en el listado público.
- Permitir de 1 a 100 asientos por fila en borradores, desde la API y la interfaz.
- Avisar a Sales tras persistir la publicación. El ciclo periódico sigue reconciliando inventario.

## Capabilities

### Modified Capabilities

- `catalog/event-catalog`: contrato del listado público.
- `catalog/sector-management`: configuración y previsualización de sectores numerados.
- `catalog/event-management`: notificación posterior a la publicación.
