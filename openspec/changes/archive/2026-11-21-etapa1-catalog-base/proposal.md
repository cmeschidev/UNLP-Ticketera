# Proposal

## Why

La Ticketera necesita un microservicio `catalog` (Catálogo de eventos) que, en los changes de dominio,
será el dueño de los eventos (fecha, horario, lugar e inicio de la venta), los lugares con sus sectores, capacidades y precios, y la publicación de eventos por sus organizadores (`event_owner`). Antes de modelar ese dominio hace falta su base: un servicio que
levante con el resto del sistema, con su schema propio, sus healthchecks, su API documentada,
la validación de los tokens de identity y una interfaz con la identidad visual común. Separar la
base del dominio deja los changes de dominio enfocados en las reglas de negocio y permite
levantar el sistema completo con todos sus servicios desde la Etapa I.

Pertenece a la **Etapa I (Core)** de `docs/requerimientos.pdf`: cubre la base de backend y APIs
del servicio y su integración con la autenticación. Las reglas de negocio y los mockups de sus
pantallas llegan con los changes de dominio de `catalog`.

## What Changes

- Nuevo microservicio `services/catalog/` (N = 2): app Reflex 0.11 con una API FastAPI
  montada con `api_transformer` y las capas DDD (`domain/`, `application/`, `infrastructure/`,
  `presentation/`) vacías y documentadas.
- Interfaz en `:3002` y API en `:8002`, con Swagger en `/docs`, `GET /health` y
  `GET /health/ready` (base y Redis).
- `GET /api/v1/sesion`: devuelve el id y los roles del access token, validado con el JWKS de
  identity mediante `ticketera-auth` (401 sin token válido, 503 sin claves de identity).
- Página `/`: exige una sesión de identity (redirige a renovarla o al login, según el contrato
  de `ticketera-auth`), muestra el usuario y sus roles, y usa el logo, el favicon y los estilos
  de los assets compartidos (`ticketera-assets`).
- Schema y usuario `catalog` en PostgreSQL (aprovisionados por `db-init`), con la migración
  inicial (tabla `log_entry` de la bitácora) aplicada al arrancar.
- Dockerfile, contenedor `catalog` en `docker-compose.yml` con healthcheck, variables en
  `.env.example` y el servicio en el `README.md` (estructura, puertos y verificación).

## Capabilities

### New Capabilities
- `catalog/service-base`: arranque, salud, API documentada, validación de la sesión e interfaz
  inicial del servicio catalog.

### Modified Capabilities
<!-- Ninguna. -->

## Impact

- Código nuevo: `services/catalog/` y su entrada en `uv.lock`.
- `docker-compose.yml`: contenedor `catalog` y `SERVICES` por defecto con `catalog`;
  `.env.example` y `README.md`.
- No cambia la API ni el comportamiento de los servicios existentes.
- **Rollback:** revertir el commit del change y, en un entorno ya levantado, borrar el schema
  con `ticketera-db deprovision catalog --yes`. Ningún otro servicio depende todavía de
  `catalog`.
