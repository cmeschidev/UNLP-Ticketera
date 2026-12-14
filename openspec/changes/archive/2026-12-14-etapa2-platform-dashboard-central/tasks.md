# Tasks

## 1. Contrato compartido (`packages/ticketera-estadisticas`)

- [x] 1.1 Crear el paquete como miembro del workspace, con pyproject y Pydantic, y sumarlo a
  `known-first-party` de ruff.
- [x] 1.2 Modelos `EstadoServicio`, `Dependencia` e `Indicador` (`Numero` | `Tabla`, discriminados por
  `tipo`), y las constantes `RUTA`, `rol_lector()` y `roles_de_lectura()`. Tests:
  - un estado válido y su serialización;
  - una salud o un tipo de dependencia desconocidos;
  - un número nulo con nota;
  - una fila con celdas de menos o de más;
  - claves repetidas;
  - `calculado_en` sin zona horaria rechazado, y uno con zona normalizado a UTC.

## 2. Dashboard: dominio y aplicación

- [x] 2.1 Crear el esqueleto de `services/dashboard`, copiando el de los demás servicios:
  - pyproject, `rxconfig.py`, assets compartidos y logging con bitácora HTTP;
  - `/health` y `/health/ready` sin dependencias externas;
  - sin base, alembic ni Redis.
- [x] 2.2 `settings.py`: `DASHBOARD_SERVICIOS`, `DASHBOARD_MAILPIT_URL`, `DASHBOARD_TIMEOUT_SEGUNDOS` y
  `DASHBOARD_CACHE_SEGUNDOS`. Tests:
  - valores por defecto;
  - un sexto servicio por configuración;
  - un valor mal formado (`sales`, `=url`, nombre repetido, URL sin http) rechazado con el nombre de la
    variable;
  - timeouts no positivos.
- [x] 2.3 Dominio y caso de uso `ArmarPanel`: el resultado por servicio, con disponible, motivo, salud,
  dependencias, indicadores, motivo de los indicadores y momento, y el puerto `FuenteDeServicio`.
  Tests con fuentes falsas:
  - todos responden;
  - un servicio no disponible no afecta a los demás;
  - indicadores con 404 → "todavía no publica estadísticas";
  - mail caído.

## 3. Dashboard: infraestructura

- [x] 3.1 Cliente httpx de servicio: `/health/ready` y `/api/v1/estadisticas` con Bearer, validado con el
  contrato. Cubre timeout total por consulta, reintento único ante 401 con un token nuevo y `sin token de
  servicio` si falla `ServiceTokenProvider`. Tests con `httpx.MockTransport`:
  - 200 y 503 de salud;
  - timeout;
  - error de conexión;
  - 404, 403, 500 y JSON inválido de estadísticas;
  - 401 seguido de 200;
  - sin token.
- [x] 3.2 Chequeo de Mailpit (`/readyz`), con tests de ok, caído y deshabilitado por URL vacía.
- [x] 3.3 Caché en memoria por servicio con TTL, una sola tarea en vuelo y `refrescar`. Tests:
  - una segunda lectura dentro del plazo no consulta;
  - vencida, consulta;
  - `refrescar` consulta;
  - diez lecturas simultáneas con un servicio lento hacen una sola consulta;
  - los resultados de no disponible también se cachean.

## 4. Dashboard: presentación

- [x] 4.1 API `GET /api/v1/panel` con `require_roles("admin")` y el esquema `PanelOut`. Tests de
  integración con la app servida y los servicios falsos en el transporte:
  - panel completo;
  - un servicio lento que responde en poco más que el timeout;
  - formato inválido;
  - identity caída con `sin token de servicio`;
  - `refrescar=true`;
  - 401 sin sesión;
  - 403 para `event_owner` y `sales:admin`, sin consultar a los servicios.
- [x] 4.2 Página `/` con `resolve_page_session`: tarjetas por servicio, números, tablas, motivos, horas,
  refresco cada 30 s y botón "Refrescar", con el tema y el menú compartidos. Tests del State:
  - admin ve el panel;
  - otro rol ve "sin permiso";
  - un indicador nuevo (número y tabla) se muestra sin cambios;
  - el botón pide `refrescar`.

## 5. Platform

- [x] 5.1 `services/dashboard/Dockerfile` y `entrypoint.sh`, siguiendo los de los demás servicios.
- [x] 5.2 `docker-compose.yml`:
  - el servicio `dashboard`, con puertos 3007/8007, healthcheck, `depends_on` de identity sana y
    variables;
  - en identity, el cliente `dashboard` con los roles `<servicio>:stats_reader`;
  - en `x-ui`, la URL del dashboard en `:3007` y `TICKETERA_MENU_DASHBOARD=true`.
- [x] 5.3 `.env.example`: `DASHBOARD_UI_PORT`, `DASHBOARD_API_PORT`, `DASHBOARD_*`, el secreto del cliente
  de servicio, la URL del menú y la marca del menú.

## 6. Documentación

- [x] 6.1 `services/dashboard/README.md`: qué muestra, de dónde saca cada dato, los motivos de no
  disponible, la caché, la configuración y cómo sumar un servicio.
- [x] 6.2 `packages/ticketera-estadisticas/README.md`: el contrato, con un ejemplo de JSON, la ruta, los
  roles y cómo publicarlo desde un servicio (el ejemplo con `require_roles`).
- [x] 6.3 README raíz:
  - el árbol del monorepo;
  - la tabla de puertos;
  - un paso de verificación del dashboard: admin ve los cinco servicios y el mail, otro rol es
    rechazado, y con un servicio detenido aparece como no disponible.

## 7. Verificación

- [x] 7.1 `ruff check`, `ruff format --check`, los tests de `ticketera-estadisticas` y de `dashboard`, y
  `openspec validate --specs --strict`.
- [x] 7.2 Desde una copia limpia (worktree), con Docker en un proyecto aparte y puertos corridos:
  1. `docker compose up --build --wait` deja el dashboard sano;
  2. `admin@ticketera.local` ve en `:3007` los cinco servicios sanos con `postgres` y `redis`, y el mail
     en `ok`;
  3. el menú muestra "Dashboard" al admin;
  4. `GET /api/v1/panel` responde 403 a un owner;
  5. con `docker stop` de sales, sales aparece no disponible y los demás siguen;
  6. dos pedidos seguidos dentro de los 25 s no generan consultas nuevas en la bitácora de los servicios.
- [x] 7.3 Dar de baja el proyecto de verificación y quitar el worktree.
