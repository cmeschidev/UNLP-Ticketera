# Tasks

## 1. Identity: dependencia y repositorios

- [x] 1.1 Sumar `ticketera-estadisticas` a `services/identity/pyproject.toml` (dependencia y
  `[tool.uv.sources]`) y regenerar `uv.lock`.
- [x] 1.2 Puertos `UsuarioRepository.contar_por_estado()`, `UsuarioRepository.contar_activos_por_rol()` y
  `Outbox.contar_sin_publicar()`, con su implementación SQL y la de los fakes de los tests unitarios.
  Tests de integración en `test_repositories.py`:
  - activos e inactivos;
  - roles solo de cuentas activas, ordenados, sin roles con cero cuentas;
  - outbox con eventos publicados y sin publicar.

## 2. Identity: aplicación

- [x] 2.1 `application/estadisticas.py`: `EstadisticasView` y `ConsultarEstadisticas`, que lee todo en una
  unidad de trabajo sin `commit`. Tests unitarios con los fakes:
  - los conteos del escenario de la spec;
  - sin cuentas, todo en cero y la tabla vacía.

## 3. Identity: presentación

- [x] 3.1 Mover `_db_ok` y `_redis_ok` de `health.py` a `api/dependencias.py` sin cambiar `/health/ready`.
  Los tests de `test_api_health.py` siguen pasando.
- [x] 3.2 Dependencia `lector_de_estadisticas`: el servicio necesita `identity:stats_reader`, y el usuario,
  `admin` o `identity:admin`. Tests de integración:
  - 200 con `identity:admin` y con el token de servicio con el rol;
  - 401 sin token;
  - 403 con `customer`, con un servicio sin el rol y con un usuario que tiene `identity:stats_reader`.
- [x] 3.3 Router `api/estadisticas.py` en `RUTA`, con `response_model=EstadoServicio`, montado en
  `app.py`:
  - salud y dependencias según la base y Redis;
  - sin indicadores con la base caída;
  - conteos en un hilo.

  Tests de integración:
  - el escenario de conteos de la spec;
  - dos pedidos simultáneos con los mismos conteos;
  - Redis caído (`degradado`, con indicadores);
  - base caída (`caido`, sin indicadores, 200);
  - la respuesta valida contra `EstadoServicio`.
- [x] 3.4 La ruta aparece en el OpenAPI con 200, 401 y 403 (`test_openapi.py`).

## 4. Documentación

- [x] 4.1 `services/identity/README.md`: la ruta, quién la lee, los indicadores y el comportamiento con la
  base o Redis caídos.
- [x] 4.2 `packages/ticketera-estadisticas/README.md`: recomendar la autorización estricta (servicio con
  `stats_reader`, usuario con `admin` o `<servicio>:admin`) en lugar de `require_roles(..., servicios=True)`.
- [x] 4.3 README raíz, paso 26: identity muestra sus indicadores (usuarios activos e inactivos, por rol,
  solicitudes pendientes y eventos sin publicar) y los demás siguen con "todavía no publica estadísticas".

## 5. Verificación

- [x] 5.1 `ruff check`, `ruff format --check`, los tests de identity (unitarios y de integración) y
  `openspec validate --specs --strict`.
- [x] 5.2 Desde una copia limpia (worktree), con Docker en un proyecto aparte y puertos corridos:
  1. `docker compose up --build --wait` levanta todo el sistema sano;
  2. el dashboard muestra en identity los indicadores con los usuarios demo y la tabla por rol;
  3. `GET /api/v1/estadisticas` de identity responde 200 al admin y 403 al owner;
  4. registrar un usuario nuevo suma uno a `usuarios_activos` y a `customer` (después de los 25 s de caché
     o con "Refrescar");
  5. con `docker compose stop redis`, identity aparece `degradado` con indicadores.

  Resultado (2026-12-14): 2, 3 y 4 cumplen. Dos problemas ajenos a este change quedan para changes de
  platform:
  - 1: `recommendations` queda `unhealthy`, porque el healthcheck del compose consulta `/api/v1/health` y
    el servicio expone `/health`. El resto del sistema queda sano.
  - 5: identity responde 200 `degradado` con indicadores, pero tarda unos 4 s (Docker resuelve lento el
    nombre del Redis detenido). El dashboard corta a los 3 s y pedir un token de servicio sin Redis
    también es lento, así que el panel lo muestra con `timeout`.
- [x] 5.3 Dar de baja el proyecto de verificación y quitar el worktree.
