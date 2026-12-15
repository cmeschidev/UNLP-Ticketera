# Tasks

## 1. Notifications: dependencia y repositorio

- [x] 1.1 Sumar `ticketera-estadisticas` a `services/notifications/pyproject.toml` (dependencia y
  `[tool.uv.sources]`) y regenerar `uv.lock`.
- [x] 1.2 Puertos `NotificacionRepository.contar_por_canal(desde)` y `pendiente_mas_antiguo()`, con
  `ConteoCanal`, su implementación SQL y la de los fakes de `tests/fakes.py`. Tests de integración en
  `test_repositorios.py`:
  - pendientes de cualquier fecha;
  - enviados y fallidos solo desde `desde`;
  - canal sin filas ausente del dict (la vista lo completa);
  - el pendiente más antiguo, y `None` sin pendientes.

## 2. Notifications: aplicación

- [x] 2.1 `application/estadisticas.py`: `EstadisticasView`, con totales y una fila por canal
  (`email` y `sms`, siempre presentes), y `ConsultarEstadisticas`, que lee en una unidad de trabajo sin
  `commit` con el reloj de `deps`. Tests unitarios con los fakes:
  - el escenario de la spec;
  - la cola vacía.

## 3. Notifications: presentación

- [x] 3.1 Mover `_db_ok` y `_redis_ok` de `health.py` a `api/dependencias.py` con `chequear(request)`,
  sin cambiar `/health/ready`. Los tests de salud siguen pasando.
- [x] 3.2 Estado de los circuitos `smtp`, `sms` e `identity` desde los breakers del contenedor:
  - `open` → `caido` con "circuito abierto";
  - `half-open` → `ok` con "circuito en prueba";
  - `closed` → `ok`;
  - sin Redis no se leen: los tres en `ok` con "sin datos del circuito".

  Tests unitarios con breakers en memoria.
- [x] 3.3 Dependencia `lector_de_estadisticas`. Tests de integración:
  - 200 con `notifications:admin` y con el token de servicio con el rol;
  - 401 sin token;
  - 403 con `customer`, con un servicio con solo `notifications:send` y con un usuario que tiene
    `notifications:stats_reader`.
- [x] 3.4 Router `api/estadisticas.py` en `RUTA`, con `response_model=EstadoServicio`, montado en
  `app.py`. Tests de integración:
  - el escenario de la spec;
  - la cola vacía con la nota "sin pendientes";
  - dos pedidos simultáneos con los mismos conteos y sin cambios en la cola;
  - el circuito `smtp` abierto (`degradado`, con indicadores);
  - Redis caído (`degradado`, circuitos "sin datos del circuito");
  - la base caída (`caido`, sin indicadores, 200);
  - la respuesta valida contra `EstadoServicio`.
- [x] 3.5 La ruta aparece en el OpenAPI con 200, 401 y 403.

## 4. Documentación

- [x] 4.1 `services/notifications/README.md`: documentar la ruta, quién la lee, los indicadores, las
  dependencias, y qué pasa si se caen la base, Redis o un circuito.
- [x] 4.2 README raíz, paso 26: notifications muestra sus indicadores (la cola, los envíos de las últimas
  24 h y la tabla por canal), y `smtp`, `sms` e `identity` aparecen como dependencias.

## 5. Verificación

- [x] 5.1 Correr `ruff check`, `ruff format --check`, los tests de notifications (unitarios y de
  integración) y `openspec validate --specs --strict`.
- [x] 5.2 Verificar en Docker desde una copia limpia (worktree), en un proyecto aparte y con los puertos
  corridos:
  1. `docker compose up --build --wait` levanta todo el sistema sano;
  2. el dashboard muestra en notifications los indicadores y las cinco dependencias en `ok`;
  3. `GET /api/v1/estadisticas` de notifications responde 200 al admin y 403 al owner;
  4. una compra o un registro suma un envío enviado en `enviadas_24h` y en la fila `email`;
  5. con `docker compose stop mailpit` y varios envíos nuevos, los pendientes crecen y, tras cinco fallas
     seguidas, `smtp` aparece `caido` y la salud `degradado`;
  6. con `docker compose stop redis`, notifications aparece `degradado` con indicadores dentro del plazo
     del dashboard.

  Resultado (2026-12-14): los seis puntos cumplen.
  - 1: los 11 contenedores quedan healthy.
  - 2: el panel muestra notifications con las cinco dependencias en `ok` y los indicadores en cero.
  - 3: la ruta responde 200 al admin, 403 al owner y 401 sin token.
  - 4: un registro deja un pendiente y, al entregarse, `enviadas_24h` 1 y la fila `email` (0, 1, 0). El
    mail de bienvenida llega a Mailpit.
  - 5: con Mailpit detenido y seis registros, `smtp` aparece `caido` ("circuito abierto"), la salud
    `degradado` y hay 6 pendientes. Al levantarlo, la cola se vacía en unos 70 s, así que el README dice
    "uno o dos minutos".
  - 6: con Redis detenido, la ruta responde `degradado` con indicadores en 4 s (la resolución DNS de
    Docker), dentro del plazo de 6 s. El panel la muestra `degradado` con sus 5 indicadores.
- [x] 5.3 Dar de baja el proyecto de verificación y quitar el worktree.
