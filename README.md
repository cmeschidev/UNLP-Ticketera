<p align="center"><img src="assets/brand/logo.svg" alt="tiketeAR" width="480"></p>

# tiketeAR

Plataforma de venta de entradas para eventos (trabajo final de Tópicos II, UNLP, 2026; el
repositorio y los paquetes internos conservan el nombre de trabajo "Ticketera"). Los
requerimientos están en [`docs/requerimientos.pdf`](docs/requerimientos.pdf).

El sistema es un monorepo de microservicios en Python ([Reflex](https://reflex.dev) para la
interfaz y el backend), con PostgreSQL (un schema y un usuario por servicio) y Redis, y se
levanta completo con Docker.

## Estructura del monorepo

```text
.
├── docker-compose.yml        # sistema completo: PostgreSQL, Redis, db-init y los servicios
├── .env.example              # variables configurables y sus valores por defecto
├── pyproject.toml, uv.lock   # workspace uv (raíz virtual, sin código propio)
├── services/                 # un microservicio por carpeta
│   ├── identity/             # usuarios, sesiones y roles (interfaz :3001, API :8001)
│   ├── catalog/              # eventos, lugares y precios (interfaz :3002, API :8002)
│   ├── sales/                # reservas, compras y entradas (interfaz :3003, API :8003)
│   ├── payments/             # cobros y devoluciones (interfaz :3004, API :8004)
│   └── notifications/        # avisos por email (interfaz :3005, API :8005)
├── assets/                   # logo, favicon y estilos comunes a todas las interfaces
├── packages/
│   ├── ticketera-assets/     # copia assets/ a la interfaz Reflex de cada servicio
│   ├── ticketera-auth/       # autenticación y autorización con los JWT de identity
│   ├── ticketera-dbtools/    # comando ticketera-db: usuario y schema por servicio
│   └── ticketera-logging/    # logging estructurado y bitácora de solicitudes HTTP
├── docker/platform-tools/    # imagen del contenedor db-init
├── docs/                     # requerimientos, bitácora de documentación y mockups (docs/mockups/)
└── openspec/                 # specs y changes (flujo de trabajo en CONTRIBUTE.md)
```

## Cómo levantar y verificar

### Requisitos

Solo [Docker](https://docs.docker.com/get-docker/) con Docker Compose v2 (Docker Desktop en
Windows o macOS). No hace falta instalar Python, uv ni PostgreSQL.

### Levantar

Desde la raíz de un clon del repositorio, sin crear ni editar ningún archivo:

```bash
docker compose up --build --wait
```

El comando termina cuando PostgreSQL, Redis y todos los microservicios están `healthy` y el
contenedor `db-init` terminó de aprovisionar los servicios; falla si alguno no lo logra. La
primera vez descarga las imágenes y construye las de `db-init` y de cada microservicio, lo que
puede tardar varios minutos.

El build de cada microservicio compila su interfaz Reflex y para eso descarga los paquetes de
JavaScript de `registry.npmjs.org`. Si un antivirus o un proxy inspecciona el
tráfico HTTPS, el build puede fallar con errores de certificado (`UnknownIssuer`,
`certificate verify failed`): agregar esos dominios, y `pypi.org` y `files.pythonhosted.org`,
como excepciones del antivirus y volver a construir.

`--build` construye las imágenes de todos los microservicios a la vez. En una máquina con poca
memoria para Docker (por ejemplo, 8 GB en Docker Desktop con otras aplicaciones abiertas), la
máquina virtual de Docker puede reiniciarse y el build falla con
`rpc error: code = Unavailable desc = error reading from server: EOF`. En ese caso, construir
las imágenes de a una y después levantar el sistema sin `--build`:

```bash
docker compose build db-init
docker compose build identity
docker compose build catalog
docker compose build sales
docker compose build payments
docker compose build notifications
docker compose up --wait
```

### Puertos y URLs

| Contenedor | Puerto en la máquina | Variable para cambiarlo | Acceso |
|---|---|---|---|
| `db` (PostgreSQL 16) | 5432 | `POSTGRES_PORT` | `postgresql://postgres:postgres@localhost:5432/ticketera` |
| `redis` (Redis 7) | 6379 | `REDIS_PORT` | `redis://localhost:6379` |
| `db-init` | — | — | se ejecuta una vez y termina |
| `identity` (interfaz) | 3001 | `IDENTITY_UI_PORT` | `http://localhost:3001` |
| `identity` (API) | 8001 | `IDENTITY_API_PORT` | `http://localhost:8001/docs` (Swagger) |
| `catalog` (interfaz) | 3002 | `CATALOG_UI_PORT` | `http://localhost:3002` |
| `catalog` (API) | 8002 | `CATALOG_API_PORT` | `http://localhost:8002/docs` (Swagger) |
| `sales` (interfaz) | 3003 | `SALES_UI_PORT` | `http://localhost:3003` |
| `sales` (API) | 8003 | `SALES_API_PORT` | `http://localhost:8003/docs` (Swagger) |
| `payments` (interfaz) | 3004 | `PAYMENTS_UI_PORT` | `http://localhost:3004` |
| `payments` (API) | 8004 | `PAYMENTS_API_PORT` | `http://localhost:8004/docs` (Swagger) |
| `notifications` (interfaz) | 3005 | `NOTIFICATIONS_UI_PORT` | `http://localhost:3005` |
| `notifications` (API) | 8005 | `NOTIFICATIONS_API_PORT` | `http://localhost:8005/docs` (Swagger) |
| `mailpit` (mail simulado) | 8025 | `MAILPIT_UI_PORT` | `http://localhost:8025` (bandeja de entrada) |

Cada microservicio tiene un número de orden N (`identity` = 1, `catalog` = 2, `sales` = 3,
`payments` = 4, `notifications` = 5) y usa el puerto `300N` para su interfaz Reflex y `800N` para su API (Swagger en
`http://localhost:800N/docs`).

### Usuarios demo

Solo para uso local (se cambian con las variables de `.env.example`):

| Rol | Email | Contraseña |
|---|---|---|
| `admin` (y `customer`) | `admin@ticketera.local` | `admin1234` |
| `event_owner` (y `customer`) | `owner@ticketera.local` | `demo1234` |
| `customer` | `cliente@ticketera.local` | `demo1234` |

Clientes de servicio (los microservicios que se llaman entre sí), también solo para uso local:

| Cliente | Secreto | Roles |
|---|---|---|
| `sales` | `dev-sales-secret-change-me` | `payments:client` |
| `payments-simulador` | `dev-simulador-secret-change-me` | `payments:client` |
| `notifications` | `dev-notifications-secret-change-me` | `identity:contact_reader` |
| `identity` | `dev-identity-secret-change-me` | `notifications:send` |

Si un puerto ya está en uso, crear un archivo `.env` en la raíz (por ejemplo copiando
`.env.example`) con el puerto nuevo, como `POSTGRES_PORT=5433`, y volver a levantar.

### Verificar

1. Estado de los contenedores:

   ```bash
   docker compose ps -a
   ```

   `db`, `redis`, `identity`, `catalog`, `sales`, `payments`, `notifications` y `mailpit` aparecen
   como `Up ... (healthy)` y
   `db-init` como `Exited (0)`.

2. PostgreSQL acepta conexiones:

   ```bash
   docker compose exec db pg_isready -U postgres -d ticketera
   ```

   Responde `/var/run/postgresql:5432 - accepting connections`.

3. Redis responde:

   ```bash
   docker compose exec redis redis-cli ping
   ```

   Responde `PONG`.

4. Aprovisionamiento de los servicios. La variable `SERVICES` lista los servicios cuyo usuario
   y schema crea `db-init` (por defecto, `identity`, `catalog`, `sales`, `payments` y `notifications`):

   ```bash
   docker compose logs db-init
   docker compose exec db psql -U postgres -d ticketera -c "\dn"
   ```

   El log de `db-init` muestra `identity: creado` (o `identity: ya existía` en los arranques
   siguientes), y la lista de schemas incluye `identity` con dueño `identity`.

5. Login y logout en la interfaz de identity:
   1. Abrir `http://localhost:3001`. Sin sesión, redirige a la pantalla de login.
   2. Ingresar con `admin@ticketera.local` / `admin1234`. Se abre "Mi cuenta" con los roles
      `admin` y `customer` y un link a "Administrar usuarios".
   3. "Cerrar sesión" vuelve al login; abrir `http://localhost:3001/cuenta` redirige otra vez al
      login.
   4. "Registrate" crea una cuenta nueva de cliente, que después puede iniciar sesión.

6. Promoción de un cliente a event owner:
   1. Con el admin, en "Administrar usuarios" (`http://localhost:3001/admin/usuarios`), presionar
      "+ event_owner" en la fila de `cliente@ticketera.local`.
   2. Cerrar sesión e ingresar con `cliente@ticketera.local` / `demo1234`: "Mi cuenta" muestra los
      roles `customer` y `event_owner`.
   3. El evento quedó publicado en Redis Streams:

      ```bash
      docker compose exec redis redis-cli XRANGE identity:events:usuario - +
      ```

      La salida incluye un mensaje con `event_type` `RolAsignado` y su `data` (`user_id`, `rol`,
      `asignado_por`).

7. API de identity: Swagger en `http://localhost:8001/docs`, y la clave pública con la que los
   demás servicios validan los tokens:

   ```bash
   curl http://localhost:8001/api/v1/auth/jwks
   ```

8. Servicios en construcción (`sales` y la página inicial de `payments`): por ahora tienen la base común
   (healthchecks, Swagger, validación de la sesión e interfaz inicial).
   1. Con el admin logueado en `http://localhost:3001`, abrir `http://localhost:3003` y
      `http://localhost:3004`: cada página muestra el logo, el usuario y sus roles. Sin sesión,
      redirigen al login de identity.
   2. En el mismo navegador, abrir `http://localhost:8003/api/v1/sesion` (y `:8004`): cada
      servicio valida la cookie de sesión con la clave pública de identity y responde
      `{"user_id":"...","roles":["admin","customer"]}`. Sin sesión responde 401.

9. Catálogo público de eventos (`catalog`):
   1. Abrir `http://localhost:3002/events` en una ventana sin sesión (o en modo incógnito): se ve
      "Eventos", las etiquetas "Fecha", "Hora", "Lugar" y "Precio", las tres tarjetas demo y el
      encabezado "Ingresar"/"Registrarse" (o "No hay eventos publicados por ahora." si la tabla
      está vacía). No debe redirigir al login.
   2. La API pública responde sin cookie:

      ```bash
      curl -s "http://localhost:8002/api/v1/events?page=1&size=20"
      ```

      Devuelve `{"items":[...],"page":1,"size":20,"total":3}` con los eventos ordenados por
      `fecha_inicio` e `id`. `GET /api/v1/events` es la ruta real; `/api/v1/eventos` no existe.
   3. Con un usuario logueado en `http://localhost:3001`, recargar `/events`: el encabezado pasa a
      "Mi cuenta"/"Cerrar sesión"; "Cerrar sesión" vuelve al login de identity. Si la página llega
      a ejecutar `on_load`, un token vencido o inválido, o identity caído, deja el encabezado de
      visitante y no hay redirect; el middleware global puede responder 401/503 antes de que Reflex
      hidrate (ver punto 4).
   4. **Riesgo conocido (decisión 8 del design):** si queda una cookie vencida en el navegador, el
      middleware global de logging/autenticación rechaza las peticiones de estado de Reflex con
      401/503 antes de que cargue la página; `/events` puede no hidratarse. Para verificar el
      catálogo, usar una sesión limpia o cerrar sesión/borrar la cookie. El middleware no se
      modifica en este change.

10. Token de servicio: un microservicio pide su token a identity con client credentials
   (ver [Clientes de servicio](services/identity/README.md#clientes-de-servicio)):

   ```bash
   curl -s -u sales:dev-sales-secret-change-me -d grant_type=client_credentials      http://localhost:8001/api/v1/oauth/token
   ```

   Responde `{"access_token":"...","token_type":"Bearer","expires_in":300}`. El token tiene
   `sub` `svc:sales`, el rol `payments:client` y `token_use` `service`. Con un secreto incorrecto
   responde 401 con `{"error":"invalid_client"}`.

11. Pagos con el simulador (`payments`, gateways simulados de Mercado Pago y MODO):
    1. Con el admin logueado en `http://localhost:3001`, abrir `http://localhost:3004/simulador`.
       En "Orden simulada" elegir como owner a `owner@ticketera.local` (la lista viene de
       identity), dejar el monto en `15000.00` y presionar "Crear orden": la orden se crea por la
       API con el token de servicio de `payments-simulador`.
    2. "Ir al checkout" abre el checkout con el monto y los dos medios de pago. Elegir "Mercado Pago
       (simulado)" y en su página presionar "Aprobar": se vuelve a la página de resultado con
       "Pago aprobado". En el simulador, la línea de tiempo muestra el intento creado, el cobro
       iniciado, el webhook recibido, el cambio a `aprobado` y el evento publicado, y el panel de
       eventos muestra `payments.pago.aprobado` (lo que recibiría sales). El ledger muestra
       15000.00 cobrados, 13500.00 retenidos para el owner y 1500.00 de comisión.
    3. Rechazo y reintento: crear otra orden, elegir "MODO (simulado)" y presionar "Rechazar": el
       resultado ofrece "Elegir otro medio de pago" y el mismo intento se puede pagar con el otro
       gateway.
    4. Gateway caído: en "Fallas de los gateways" marcar "Caído" en Mercado Pago (simulado) y crear
       órdenes que lo elijan; tras 5 fallas su circuito pasa a `abierto` y el checkout lo muestra
       "No disponible por el momento". Desmarcarlo: a los 30 segundos vuelve a estar disponible.
    5. Webhook perdido: marcar "Perder webhooks" en MODO (simulado), pagar con MODO y aprobar: el
       intento queda en el gateway hasta que la conciliación (cada minuto, para cobros sin novedades
       hace más de 2 minutos) lo aprueba.
    6. "Forzar liberación" en la retención del evento pasa los 13500.00 a disponible, y "Generar
       liquidaciones" los liquida. Con `owner@ticketera.local` / `demo1234`, `http://localhost:3004/owner/saldo`
       muestra lo retenido, disponible y liquidado por evento.

    Los secretos de los webhooks y del cliente de servicio son solo de desarrollo. Sin
    `PAYMENTS_SIMULADOR=true`, `/simulador` responde como página inexistente.

11. Notificaciones por email (`notifications` y la bandeja simulada de Mailpit):
    1. Envío directo, el que usará identity para el link de completar el registro. Pedir el token de
       servicio del cliente `identity` y enviar un mail de prueba:

       ```bash
       TOKEN=$(curl -s -u identity:dev-identity-secret-change-me -d grant_type=client_credentials          http://localhost:8001/api/v1/oauth/token | python -c "import json,sys; print(json.load(sys.stdin)['access_token'])")
       curl -s -X POST http://localhost:8005/api/v1/envios -H "Authorization: Bearer $TOKEN"          -H "Idempotency-Key: prueba-1" -H "Content-Type: application/json"          -d '{"plantilla": "completar-registro", "destinatario": {"user_id": "u-prueba", "email": "ana@ejemplo.com"}, "parametros": {"link": "http://localhost:3001/completar-registro/abc"}}'
       ```

       Responde 201 con `"estado": "enviada"`, y el mail "Completá tu registro en tiketeAR" aparece en
       `http://localhost:8025`. Repetir el pedido con la misma `Idempotency-Key` devuelve el mismo
       `envio_id` sin mandar otro mail.
    2. Con el admin logueado, `http://localhost:3005/envios` lista el envío como `enviada`, con el
       parámetro `link` como `[redactado]`: el link no se guarda.
    3. Aviso por evento: sales publicará `sales.cortesia.emitida` en la Etapa II. Se puede simular
       con `docker compose exec redis redis-cli XADD sales.cortesia '*' event_id e-1 event_type
       sales.cortesia.emitida version 1 occurred_at 2026-11-22T12:00:00Z request_id "" data
       '{"entrada_id":"en-1","evento_id":"ev-1","evento_nombre":"Recital","inicio_evento":"2026-12-01T21:00:00-03:00","user_id":"u-prueba","owner_id":"u-owner"}'`.
       Aparece en `/envios` una sola vez aunque se repita el mismo `event_id`. Hasta que identity
       exponga el contacto de los usuarios (`GET /api/v1/usuarios/{id}/contacto`, en un change de
       identity), identity responde 404 y la notificación termina `fallida` con
       `destinatario_inexistente`. Con identity detenido, en cambio, queda `pendiente` y se reintenta.

### Detener y resetear

```bash
docker compose down      # detiene el sistema y conserva los datos
docker compose down -v   # detiene el sistema y borra todos los datos (PostgreSQL, Redis y la clave de firma)
```

Después de `docker compose down -v`, `docker compose up --build --wait` levanta el sistema como
en un clon limpio. Como se regenera la clave de firma de identity, las sesiones abiertas dejan
de valer y hay que volver a iniciar sesión.

## Desarrollo

Para desarrollar hace falta, además, [uv](https://docs.astral.sh/uv/). Todo el repositorio es un
único workspace uv con Python 3.12:

```bash
uv sync --all-packages          # instala todos los servicios y paquetes en .venv
uv sync --locked --all-packages # igual, pero falla si uv.lock está desactualizado
```

Para agregar un servicio o paquete, crear su carpeta con su `pyproject.toml` en `services/` o
`packages/`: uv lo detecta como miembro del workspace.

### Base de datos de un servicio: `ticketera-db`

Con la base levantada (`docker compose up -d --wait db`) y la URL de administrador de
`.env.example`:

```bash
export POSTGRES_ADMIN_URL=postgresql://postgres:postgres@localhost:5432/ticketera

uv run ticketera-db provision identity       # crea el usuario y el schema; imprime DATABASE_URL
uv run ticketera-db url identity             # imprime el DATABASE_URL sin modificar nada
uv run ticketera-db deprovision identity --yes  # borra el schema (con sus datos) y el usuario
```

Cada servicio tiene un usuario y un schema con su nombre, con permisos solo sobre ese schema,
y se conecta únicamente con su `DATABASE_URL`. La contraseña es `--password`, o la variable
`<SERVICIO>_DB_PASSWORD`, o el nombre del servicio (solo para uso local).

### Logging

Todos los servicios usan [`ticketera-logging`](packages/ticketera-logging/README.md) para el
logging estructurado y la bitácora de solicitudes HTTP.

### Autenticación

Todos los servicios validan los access tokens de `identity` y autorizan por roles con
[`ticketera-auth`](packages/ticketera-auth/README.md), configurado con las variables `AUTH_*`
de `.env.example`.

### Assets compartidos

El logo, el favicon y los estilos comunes de todas las interfaces están en
[`assets/`](assets/README.md). Cada servicio los copia a su `assets/shared/` con
[`ticketera-assets`](packages/ticketera-assets/README.md) (desde su `rxconfig.py`) y las páginas
los usan con rutas `/shared/...`. Se editan siempre en `assets/` de la raíz.

### Tests

Cada servicio y paquete corre sus tests desde su propia carpeta:

```bash
cd packages/ticketera-logging
uv run pytest                     # todos
uv run pytest -m "not integration"  # solo unitarios
uv run pytest -m integration      # solo integración (requiere Docker)
```

El flujo de trabajo (branches, OpenSpec, tests y entregas) está en
[`CONTRIBUTE.md`](CONTRIBUTE.md).
