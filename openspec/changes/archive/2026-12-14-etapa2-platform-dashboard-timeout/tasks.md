# Tasks

## 1. Dashboard: configuración

- [x] 1.1 `settings.py`: `timeout_segundos` con valor por defecto 6 y `token_timeout_segundos`
  (`DASHBOARD_TOKEN_TIMEOUT_SEGUNDOS`, 10). Tests:
  - valores por defecto;
  - un valor explícito;
  - un valor no positivo o que no es número, rechazado nombrando la variable.

## 2. Dashboard: infraestructura

- [x] 2.1 `FuenteHttp`: pedir el token con `asyncio.wait_for(tokens.get_token(), token_timeout)` antes de
  consultar las estadísticas, y devolver `SIN_TOKEN` si vence el plazo o el token no está disponible.
  `container.py` le pasa el valor. Tests en `test_fuente_http.py`:
  - un token que tarda más que el timeout del servicio, pero menos que el suyo, deja los indicadores
    completos;
  - un token que no llega a tiempo da `sin token de servicio` y la salud se muestra igual;
  - las consultas simultáneas de seis servicios piden el token una sola vez;
  - un servicio que tarda 4 s con el timeout por defecto aparece disponible.
- [x] 2.2 Ajustar los tests existentes que suponían 3 s, por ejemplo el escenario del servicio lento.

## 3. Platform y documentación

- [x] 3.1 `docker-compose.yml` y `.env.example`: `DASHBOARD_TIMEOUT_SEGUNDOS=6` y
  `DASHBOARD_TOKEN_TIMEOUT_SEGUNDOS=10`.
- [x] 3.2 `services/dashboard/README.md`:
  - las dos variables;
  - el motivo `timeout`;
  - por qué 6 s: la resolución DNS de un contenedor detenido en Docker.
- [x] 3.3 README raíz, paso 26:
  - con sales detenido, el motivo puede ser `timeout` o "error de conexión";
  - con `docker compose stop redis`, los servicios aparecen `degradado` con `redis` en `caido`.

## 4. Verificación

- [x] 4.1 `ruff check`, `ruff format --check`, los tests del dashboard y `openspec validate --specs --strict`.
- [x] 4.2 Desde una copia limpia (worktree), con Docker en un proyecto aparte y puertos corridos:
  1. `docker compose up --build --wait` deja el dashboard sano;
  2. reiniciar el dashboard (sin token guardado), detener Redis y abrir el panel: los servicios aparecen
     disponibles con salud `degradado`, y los que publican estadísticas muestran sus indicadores o
     `sin token de servicio`, nunca `timeout`;
  3. con `docker compose stop sales`, sales aparece no disponible y los demás siguen.
- [x] 4.3 Dar de baja el proyecto de verificación y quitar el worktree.
