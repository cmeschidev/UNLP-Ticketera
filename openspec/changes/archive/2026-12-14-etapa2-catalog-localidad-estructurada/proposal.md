## Why

El diseño aprobado del microservicio `recommendations` necesita la localidad como dato
estructurado: hoy Catalog solo guarda `lugar` (nombre) y `direccion` (texto libre), sin ciudad
ni provincia separadas, así que cualquier recomendación por zona tendría que parsear texto libre.
Este es el primer incremento de esa entrega: localidad estructurada en Catalog, sin avanzar con
el servicio ni con la caché (que Leo implementa en paralelo y no se toca acá).

## What Changes

- **Dominio y persistencia:** `Evento` suma `ciudad` y `provincia` opcionales (texto ≤100,
  vacío ⇒ nulo), con columnas nuevas e migración aditiva. El backfill solo completa desde
  `direccion` cuando los últimos segmentos coinciden con una provincia conocida; el resto queda
  nulo, sin inventar datos.
- **API:** los campos viajan en `EventoOut`, `EventoGestionOut` y `EventoPublicadoOut`
  (aditivo y compatible); la gestión acepta opcionales al crear/editar; el listado público suma
  filtros `provincia`, `ciudad` y `tipo`, combinables con los existentes.
- **Formulario de owner:** campos Ciudad y Provincia opcionales en alta/edición.
- **Cargador del dataset:** el adaptador envía la ciudad/provincia estructuradas del lugar del
  dataset (ya las tiene; hoy las aplana en `direccion`).
- **Sin cambios** en contratos vigentes: `lugar` y `direccion` se conservan tal cual, los
  eventos existentes siguen válidos con localidad nula, y no se toca la caché de Catalog/Sales
  en desarrollo paralelo.

## Capabilities

### Modified Capabilities

- `catalog/event-catalog`: el listado suma campos de localidad y filtros por provincia, ciudad
  y tipo.

## Impact

- **Catalog:** dominio, modelo SQLModel, migración Alembic (aditiva con backfill en SQL),
  repositorio, casos de uso, schemas, endpoint de listado y formulario Reflex; tests unitarios
  e integración.
- **Dataset (paquete platform):** solo el adaptador del cargador y su espejo de test; sin
  cambios de datos ni del SQLite versionado.
- **OpenSpec:** este change; el diseño completo del microservicio `recommendations` aprobado
  queda resumido en el design para los incrementos siguientes (Sales, servicio, motor, caché,
  UI), que no forman parte de este PR.
