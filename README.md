<p align="center"><img src="assets/brand/logo.svg" alt="tiketeAR" width="480"></p>

# tiketeAR

Plataforma de venta de entradas para eventos (trabajo final de Tópicos II, UNLP, 2026; el
repositorio y los paquetes internos conservan el nombre de trabajo "Ticketera"). Los
requerimientos están en [`docs/requerimientos.pdf`](docs/requerimientos.pdf).

El sistema es un monorepo de microservicios en Python ([Reflex](https://reflex.dev) para la
interfaz y el backend), con PostgreSQL (un schema y un usuario por servicio) y Redis, y se
levanta completo con Docker.

Ver [Arquitectura de la Etapa II](docs/arquitectura.md) y el
[registro de validación de Recommendations](docs/validacion-recommendations-etapa2.md).

## Estructura del monorepo

```text
.
├── docker-compose.yml        # sistema completo: PostgreSQL, Redis, db-init y los servicios
├── .env.example              # variables configurables y sus valores por defecto
├── simulador.env.example     # entorno separado del simulador de carga (proyecto ticketera-sim)
├── pyproject.toml, uv.lock   # workspace uv (raíz virtual, sin código propio)
├── services/                 # un microservicio por carpeta
│   ├── identity/             # usuarios, sesiones y roles (interfaz :3001, API :8001)
│   ├── catalog/              # eventos, lugares y precios (interfaz :3002, API :8002)
│   ├── sales/                # reservas, compras y entradas (interfaz :3003, API :8003)
│   ├── payments/             # cobros y devoluciones (interfaz :3004, API :8004)
│   ├── notifications/        # avisos por email y SMS con plantillas (interfaz :3005, API :8005)
│   ├── recommendations/      # motor, preferencias y vistas (interfaz :3006, API :8006)
│   ├── simulador/            # simulador de carga con Locust (perfil simulador, interfaz :8089)
│   └── dashboard/            # estado del sistema, solo admin (interfaz :3007, API :8007)
├── assets/                   # logo, favicon y estilos comunes a todas las interfaces
├── packages/
│   ├── ticketera-assets/     # copia assets/ a la interfaz Reflex de cada servicio
│   ├── ticketera-auth/       # autenticación y autorización con los JWT de identity
│   ├── ticketera-dbtools/    # comando ticketera-db: usuario y schema por servicio
│   ├── ticketera-estadisticas/ # contrato del estado y las estadísticas que lee el dashboard
│   ├── ticketera-eventos-ar/ # dataset de espectáculos de Argentina y comando cargar-eventos
│   ├── ticketera-logging/    # logging estructurado y bitácora de solicitudes HTTP
│   └── ticketera-ui/         # logo, menú de usuario y navegación compartidos por las interfaces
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
docker compose build recommendations
docker compose build dashboard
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
| `recommendations` (interfaz propia) | 3006 | `RECOMMENDATIONS_UI_PORT` | `http://localhost:3006`; la UI de recomendaciones para compradores está en Catalog |
| `recommendations` (API) | 8006 | `RECOMMENDATIONS_API_PORT` | `http://localhost:8006/docs` (Swagger) |
| `dashboard` (interfaz) | 3007 | `DASHBOARD_UI_PORT` | `http://localhost:3007` (solo admin) |
| `dashboard` (API) | 8007 | `DASHBOARD_API_PORT` | `http://localhost:8007/docs` (Swagger) |
| `mailpit` (mail simulado) | 8025 | `MAILPIT_UI_PORT` | `http://localhost:8025` (bandeja de entrada) |
| `redisinsight` (inspector de Redis, opcional) | 5540, solo en localhost | `REDISINSIGHT_PORT` | `http://localhost:5540`; arranca solo con `--profile herramientas` (paso 24) |
| `simulador` (Locust, solo con el perfil `simulador`) | 8089, solo en `127.0.0.1` | `SIMULADOR_PORT` | `http://127.0.0.1:8089`; en su entorno separado, `http://127.0.0.1:18089` |

Cada microservicio tiene un número de orden N (`identity` = 1, `catalog` = 2, `sales` = 3,
`payments` = 4, `notifications` = 5, `recommendations` = 6, `dashboard` = 7) y usa el puerto `300N` para su interfaz Reflex y `800N` para su API (Swagger en
`http://localhost:800N/docs`).

### Usuarios demo

Solo para uso local (se cambian con las variables de `.env.example`):

| Rol | Email | Contraseña | Id |
|---|---|---|---|
| `admin` | `admin@ticketera.local` | `admin1234` | aleatorio |
| `event_owner` | `owner@ticketera.local` | `demo1234` | `00000000-0000-4000-8000-000000000101` |
| `customer` | `cliente@ticketera.local` | `demo1234` | `00000000-0000-4000-8000-000000000102` |

Los usuarios demo tienen ids fijos para que los eventos demo de catalog pertenezcan al organizador
demo. Una base creada antes de esos ids los conserva (identity lo avisa en el log
`usuario_demo_con_id_distinto`); para tenerlos, recrear los volúmenes con `docker compose down -v`.

Clientes de servicio (los microservicios que se llaman entre sí), también solo para uso local:

| Cliente | Secreto | Roles |
|---|---|---|
| `sales` | `dev-sales-secret-change-me` | `payments:client`, `catalog:reader` |
| `payments-simulador` | `dev-simulador-secret-change-me` | `payments:client` |
| `catalog` | `dev-catalog-secret-change-me` | `sales:inventario`, `identity:role_manager` (administra `event_owner`) |
| `notifications` | `dev-notifications-secret-change-me` | `identity:contact_reader` |
| `identity` | `dev-identity-secret-change-me` | `notifications:send` |

Si un puerto ya está en uso, crear un archivo `.env` en la raíz (por ejemplo copiando
`.env.example`) con el puerto nuevo, como `POSTGRES_PORT=5433`, y volver a levantar.

### Verificar

1. Estado de los contenedores:

   ```bash
   docker compose ps -a
   ```

   `db`, `redis`, `identity`, `catalog`, `sales`, `payments`, `notifications`, `dashboard` y `mailpit` aparecen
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
   1. Abrir `http://localhost:3001/cuenta`. Sin sesión, redirige a la pantalla de login.
   2. Ingresar con `admin@ticketera.local` / `admin1234`. Se abre "Mi cuenta" con los roles
      `admin` y un link a "Administrar usuarios". Los roles de negocio son excluyentes: el admin y el
      owner no tienen `customer`, y las compras se prueban con `cliente@ticketera.local`.
   3. "Cerrar sesión" lleva al catálogo, `http://localhost:3002/events`; abrir
      `http://localhost:3001/cuenta` redirige otra vez al login.
   4. "Registrate" crea una cuenta nueva de cliente, que después puede iniciar sesión.
   5. Adónde llega cada usuario cuando ingresa desde el catálogo: paso 20.

6. Promoción de un cliente a event owner:
   1. Con el admin, en "Administrar usuarios" (`http://localhost:3001/admin/usuarios`), presionar
      "Asignar rol" en la fila de `cliente@ticketera.local`, dejar "Toda la plataforma", elegir
      `event_owner` y presionar "Asignar".
   2. Cerrar sesión e ingresar con `cliente@ticketera.local` / `demo1234`: "Perfil", en el menú, muestra
      el rol `event_owner`: al recibirlo dejó de tener `customer`. Si después se le revoca, vuelve a ser
      cliente.
   3. El evento quedó publicado en Redis Streams:

      ```bash
      docker compose exec redis redis-cli XRANGE identity.usuario - +
      ```

      La salida incluye un mensaje con `event_type` `RolAsignado` y su `data` (`user_id`, `rol`,
      `asignado_por`).

7. API de identity: Swagger en `http://localhost:8001/docs`, y la clave pública con la que los
   demás servicios validan los tokens:

   ```bash
   curl http://localhost:8001/api/v1/auth/jwks
   ```

8. Sesión en los demás servicios: con el admin logueado, en el mismo navegador, abrir
   `http://localhost:8003/api/v1/sesion` (y `:8002`, `:8004` y `:8005`). Cada servicio valida la cookie
   con la clave pública de identity y responde `{"user_id":"...","roles":["admin"]}`. Sin
   sesión responde 401.

9. Catálogo público de eventos (`catalog`):
   1. Abrir `http://localhost:3002/events` en una ventana sin sesión (o en modo incógnito). Es la
      landing de tiketeAR: el buscador en el encabezado, el hero con las fotos de los próximos
      eventos, las filas "Este fin de semana" y "Esta semana" (solo si tienen eventos) y la grilla
      "Próximos eventos" con los boletos de los nueve eventos demo, todos posteriores al 20/12/2026.
      Cada boleto lleva la foto de su tipo y el talón con el color del tipo (concierto, jazz,
      teatro, electrónica, folk o danza). El ícono de persona lleva al login; si la tabla está
      vacía se ve "No hay eventos publicados por ahora.". No debe redirigir al login.
   2. Buscar "jazz" en el encabezado: la URL pasa a `/events?q=jazz` y la grilla "Resultados de la
      búsqueda" muestra "Festival de jazz" y "Jazz bajo las estrellas". Con las fechas 26/12 a 27/12
      aparecen solo los eventos de esos días. Una búsqueda sin coincidencias muestra "No encontramos eventos
      para “...”." y el link "Ver todos los eventos"; una fecha desde posterior a la hasta muestra el
      aviso del rango inválido. "Ver más eventos" carga la página siguiente de la grilla.
   3. La API pública responde sin cookie:

      ```bash
      curl -s "http://localhost:8002/api/v1/events?page=1&size=20"
      curl -s "http://localhost:8002/api/v1/events?q=teatro&desde=2026-12-21&hasta=2026-12-31"
      ```

      Devuelve `{"items":[...],"page":1,"size":20,"total":9}` con los eventos ordenados por
      `fecha_inicio` e `id`; cada uno trae `tipo`, `imagen_hero`, `imagen_tile`, `owner_id` (el id del
      organizador en identity) y `moneda` (siempre `ARS`). `q` busca en el
      nombre y el lugar sin distinguir mayúsculas, y `desde`/`hasta` filtran por fecha de inicio
      (inclusive); `desde` posterior a `hasta` responde 422. `GET /api/v1/events` es la ruta real;
      `/api/v1/eventos` no existe.
   4. Con un usuario logueado, recargar `/events`: el ícono se
      resalta y abre el menú; "Cerrar sesión" vuelve a `/events` como visitante. Si la página llega
      a ejecutar `on_load`, un token vencido o inválido, o identity caído, deja el encabezado de
      visitante y no hay redirect; el middleware global puede responder 401/503 antes de que Reflex
      hidrate (ver punto 5).
   5. **Riesgo conocido (decisión 8 del design):** si queda una cookie vencida en el navegador, el
      middleware global de logging/autenticación rechaza las peticiones de estado de Reflex con
      401/503 antes de que cargue la página; `/events` puede no hidratarse. Para verificar el
      catálogo, usar una sesión limpia o cerrar sesión/borrar la cookie. El middleware no se
      modifica en este change.

10. Gestión de eventos del organizador (`catalog`):
    1. Entrar con `owner@ticketera.local` / `demo1234` en `http://localhost:3001` y abrir
       `http://localhost:3002/owner/events` (también desde "Mis eventos" del menú de usuario): se ve
       "Mis eventos", el listado paginado de los eventos
       propios con su estado "Borrador" o "Publicado" y el botón "Nuevo evento". Los nueve eventos
       demo son de este usuario, así que el listado arranca con ellos, publicados.
    2. En `http://localhost:3002/owner/events/nuevo`, completar nombre, descripción, tipo de evento,
       lugar, dirección, fecha y hora de inicio e inicio de la venta, y guardar como borrador. El
       tipo se puede dejar vacío en el borrador, pero publicar sin tipo muestra "Elegí el tipo del
       evento antes de publicarlo". Ingresa a
       `http://localhost:3002/owner/events/<id>` con los campos ya cargados.
    3. En el detalle, "Publicar" pide confirmación y cambia el estado a "Publicado"; desde entonces
       el formulario queda en solo lectura. Los errores de permiso, de evento inexistente y de
       publicación inválida se muestran como avisos, con el campo correspondiente cuando aplica. El
       evento publicado aparece en `http://localhost:3002/events` y en la API pública.
    4. Con `admin@ticketera.local` / `admin1234`, `/owner/events` muestra "Sin permiso" (no hay
       panel ni listado global en `/admin/events`), pero `/owner/events/<id>` permite consultar,
       editar y publicar un evento ajeno sin modificar su `owner_id`.
    5. **Limitación:** los eventos creados desde esta interfaz no tienen sectores, así que
       `precio_desde` es `null`: se pueden ver, pero no vender hasta que exista el contrato de
       inventario. La interfaz llama directamente a los casos de uso de `catalog`, sin HTTP interno.

11. Token de servicio: un microservicio pide su token a identity con client credentials
   (ver [Clientes de servicio](services/identity/README.md#clientes-de-servicio)):

   ```bash
   curl -s -u sales:dev-sales-secret-change-me -d grant_type=client_credentials      http://localhost:8001/api/v1/oauth/token
   ```

   Responde `{"access_token":"...","token_type":"Bearer","expires_in":300}`. El token tiene
   `sub` `svc:sales`, los roles `payments:client` y `catalog:reader` y `token_use` `service`. Con un secreto incorrecto
   responde 401 con `{"error":"invalid_client"}`.

12. Pagos con el simulador (`payments`, gateways simulados de Mercado Pago y MODO):
    1. Con el admin logueado, abrir `http://localhost:3004/simulador`.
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

13. Inventario y disponibilidad (`sales`). Al arrancar, y después cada 60 s
    (`CATALOG_SYNC_INTERVALO_SEGUNDOS`), sales lee el listado público de catalog y sincroniza sus
    eventos demo. El owner de cada evento sale del listado (`owner_id`, el organizador en identity), y
    es el que recibe payments para liquidar. Mientras catalog no los publique, sales completa datos
    **provisorios**: el fin del evento (inicio + 3 h), la venta hasta el inicio y los asientos de los
    sectores numerados, generados desde la capacidad en filas de 10.
    1. Abrir `http://localhost:3003/eventos/e-1`, sin necesidad de iniciar sesión: muestra
       "Concierto de primavera" "A la venta", "Platea numerada" ($ 100,00) con el plano de 100
       asientos disponibles en las filas A a J y "Campo no numerado" ($ 50,00) con "200 disponibles
       de 200". `http://localhost:3003/eventos/no-existe` muestra "Evento no encontrado". La reserva
       se prueba en el paso 14.
    2. La misma disponibilidad por la API, pública y sin caché:

       ```bash
       curl -i http://localhost:8003/api/v1/events/e-1/availability
       ```

       Responde 200 con `Cache-Control: no-store`, `a_la_venta: true` y los dos sectores (`s-1` y
       `s-2`; los asientos de "Platea numerada" con su id, fila, número y estado). Un evento
       inexistente responde 404 `EVENT_NOT_FOUND`.
    3. "Sincronizá ya" de un evento (`PUT /api/v1/events/{id}/inventory`, solo con un token de
       servicio con el rol `sales:inventario`):

       ```bash
       curl -i -X PUT http://localhost:8003/api/v1/events/e-1/inventory    # 401 sin token
       TOKEN=$(curl -s -u catalog:dev-catalog-secret-change-me -d grant_type=client_credentials \
         http://localhost:8001/api/v1/oauth/token | sed 's/.*"access_token":"\([^"]*\)".*/\1/')
       curl -i -X PUT -H "Authorization: Bearer $TOKEN" \
         http://localhost:8003/api/v1/events/e-1/inventory
       ```

       Responde 200 con `"resultado":"sin_cambios"` (el ciclo ya lo sincronizó). Un evento que no
       está en el listado de catalog responde 404 `EVENT_NOT_FOUND`. Con catalog detenido
       (`docker compose stop catalog`) responde 503 `CATALOG_UNAVAILABLE` con `Retry-After`, y el
       ciclo periódico reintenta sin cambiar nada; `docker compose start catalog` lo vuelve a
       levantar.

14. Reservas (`sales`). Una reserva aparta, todo o nada, asientos numerados y entradas generales
    durante 10 minutos (`RESERVA_TTL_MINUTOS`), hasta 10 entradas por reserva.
    1. Ingresar en `http://localhost:3001/login` con `cliente@ticketera.local` / `demo1234` y abrir
       `http://localhost:3003/eventos/e-1`. Elegir los asientos A1 y A2 de "Platea numerada" (quedan
       marcados con ✓) y 2 entradas de "Campo no numerado" con "+": el resumen muestra "Total: $ 300,00 · 4
       de 10 entradas". "Reservar" crea la reserva y lleva a `/reservas/{id}`, con las entradas,
       el total, el estado "Pendiente de pago", la cuenta regresiva y "Pagar". Sin sesión,
       "Reservar" lleva al login y vuelve al evento.
    2. Volver a `http://localhost:3003/eventos/e-1`: A1 y A2 figuran "Reservado" y "Campo no
       numerado" informa "198 disponibles de 200". Lo mismo por la API:
       `curl -s http://localhost:8003/api/v1/events/e-1/availability`.
    3. Por la API, con un token de usuario y una `Idempotency-Key` (un UUID por intento):

       ```bash
       TOKEN=$(curl -s -H 'Content-Type: application/json' \
         -d '{"email":"cliente@ticketera.local","password":"demo1234"}' \
         http://localhost:8001/api/v1/auth/login | sed 's/.*"access_token":"\([^"]*\)".*/\1/')
       CLAVE=11111111-2222-4333-8444-555555555555
       # id de un asiento de "Platea numerada" (los asientos generados tienen ids UUID): el último, J10
       ASIENTO=$(curl -s http://localhost:8003/api/v1/events/e-1/availability \
         | sed 's/.*"asiento_evento_id":"\([^"]*\)".*/\1/')
       curl -i -X POST http://localhost:8003/api/v1/reservations \
         -H "Authorization: Bearer $TOKEN" -H "Idempotency-Key: $CLAVE" -H 'Content-Type: application/json' \
         -d "{\"evento_id\":\"e-1\",\"items\":[{\"sector_evento_id\":\"s-1\",\"asiento_evento_id\":\"$ASIENTO\"}]}"
       ```

       La primera vez responde 201 con la reserva (`"estado":"PENDIENTE"`, `"total":"100.00"`).
       Repetir el mismo comando responde 200 con la misma reserva. La misma clave pidiendo otro
       asiento responde 409 `IDEMPOTENCY_KEY_REUSED`. Otra clave pidiendo el mismo `$ASIENTO`
       responde 409 `SEATS_NOT_AVAILABLE`. Sin `Idempotency-Key` responde 400 y sin token, 401.
       `GET /api/v1/reservations/{id}` con el mismo token devuelve la reserva; con el de otro
       usuario responde 404.
    4. Vencimiento: una reserva vencida sigue apartando sus lugares hasta que la tarea de
       vencimiento la procesa (cada 5 s, `RESERVA_JOB_INTERVALO_SEGUNDOS`). Para verlo rápido,
       levantar con `RESERVA_TTL_MINUTOS=1 docker compose up -d sales` y reservar: al minuto la
       página de la reserva muestra "Vencida" y, a lo sumo 5 s después, los asientos vuelven a
       "Disponible". Después, `docker compose up -d sales` (sin la variable) vuelve a la vigencia
       normal de 10 minutos.

15. Compra completa (`sales` + `payments`). En la página de una reserva de
    `cliente@ticketera.local`, presionar "Pagar": sales crea la orden con una clave
    `Idempotency-Key` K2 y redirige al checkout de payments. Elegir "Mercado Pago (simulado)" y
    aprobarlo. Payments vuelve a `/compra/{orden_id}` de sales, que muestra "Compra confirmada",
    los tickets emitidos y el link "Mis entradas". También se puede entrar a
    `http://localhost:3003/mis-entradas`.

    El checkout se puede repetir por API con la misma clave; después del primer 201 la segunda
    llamada responde 200 con la misma orden:

    ```bash
    TOKEN=$(curl -s -H 'Content-Type: application/json' \
      -d '{"email":"cliente@ticketera.local","password":"demo1234"}' \
      http://localhost:8001/api/v1/auth/login | sed 's/.*"access_token":"\([^"]*\)".*/\1/')
    CLAVE=11111111-2222-4333-8444-555555555556
    curl -i -X POST http://localhost:8003/api/v1/reservations/7/checkout \
      -H "Authorization: Bearer $TOKEN" -H "Idempotency-Key: $CLAVE"
    ```

    Repetir el comando debe devolver 200. Con payments detenido:
    `docker compose stop payments`, el checkout vigente responde 503
    `PAYMENTS_UNAVAILABLE` con `Retry-After`; al revivirlo con
    `docker compose start payments`, el mismo checkout puede completar el intento.

    Con `RESERVA_TTL_MINUTOS=1`, iniciar un pago y no aprobarlo: al vencer el plazo la reserva
    queda `VENCIDA`, el asiento vuelve a `DISPONIBLE` y la orden vencida no ofrece "Pagar".

16. Detalle de una entrada (`sales`). Después de la compra del paso 15, en
    `http://localhost:3003/mis-entradas` (o en la compra) presionar "Ver la entrada": la página
    `http://localhost:3003/entradas` muestra el evento, el lugar, el estado, el precio y el código.
    El código no aparece en la URL; abrir `/entradas` directamente vuelve a "Mis entradas", y con
    otro usuario la entrada se ve como "Entrada no encontrada".

    Por API, el código va en el cuerpo de `POST /api/v1/tickets/consulta` (una consulta sin
    efectos), para que no quede en la URL ni en la bitácora de solicitudes:

    ```bash
    CODIGO=$(curl -s -H "Authorization: Bearer $TOKEN" http://localhost:8003/api/v1/tickets \
      | sed 's/^\[{"codigo_ticket":"\([^"]*\)".*/\1/')
    # 200 con el detalle
    curl -i -X POST http://localhost:8003/api/v1/tickets/consulta \
      -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
      -d "{\"codigo_ticket\": \"$CODIGO\"}"
    # 401 sin token
    curl -i -X POST http://localhost:8003/api/v1/tickets/consulta \
      -H 'Content-Type: application/json' -d "{\"codigo_ticket\": \"$CODIGO\"}"
    ```

    Un código inexistente o de otro usuario responde 404 `TICKET_NOT_FOUND`, igual en los dos
    casos.

    Un admin no puede reservar ni pagar: no tiene `customer`. Sí ve como historial las entradas que
    compró antes de ser admin:
    1. Con `admin@ticketera.local` / `admin1234`, elegir un asiento en
       `http://localhost:3003/eventos/e-1` y presionar "Reservar": la página muestra "Tu usuario no
       puede comprar entradas." Por API, reservar responde 403:

       ```bash
       TOKEN_ADMIN=$(curl -s -H 'Content-Type: application/json' \
         -d '{"email":"admin@ticketera.local","password":"admin1234"}' \
         http://localhost:8001/api/v1/auth/login | sed 's/.*"access_token":"\([^"]*\)".*/\1/')
       curl -i -X POST http://localhost:8003/api/v1/reservations \
         -H "Authorization: Bearer $TOKEN_ADMIN" -H "Idempotency-Key: 11111111-2222-4333-8444-555555555599" \
         -H 'Content-Type: application/json' -d '{"evento_id": "e-1", "items": []}'
       ```

    2. En `/mis-entradas`, el admin sin entradas ve "Todavía no tenés entradas" sin el link al
       catálogo.
    3. Con `cliente@ticketera.local`, que ya compró en el paso 15: con el admin, en
       `http://localhost:3001/admin/usuarios`, asignarle `admin` al cliente: deja de tener `customer`.
    4. Con el cliente, cerrar sesión y volver a entrar, para que el token nuevo tenga `admin`.
       `http://localhost:3003/mis-entradas` sigue mostrando sus entradas, `GET /api/v1/tickets` con
       su token responde 200, y reservar le muestra "Tu usuario no puede comprar entradas."
    5. El organizador tampoco compra: con `owner@ticketera.local` / `demo1234`, que tiene `event_owner`
       y `customer`, reservar en `http://localhost:3003/eventos/e-1` muestra "Tu usuario no puede
       comprar entradas." y no crea nada; por la API, `POST /api/v1/reservations` con su token responde 403.

    `docker compose down -v` deja todo como al principio.

17. Notificaciones por email y SMS (`notifications`, Mailpit y el gateway SMS simulado):
    1. Envío directo, el que usará identity para el link de completar el registro. Pedir el token de
       servicio del cliente `identity` y encolar un mail y un SMS de prueba:

       ```bash
       TOKEN=$(curl -s -u identity:dev-identity-secret-change-me -d grant_type=client_credentials          http://localhost:8001/api/v1/oauth/token | python -c "import json,sys; print(json.load(sys.stdin)['access_token'])")
       curl -s -X POST http://localhost:8005/api/v1/envios -H "Authorization: Bearer $TOKEN"          -H "Idempotency-Key: prueba-1" -H "Content-Type: application/json"          -d '{"plantilla": "completar-registro", "canal": "email", "destinatario": {"email": "ana@ejemplo.com"}, "parametros": {"link": "http://localhost:3001/completar-registro/abc", "nombre": "Ana"}}'
       curl -s -X POST http://localhost:8005/api/v1/envios -H "Authorization: Bearer $TOKEN"          -H "Idempotency-Key: prueba-2" -H "Content-Type: application/json"          -d '{"plantilla": "completar-registro", "canal": "sms", "destinatario": {"telefono": "+5492215550101"}, "parametros": {"link": "http://localhost:3001/completar-registro/abc"}}'
       ```

       Cada pedido responde 202 con `"estado": "pendiente"`. En un par de segundos el mail "Completá tu
       registro en tiketeAR", con el logo, aparece en `http://localhost:8025`, y el SMS en
       `http://localhost:3005/fake-sms`. Repetir un pedido con la misma `Idempotency-Key` devuelve el
       mismo `envio_id` sin mandar otro mensaje.
    2. Con el admin logueado, `http://localhost:3005/envios` lista los dos envíos como `enviada`, con
       su canal y el parámetro `link` como `[redactado]`: el link no queda en claro.
    3. Resiliencia: `docker compose stop mailpit`, encolar otro mail (responde 202 igual) y ver en
       `/envios` que queda `pendiente` con el error del SMTP y los intentos. `docker compose start
       mailpit`: en el próximo reintento pasa a `enviada`. En `/fake-sms`, marcar "Caído (503)" y
       guardar tiene el mismo efecto sobre los SMS, sin frenar los mails.
    4. Plantillas: `http://localhost:3005/plantillas` lista las doce del sistema: `completar-registro`,
       `cortesia-emitida`, `verificacion-email`, `compra-confirmada`, `recuperar-contrasena` y los avisos
       de identity (`bienvenida`, `contrasena-restablecida`, `solicitud-rol-nueva`, `solicitud-rol-aprobada`,
       `solicitud-rol-rechazada`, `rol-actualizado` y `cuenta-estado`). "Nueva plantilla" permite crear, por ejemplo, `recordatorio-evento` con la
       variable `evento` y una variante SMS `Mañana es {{ evento }}`, previsualizarla y guardarla en
       la versión 1. La vista previa de una variante email muestra el mail con el logo. Una variable no
       declarada se marca junto al campo y no se guarda. Lo mismo está en la API
       (`/api/v1/plantillas`, ver Swagger).
    5. Aviso por evento: sales publicará `sales.cortesia.emitida` en la Etapa III, y hasta entonces
       notifications no lee ese stream. Para probarlo, levantar notifications con
       `NOTIFICATIONS_CONSUMIR_ETAPA_III=true docker compose up -d notifications` y simular el evento
       con `docker compose exec redis redis-cli XADD sales.cortesia '*' event_id e-1 event_type
       sales.cortesia.emitida version 1 occurred_at 2026-11-22T12:00:00Z request_id "" data
       '{"entrada_id":"en-1","evento_id":"ev-1","evento_nombre":"Recital","inicio_evento":"2026-12-01T21:00:00-03:00","user_id":"u-prueba","owner_id":"u-owner"}'`.
       Aparece en `/envios` una sola vez aunque se repita el mismo `event_id`. Identity ya expone el
       contacto en `GET /api/v1/users/{id}/contact`, pero notificaciones todavía lo pide en la ruta
       vieja hasta `etapa2-notifications-avisos-identity`: identity responde 404 y la notificación
       termina `fallida` con `destinatario_inexistente`. Con identity detenido, en cambio, queda `pendiente` y se reintenta.
18. Menú de usuario (todas las interfaces, [mockup](docs/mockups/platform/menu-usuario.svg)). El header
    de cada servicio empieza con el logo, que lleva al catálogo, conserva sus elementos propios y
    termina con un ícono de persona:
    1. Sin sesión, en `http://localhost:3003/eventos/e-1`, el ícono lleva a la página de login de
       identity: ingresar con `cliente@ticketera.local` / `demo1234` vuelve a la misma página con el
       ícono resaltado.
    2. Con sesión, el menú muestra "Perfil" y "Cerrar sesión". Con `cliente@ticketera.local` /
       `demo1234` aparece además "Mis entradas". Con `admin@ticketera.local` / `admin1234`,
       "Servicios", con las entradas Usuarios, Catálogo, Pagos y Notificaciones, sin "Mis entradas". Con
       `owner@ticketera.local` / `demo1234`, el header de `http://localhost:3004/owner/saldo` muestra
       "Mi saldo".
    3. El menú se abre con Enter, se recorre con el teclado y se cierra con Escape o con un click
       afuera. Con identity detenido, `http://localhost:3002/events` se muestra con el menú como
       visitante.
    4. Las URLs de cada interfaz se cambian con `TICKETERA_<SERVICIO>_UI_URL`; "Dashboard"
       se activa con `TICKETERA_MENU_DASHBOARD` cuando exista esa página. "Mis eventos" depende de
       `TICKETERA_MENU_MIS_EVENTOS`, prendida en el compose.

19. Solicitudes de roles (`identity`). El servicio dueño de un rol pide que se apruebe; hasta que catalog
    tenga sus páginas, se prueba con su token de servicio:
    1. Obtener el id del cliente demo y el token de catalog, y pedir `event_owner`:

       ```bash
       ADMIN=$(curl -s -H 'Content-Type: application/json' http://localhost:8001/api/v1/auth/login \
         -d '{"email":"admin@ticketera.local","password":"admin1234"}' | sed 's/.*"access_token":"\([^"]*\)".*/\1/')
       ID=$(curl -s -H "Authorization: Bearer $ADMIN" 'http://localhost:8001/api/v1/users?email=cliente@' \
         | sed 's/.*"items":\[{"id":"\([^"]*\)".*/\1/')
       TOKEN=$(curl -s -u catalog:dev-catalog-secret-change-me -d grant_type=client_credentials \
         http://localhost:8001/api/v1/oauth/token | sed 's/.*"access_token":"\([^"]*\)".*/\1/')
       curl -i -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
         http://localhost:8001/api/v1/role-requests -d '{"user_id":"'$ID'","rol":"event_owner",
         "resumen":"Datos validados","link":"http://localhost:3002/events","referencia":"tramite-1"}'
       ```

       Responde 201; repetirlo, 200 con el mismo `id`; con `"rol":"payments:operador"`, 403.
    2. Como `admin@ticketera.local` / `admin1234`, `http://localhost:3001/admin/usuarios` muestra
       "Solicitudes de roles" con un 1 y `http://localhost:3001/admin/solicitudes`, la solicitud. Al
       aprobarla, el cliente tiene `event_owner` al renovar su sesión.
    3. catalog quita el rol en el momento: responde 200 con `"revocado":true` (repetirlo, `false`):

       ```bash
       curl -i -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
         http://localhost:8001/api/v1/role-revocations -d '{"user_id":"'$ID'","rol":"event_owner"}'
       ```

    4. Los eventos, sin el resumen ni el link:
       `docker compose exec redis redis-cli XRANGE identity.solicitud_rol - +`.

20. Navegación (todas las interfaces). La entrada a tiketeAR es `http://localhost:3002/events`:
    1. La `/` de cada interfaz, de `http://localhost:3001` a `http://localhost:3005`, lleva a la entrada,
       con sesión o sin ella. El logo de cualquier página, también.
    2. Desde la entrada, el ícono lleva al login y cada usuario llega a su página de inicio:
       `admin@ticketera.local` a la administración de usuarios, `cliente@ticketera.local` a "Mis
       entradas" y `owner@ticketera.local` a "Mis eventos" (`/owner/events`). Con
       `TICKETERA_MENU_MIS_EVENTOS=false`, el owner vuelve a la entrada y no ve "Mis eventos" en el menú.
    3. Desde otra página, por ejemplo `http://localhost:3003/eventos/e-1`, después de ingresar o de
       registrarse se vuelve a esa página.
    4. Con sesión, `http://localhost:3001/login` lleva a la página de inicio.

21. Carga del dataset de eventos ([`ticketera-eventos-ar`](packages/ticketera-eventos-ar/README.md)).
    Es opcional y se pide aparte, con el sistema levantado. Lo corre el contenedor `db-init`:

    ```bash
    docker compose run --rm db-init cargar-eventos --eventos 10 --corrida demo1
    ```

    Para cargar los 31 eventos del dataset, `--todos` en lugar de `--eventos 10`.

    1. El resumen informa 9 publicados y 1 borrador (5 % por defecto, redondeado), 0 fallidos y la ruta del
       registro. Los publicados aparecen en `http://localhost:3002/events`, en las próximas semanas.
    2. Repetir el mismo comando informa `salteados: 10` y no crea nada nuevo.
    3. En `packages/ticketera-eventos-ar`, `uv run pytest -k versionado` pasa: el SQLite versionado tiene
       el mismo contenido que el que se ensambla de las instantáneas.

22. Recuperación de contraseña (`identity`, con notificaciones y Mailpit). La plantilla
    `recuperar-contrasena` es del sistema: la carga la migración de notifications.
    1. En `http://localhost:3001/login`, "¿Olvidaste tu contraseña?" lleva a `/recuperar`. Con
       `cliente@ticketera.local` se ve "Si el email corresponde a una cuenta, te mandamos un link…", y en
       `http://localhost:8025` aparece el mail con el link. Con un email que no existe se ve el mismo
       mensaje y no llega nada.
    2. El link abre `/restablecer`: con dos contraseñas iguales de 8 caracteres o más, lleva al login con
       "Contraseña actualizada. Iniciá sesión.". La contraseña vieja ya no sirve, la sesión que estaba
       abierta en otro navegador se cierra al renovarse y el link no sirve una segunda vez.
    3. El evento sale por `identity.usuario` con solo el `user_id`:
       `docker compose exec redis redis-cli XRANGE identity.usuario - +` muestra `ContrasenaRestablecida`.
    4. Pedir otro link enseguida muestra el mismo mensaje, pero no llega un segundo mail en el minuto. Más
       de 10 pedidos por minuto desde la misma IP muestran "Demasiados pedidos".
    5. Con `docker compose stop notifications`, el pedido muestra el mismo mensaje y no deja un link
       vigente; al volver a levantarlo, se puede pedir de nuevo enseguida.
    6. Los servicios leen el contacto de un usuario con el cliente `notifications`:

       ```bash
       TOKEN=$(curl -s -u notifications:dev-notifications-secret-change-me -d grant_type=client_credentials \
         http://localhost:8001/api/v1/oauth/token | sed 's/.*"access_token":"\([^"]*\)".*/\1/')
       curl -s -H "Authorization: Bearer $TOKEN" 'http://localhost:8001/api/v1/users/contacts?role=admin'
       ```

       Responde la lista con `admin@ticketera.local`. `GET /api/v1/users/{id}/contact` devuelve el email
       y el nombre de una cuenta, y sin ese cliente responde 403.

23. Avisos de identity por email (`notifications`, con identity y Mailpit en `http://localhost:8025`):
    1. Registrarse en `http://localhost:3001/registro` con un email nuevo, por ejemplo
       `lucia@ejemplo.com`: llega "Te damos la bienvenida a tiketeAR" con un botón a
       `http://localhost:3002/events`. Los usuarios demo no recibieron bienvenida al arrancar.
    2. Pedir para Lucía el rol de organizador con el token de catalog, como en el paso 19.1 pero con su
       email en `?email=lucia@`. A `admin@ticketera.local` le llega "Nueva solicitud de rol: organizador
       de eventos", con el nombre y el email de Lucía y un botón a `http://localhost:3001/admin/solicitudes`.
    3. Aprobarla ahí como `admin@ticketera.local` / `admin1234`: a Lucía le llega un solo mail, "Te
       aprobaron el rol de organizador de eventos" (no otro de "Ahora tenés el rol…").
    4. Recuperar la contraseña de Lucía como en el paso 22: llega "Restablecé tu contraseña de tiketeAR"
       y, después de cambiarla, "Cambiaste tu contraseña de tiketeAR" con un botón al login.
    5. Como admin, en `http://localhost:3005/plantillas/bienvenida`, "Desactivar": un registro nuevo ya no
       recibe bienvenida y `/envios` no la muestra. "Activar" la vuelve a mandar en los registros
       siguientes. En `completar-registro` el botón está deshabilitado: la piden otros servicios.

24. Inspector de Redis (opcional, [RedisInsight](https://github.com/redis/RedisInsight)). Sirve para
    mirar los streams, la cola de notifications, los locks y la caché; también permite modificar y
    borrar claves del Redis que comparten todos los servicios, así que se usa solo para mirar:
    1. Levantarlo sobre el sistema que ya está corriendo:
       `docker compose --profile herramientas up -d --wait`. Queda `healthy` y solo escucha en
       `http://localhost:5540` (no desde otras máquinas de la red).
    2. Al abrirlo por primera vez pide aceptar los términos de su licencia (SSPL): cada persona los
       acepta en la pantalla. Después aparece la conexión `ticketera`, sin configurar nada.
    3. En `ticketera`, el stream `identity.usuario` muestra los `UsuarioRegistrado` y, en la pestaña de
       grupos de consumidores, el grupo `notifications`. `notifications:cola` es el aviso de encolado
       de notifications.
    4. `docker compose --profile herramientas stop redisinsight` lo detiene sin tocar el resto. El
       `docker compose down -v` de abajo también lo borra, con su configuración.

25. Simulador de carga (`simulador`, en su propio proyecto `ticketera-sim`, sin tocar este entorno; detalle
    en [services/simulador/README.md](services/simulador/README.md)):
    1. `docker compose --profile simulador config --services` lista `simulador`, y
       `docker compose config --services` no: sin el perfil, el simulador no se crea.
    2. Levantar el entorno separado, cargarle eventos y esperar un minuto (sales los copia de catalog cada
       60 s):

       ```bash
       cp simulador.env.example simulador.env
       docker compose -p ticketera-sim --env-file simulador.env up --build --wait
       docker compose -p ticketera-sim --env-file simulador.env run --rm db-init cargar-eventos --eventos 200
       ```

    3. Una corrida corta sin interfaz termina con código 0, informa en el log que "la corrida cumple los
       umbrales" y deja `resultados-simulador/prueba1.html` y los CSV:

       ```bash
       LOCUST_HEADLESS=true LOCUST_USERS=50 LOCUST_SPAWN_RATE=10 LOCUST_RUN_TIME=60s SIM_CORRIDA=prueba1 \
         docker compose -p ticketera-sim --env-file simulador.env --profile simulador run --rm simulador
       ```

    4. Con `docker compose -p ticketera-sim --env-file simulador.env --profile simulador up simulador`, la
       interfaz de Locust responde en `http://127.0.0.1:18089`.
    5. Sin `SIM_ENTORNO=simulador` (por ejemplo, `docker compose --profile simulador run --rm simulador` en
       este entorno), el simulador no arranca y explica cómo levantar el entorno separado.
    6. `docker compose -p ticketera-sim --env-file simulador.env --profile simulador down -v` borra el
       entorno del simulador y deja intactos los datos de este.

26. Dashboard de estado del sistema (solo admin):
    1. Como `admin@ticketera.local` / `admin1234`, el menú de usuario muestra "Dashboard", que lleva a
       `http://localhost:3007`. La página lista identity, catalog, sales, payments y notifications como
       disponibles, cada uno con `postgres` y `redis` en `ok`, recommendations disponible con `postgres`
       en `ok`, y el mail en `ok`.
       - Identity muestra sus indicadores: con los usuarios demo, 3 usuarios activos, 0 desactivados,
         la tabla por rol (`admin`, `customer` y `event_owner`, 1 cada uno), 0 solicitudes pendientes y
         0 eventos sin publicar.
       - Notifications muestra los envíos pendientes, el pendiente más antiguo (en minutos), los
         enviados y fallidos de las últimas 24 h y la tabla por canal (`email` y `sms`). Además suma las
         dependencias `smtp`, `sms` e `identity` en `ok`, según sus circuit breakers. Una compra o un
         registro suma un envío en `enviadas_24h` y en la fila `email`.
       - Los servicios que todavía no publican `GET /api/v1/estadisticas` dicen "todavía no publica
         estadísticas".
    2. Con `owner@ticketera.local` / `demo1234`, el menú no muestra "Dashboard" y
       `GET http://localhost:8007/api/v1/panel` con su token responde 403; sin token, 401.
    3. `docker compose stop sales` y "Refrescar": sales aparece no disponible (con `timeout` o "error de conexión") y
       los demás siguen disponibles. `docker compose start sales` lo devuelve en la próxima
       actualización (la página se actualiza sola cada 30 s).
    4. `docker compose stop redis` y "Refrescar": los servicios siguen disponibles, con salud `degradado`
       y `redis` en `caido` (tardan unos segundos, por la resolución DNS de Docker).
       `docker compose start redis` los devuelve a `ok`. Notifications informa `smtp`, `sms` e
       `identity` con "sin datos del circuito", porque el estado de los circuitos se guarda en Redis.
    5. `docker compose stop mailpit` y varios envíos (por ejemplo, registros): los pendientes de
       notifications crecen y, tras 5 fallas seguidas, `smtp` aparece `caido` ("circuito abierto") y la
       salud `degradado`. `docker compose start mailpit`: los pendientes salen en uno o dos minutos,
       cuando el circuito se vuelve a cerrar (30 s) y llega el reintento de cada envío.
    6. Mini dashboard de identity: en `http://localhost:3001/admin/usuarios`, el link "Estado del
       servicio" lleva a `/admin/estado`, con la misma tarjeta de identity que el panel. Si el admin le
       asigna a una cuenta el rol `identity:admin` (servicio `identity`, rol `admin`), esa cuenta ve la
       página sin acceso al panel central. "Refrescar" recalcula: un registro nuevo suma uno a los
       usuarios activos.
    7. Configuración y cómo sumar un servicio: [services/dashboard/README.md](services/dashboard/README.md).

### Detener y resetear

```bash
docker compose down      # detiene el sistema y conserva los datos
docker compose down -v   # detiene el sistema y borra todos los datos (PostgreSQL, Redis, la clave de firma y RedisInsight)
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

### Navegación y menú de usuario

El logo con link a la entrada, la `/` de cada interfaz, la URL de inicio por rol y el ícono de persona
del header (login, "Servicios" para administradores, "Mis eventos" o "Mis entradas", perfil y cierre de
sesión) son del paquete [`ticketera-ui`](packages/ticketera-ui/README.md). Cada servicio arma su propio
header, que empieza con `logo_inicio()` y termina con `menu_usuario()`.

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
