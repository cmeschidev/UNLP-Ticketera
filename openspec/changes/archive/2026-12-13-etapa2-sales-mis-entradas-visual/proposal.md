# Proposal

## Why

`/mis-entradas` agrupa los tickets por evento, pero de cada evento muestra solo el nombre: no dice
cuándo es, dónde es ni cuál es el próximo, y no tiene imagen. Quien vuelve a la página el día del
evento tiene que buscar su entrada entre todas. Los eventos ya tienen lugar e imágenes en catalog
(`lugar`, `imagen_hero`, `imagen_tile`), y la landing de catalog las muestra, pero sales no las
guarda.

## What Changes

- **Página `/mis-entradas`** según el mockup `docs/mockups/sales/mis-entradas.svg`:
  - **Próximo evento destacado** arriba: imagen horizontal, cuenta regresiva ("Hoy", "Mañana",
    "Faltan N días"), fecha y hora, lugar y sus entradas desplegadas como talones.
  - **Próximos**, ordenados por fecha: imagen cuadrada, fecha y hora, lugar, cantidad de entradas
    y un desplegable con las entradas.
  - **Pasados**, atenuados y plegados, con la etiqueta "Finalizado".
  - Un evento sin imagen muestra su inicial en el lugar de la foto.
  - Sin tickets, la página sigue igual que hoy.
- **Sales guarda el lugar y las dos rutas de imagen** de cada evento al sincronizar, como dato
  descriptivo que se actualiza igual que el nombre o las fechas.
- **Catalog suma `lugar`, `imagen_hero` e `imagen_tile`** a la consulta individual
  `GET /api/v1/events/{evento_id}`, que es la que usa sales para sincronizar un evento. Es un cambio
  aditivo: el listado público ya los trae.

## Etapa y requisitos

Etapa II. Mejora de la interfaz del cliente: no la pide `docs/requerimientos.pdf` y no cambia
ninguna regla de venta. Usa datos que catalog ya tiene.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `sales/tickets`: la página de mis entradas.
- `sales/inventory-sync`: lugar e imágenes del evento guardados en sales.
- `catalog/event-contract`: la consulta individual devuelve el lugar y las imágenes.

## Impact

- **Catalog:** `presentation/api/schemas.py` (`EventoPublicadoOut`) y sus tests. Sin migraciones.
- **Sales:**
  - una migración con tres columnas nuevas en `estado_venta_evento`;
  - `ConfiguracionDeVenta`, el mapeo del listado y de la consulta individual, el repositorio;
  - la vista de tickets (`TicketVista`) y la página `mis_entradas.py`, con su CSS;
  - los tests.
- **Despliegue independiente:** sales acepta que la consulta individual no traiga los campos nuevos
  (catalog anterior) y los toma del listado periódico. Al primer ciclo después de desplegar, cada
  evento con lugar o imágenes se informa una vez como `actualizado`.
- `GET /api/v1/tickets` no cambia.
