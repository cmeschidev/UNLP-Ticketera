## Why

Catalog necesita la URL de Sales y las credenciales de servicio para notificar publicaciones desde
Compose. La regla de 10 asientos por fila del dataset se mantiene al introducir layouts variables.

## What Changes

- Configurar el cliente `catalog` con las credenciales ya declaradas para ese servicio.
- Aclarar que las 10 butacas por fila son una regla del dataset versionado.

## Capabilities

### Modified Capabilities

- `platform/event-dataset`: explicita el alcance de la regla de filas de 10.
