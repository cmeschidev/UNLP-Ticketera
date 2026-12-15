# Tasks

## 1. identity — configuración e infraestructura

- [x] 1.1 `IdentitySettings`: agregar `login_intentos_por_ip` (30), `login_ventana_ip_segundos` (60),
  `login_fallos_por_email` (5) y `login_ventana_email_segundos` (900), leídos con `_int` de
  `LOGIN_INTENTOS_POR_IP`, `LOGIN_VENTANA_IP_SEGUNDOS`, `LOGIN_FALLOS_POR_EMAIL` y
  `LOGIN_VENTANA_EMAIL_SEGUNDOS` (design D1, D2).

  Tests unitarios en `tests/unit/test_settings_login.py`:
  - sin variables, los cuatro valores por defecto;
  - con valores definidos, se leen;
  - `0`, `-1` y `quince` dan `SettingsError` con el nombre de la variable.
- [x] 1.2 `Container`: pasar los cuatro valores a `RedisRateLimiter` (`ip_limit`, `ip_window_seconds`,
  `email_limit`, `email_window_seconds`).

  Test unitario: un container armado con settings no por defecto crea el limitador con esos valores.
- [x] 1.3 Tests de integración con Redis real en `tests/integration/test_redis.py`:
  - con `ip_limit=3`, el cuarto intento devuelve un `Retry-After` de 60 o menos;
  - con `ip_limit=100`, 150 intentos simultáneos (hilos) dejan pasar exactamente 100;
  - con `email_limit=2` y `email_window_seconds=300`, después de 2 fallos se limita con un
    `Retry-After` de 300 o menos.
- [x] 1.4 Test de API (`POST /api/v1/auth/login`) con un container configurado con
  `LOGIN_INTENTOS_POR_IP` alto: más de 30 logins correctos desde la misma IP responden 200. Con el
  valor por defecto, el 31 responde 429.

## 2. Configuración y documentación

- [x] 2.1 `docker-compose.yml`, servicio `identity`: las cuatro variables con defaults
  (`${LOGIN_INTENTOS_POR_IP:-30}`, etc.), con un comentario de que el stress test las sube en su
  entorno aparte. `.env.example`: las mismas, en la sección de identity.

  Verificar: `docker compose config -q` pasa y muestra los valores por defecto.
- [x] 2.2 `services/identity/README.md`: una sección corta "Límite de login" con la tabla de las cuatro
  variables, sus valores por defecto, que no se puede apagar y la advertencia de no subirlas en un
  entorno expuesto.

## 3. Verificación

- [x] 3.1 `uv run pytest` en `services/identity` (unitarios e integración), `uv run ruff check`,
  `uv run ruff format --check` y `openspec validate etapa2-identity-limite-login-configurable --strict`.
- [x] 3.2 Docker desde un clon limpio (worktree temporal), con otro nombre de proyecto (`-p`), volúmenes
  nuevos y los puertos corridos si el stack local está levantado. Nunca sobre los `ticketera_*`:
  - `docker compose up --build --wait` queda todo `healthy`;
  - con los valores por defecto, 31 logins seguidos de `cliente@ticketera.local` desde la máquina
    dan 429 en el 31;
  - con `LOGIN_INTENTOS_POR_IP=200` (recreando identity), 100 logins seguidos responden 200;
  - con `LOGIN_INTENTOS_POR_IP=0`, identity no arranca y su log nombra la variable.

  Al terminar, `down -v` y borrar el worktree.
- [x] 3.3 Mostrar el resultado al usuario y esperar su confirmación antes de commitear.

## Workflow follow-up

- Archivar el change, agregar la entrada en `docs/bitacora.md` y abrir el PR a `service/identity`.
