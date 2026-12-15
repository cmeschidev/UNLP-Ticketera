# Tasks

## 1. Localidad estructurada en Catalog

- [x] 1.1 Dominio: `ciudad`/`provincia` opcionales en `Evento` y `DatosEdicionEvento`
  (validación de longitud, vacío ⇒ nulo), creación con `crear_borrador` y reemplazo al editar.
- [x] 1.2 Persistencia: columnas en `EventoRow`, mapeo en repositorio SQL (altas, edición,
  lecturas) y migración aditiva con backfill conservador desde `direccion` (solo provincia
  conocida; el resto nulo).
- [x] 1.3 API: campos en `EventoOut`, `EventoGestionOut` y `EventoPublicadoOut`; entrada
  opcional en `EventoGestionIn`; filtros `provincia`, `ciudad` y `tipo` en el listado público
  combinables con `q`/`desde`/`hasta`.
- [x] 1.4 Formulario de owner (Reflex): campos Ciudad/Provincia opcionales en alta y edición,
  con su validación y precarga desde el evento.

## 2. Adaptación del cargador del dataset

- [x] 2.1 El adaptador envía `ciudad`/`provincia` estructuradas del lugar del dataset; espejo
  de `EventoGestionIn` en los tests del paquete actualizado.

## 3. Pruebas y documentación

- [x] 3.1 Tests unitarios de dominio/API (campos, filtros, validaciones) y de integración
  (listado filtrado sobre PostgreSQL real y migración con backfill).
- [x] 3.2 README de Catalog actualizado (campos y filtros nuevos); suite del paquete
  `ticketera-eventos-ar` en verde para el cambio del adaptador.

## 4. Fuera de alcance (diseño aprobado, incrementos siguientes)

- El servicio base, el motor y la caché de `recommendations` se entregaron en sus propios
  changes `etapa2-recommendations-servicio-base`, `etapa2-recommendations-motor` y
  `etapa2-recommendations-cache`.
- Historial y estadísticas de Sales se entregaron en `etapa2-sales-recommendations-contratos`.
- La UI de tres bloques se entregó en `etapa2-catalog-recomendaciones-ui`.
