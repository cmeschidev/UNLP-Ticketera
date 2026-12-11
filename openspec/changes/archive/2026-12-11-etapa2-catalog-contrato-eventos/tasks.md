# Tasks

## 1. Contrato contra el modelo actual de catalog

- [x] 1.1 Verificar contra `services/catalog/catalog/domain/evento.py` y `presentation/api/schemas.py` que cada campo de `data` y de la consulta sale del agregado sin cambiarlo: `evento_id` y `owner_id` string, `nombre`, `publicado` → `estado` `publicado`, inicio y fin locales en `America/Argentina/Buenos_Aires` con `fecha_fin`/`hora_fin` opcionales → `fin` `null`; corregir la spec si algo no encaja
- [x] 1.2 Verificar que `GET /api/v1/events/{evento_id}` no choca con rutas existentes de catalog (`events.py`, `owner_events.py`, `sesion.py`) ni con las que sales llama a catalog (`services/sales`, cliente de catalog): `grep` de `/api/v1/events/` sin otra ruta GET con ese patrón
- [x] 1.3 Verificar que `catalog.evento` y el envoltorio siguen la convención de los streams del sistema (`openspec/specs/notifications/event-notifications`, `openspec/specs/payments/simulator`): mismo formato de nombre y mismos campos de envoltorio

## 2. Verificación

- [x] 2.1 Correr `openspec validate etapa2-catalog-contrato-eventos --strict` y `openspec validate --specs --strict`; todo en verde
- [x] 2.2 Confirmar con `git diff --stat origin/service/catalog` que el change solo toca `openspec/` (sin código, `docker-compose.yml`, contenedores ni datos demo, así que `docker compose up --build` no cambia)
- [x] 2.3 Mostrar el resultado al usuario y esperar su confirmación antes de commitear

## Workflow follow-up

- Después de la confirmación: commits de propuesta y archivo (`openspec archive`), con su entrada en `docs/bitacora.md`, y PR a `service/catalog`.
- En `.scratch/sales-integracion-catalog/` (rama de platform, no esta, para no chocar con `dev`):
  - issue 03: la ruta ya es `GET /api/v1/events/{evento_id}`, pero el endpoint del contrato no trae sectores, así que no alcanza para que sales sincronice un evento; sumarlos más adelante es un cambio compatible;
  - issue 01: el contrato pide ids string, no UUID.
- `docs/sales/modelo-de-datos.md` §8: el contrato ya no tiene `reprogramado` ni `cancelado` y la ruta es `/api/v1/events/{evento_id}` (en un change de sales o de platform).
