# Tasks

## 1. Platform: compose

- [x] 1.1 `docker-compose.yml`: el healthcheck de `recommendations` pasa a `curl -fsS http://localhost:8006/health/ready`.
- [x] 1.2 `docker-compose.yml` y `.env.example`: `recommendations=http://recommendations:8006` en
  `DASHBOARD_SERVICIOS`, y `recommendations:stats_reader` en `SERVICE_CLIENT_DASHBOARD_ROLES`.

## 2. Dashboard

- [x] 2.1 `settings.py`: `SERVICIOS_POR_DEFECTO` con recommendations. Tests:
  - los seis servicios por defecto, en orden;
  - el escenario de un servicio agregado por configuración sigue pasando.
- [x] 2.2 Test de `ArmarPanel` o de la API con seis servicios falsos, recommendations sin `redis` en
  su `ReadyOut` y con 404 en estadísticas: aparece disponible, con `postgres` y "todavía no publica
  estadísticas". Pedidos simultáneos lo consultan una sola vez.

## 3. Documentación

- [x] 3.1 `services/dashboard/README.md`: seis servicios por defecto, y una nota sobre los `.env` que fijan
  `SERVICE_CLIENT_DASHBOARD_ROLES`.
- [x] 3.2 README raíz, paso 26: seis servicios, recommendations con `postgres` y sin indicadores todavía.

## 4. Verificación

- [x] 4.1 `ruff check`, `ruff format --check`, los tests del dashboard y `openspec validate --specs --strict`.
- [x] 4.2 Desde una copia limpia (worktree), con Docker en un proyecto aparte y puertos corridos:
  1. `docker compose up --build --wait` termina con código 0 y todos los contenedores quedan `healthy`,
     también `recommendations`;
  2. el panel del admin muestra seis servicios, con `recommendations` disponible;
  3. con `docker compose stop recommendations`, aparece no disponible y los demás siguen.
- [x] 4.3 Dar de baja el proyecto de verificación y quitar el worktree.
