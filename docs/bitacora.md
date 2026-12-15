# Bitácora de documentación

Registro de los changes archivados y de los cierres de etapa de la Ticketera. Hay una entrada
por change archivado y una por cierre de etapa, agregadas al final en orden cronológico (ver
[`CONTRIBUTE.md`](../CONTRIBUTE.md#bitácora-de-documentación)).

Formato de cada entrada:

```markdown
## AAAA-MM-DD — <change> (Etapa <N>)

**Resumen:** qué se hizo, en una o dos oraciones.

**Decisiones:**
- decisión tomada y por qué.

**Problemas:**
- problema encontrado y cómo se resolvió (o "Ninguno").
```

Para el cierre de una etapa, el título es `## AAAA-MM-DD — Cierre de la Etapa <N>` y el resumen
lista los changes incluidos y el tag `etapa-<N>`.

---

## 2026-11-04 — etapa1-platform-base (Etapa 1)

**Resumen:** se creó la base compartida del monorepo: workspace uv, `docker-compose.yml` con
PostgreSQL, Redis y `db-init`, los paquetes `ticketera-dbtools` y `ticketera-logging`, y la
documentación de uso y de contribución (`README.md`, `CONTRIBUTE.md` y esta bitácora).

**Decisiones:**
- `uv sync --all-packages` en lugar de `uv sync` en la spec `monorepo-workspace`, porque la raíz
  es virtual y hace falta esa opción para instalar todos los miembros del workspace.
- `redis` depende de `db-init` con `service_completed_successfully` hasta que exista el primer
  microservicio, que debe heredar esa dependencia. Efecto: si `db-init` falla, `redis` no arranca.
- La tarea 8.1 se dio por cerrada con una verificación parcial en la PC de desarrollo, y la
  prueba en una máquina con solo Docker queda para `etapa1-platform-ci`.

**Problemas:**
- `docker compose up --wait` devolvía error en 7 de 8 arranques aunque `db-init` terminara con 0,
  porque ningún servicio dependía de él. Se resolvió con la dependencia indicada arriba (8 de 8).
- AVG intercepta HTTPS y dentro del build `uv sync` fallaba con `UnknownIssuer`. Se resolvió en
  esa PC con excepciones para `pypi.org` y `files.pythonhosted.org`, sin cambios en el repositorio.
- La verificación de la tarea 8.1 corrió con las excepciones de AVG activas, con otro nombre de
  proyecto y otros puertos para conservar los volúmenes existentes, y con el `docker-compose.yml`
  corregido copiado sobre el clon, porque todavía no estaba commiteado.

## 2026-11-20 — etapa1-platform-auth (Etapa 1)

**Resumen:** se creó el paquete compartido `ticketera-auth`, que valida los access tokens RS256
de identity con su JWKS (caché en memoria), autoriza por roles con dependencias FastAPI y decide
la renovación de sesión en las páginas Reflex. También se extendió `ticketera-logging` para que
el mecanismo de autenticación pueda rechazar con 503 y el endpoint lea el resultado sin volver a
validar el token.

**Decisiones:**
- El token se valida una sola vez, en `RequestLogMiddleware`. El resultado queda en
  `scope["state"]["auth"]` y las dependencias lo leen con `get_auth_result`.
- Claves de identity: caché por proceso con single-flight (`asyncio.Lock`) y un intervalo
  mínimo entre consultas, que también hace de circuit breaker. Si identity no responde, se usan
  las claves vencidas; sin claves, los requests con token reciben 503 y los anónimos siguen
  funcionando.
- `JwtAuthenticator()` y `resolve_page_session` comparten por defecto el mismo caché de claves.
- La configuración llega a las dependencias con `get_auth_config()`, que es una dependencia
  FastAPI y se reemplaza en los tests con `dependency_overrides`.
- La cookie se parsea con un parser tolerante en lugar de `http.cookies.SimpleCookie`, como
  decía el design. `SimpleCookie` descarta todo el header si encuentra una cookie que no acepta,
  y en `localhost` llegan a cada puerto las cookies de las otras apps.
- La rama `feature/platform/etapa1-platform-auth` se creó desde
  `feature/platform/etapa1-platform-base`, porque `service/platform` todavía no tiene integrado
  ese change.

**Problemas:**
- La verificación con Docker (tarea 7.4) se hizo con una copia de los archivos del working tree,
  porque el change todavía no estaba commiteado, y con otro nombre de proyecto de compose para
  conservar los volúmenes existentes. `db` y `redis` quedaron `healthy` y `db-init` terminó con 0.

## 2026-11-20 — etapa1-identity-auth (Etapa 1)

**Resumen:** se creó el microservicio `identity` (Reflex 0.11.0, DDD por capas), que gestiona
las cuentas, las sesiones y los roles de toda la Ticketera. Incluye registro de clientes, login
por API y por formulario, access tokens RS256 y refresh tokens rotativos en cookies, logout,
límite de intentos de login, administración de usuarios y roles, la publicación de la clave
pública (JWKS) y de los eventos de usuario en Redis Streams con outbox transaccional. Tiene las
páginas `/login`, `/registro`, `/cuenta` y `/admin/usuarios` (mockups en `docs/mockups/identity/`),
su contenedor en el compose y el admin inicial y los usuarios demo cargados al arrancar.

**Decisiones:**
- Login y logout son formularios HTML nativos que hacen POST a la API, para que la respuesta
  pueda escribir las cookies `HttpOnly`. En Reflex hace falta `on_submit=None` explícito, porque
  sin él el formulario agrega `preventDefault` y no se envía.
- Renovación con rotación del refresh token, un período de gracia para las renovaciones
  concurrentes y detección de reuso (revoca toda la sesión), todo bajo `SELECT ... FOR UPDATE`.
- Escrituras condicionales con `INSERT ... ON CONFLICT DO NOTHING RETURNING` y
  `UPDATE ... WHERE`, para que los registros y las asignaciones de rol concurrentes generen un
  solo cambio y un solo evento. `rowcount` no sirve para los `INSERT`.
- El límite de intentos de login usa Redis y, si Redis no responde, deja pasar (fail-open). El
  cliente de Redis no reintenta y tiene timeouts de 0,5 s, para que ese caso sea inmediato.
- La clave de firma RSA se genera una sola vez (con un lock de archivo) y persiste en un volumen;
  su `kid` es el thumbprint RFC 7638.
- Las tablas se definen con `SQLModel` (`rx.Model` está deprecado en Reflex 0.11), y la
  migración inicial se generó con `reflex db makemigrations`.
- En producción Reflex 0.11 sirve interfaz y API en un mismo puerto. Para mantener `:3001` y
  `:8001`, el frontend se compila en el build (`reflex export --frontend-only`) y lo sirve granian;
  la API corre con `reflex run --backend-only`. bun queda fijado copiándolo de `oven/bun:1.4.4`.
- `db-init` aprovisiona `identity` por defecto (`SERVICES=identity`) y se quitó la dependencia
  provisoria `redis → db-init`.
- La rama `feature/identity/etapa1-identity-auth` se apiló sobre
  `feature/platform/etapa1-platform-auth`, porque `service/identity` todavía no tiene los
  paquetes compartidos de platform.

**Problemas:**
- El build de la imagen fallaba en `reflex export`: el antivirus de la PC de desarrollo (AVG)
  intercepta HTTPS y, dentro de los contenedores, no se podía verificar el certificado de
  `registry.npmjs.org`. Se resolvió con una excepción en el antivirus; es propio de esa PC.
- `email-validator` rechaza los dominios `.local` que usan las cuentas demo: se quitó `local` de
  su lista de dominios de uso especial.
- Con los reintentos por defecto de redis-py, un login con Redis caído tardaba más de 10 s; se
  resolvió con el cliente sin reintentos.
- La verificación desde un clon limpio (tarea 7.5) se hizo con una copia de los archivos del
  working tree, porque el change todavía no estaba commiteado, y con otro nombre de proyecto de
  compose. El flujo del README se verificó por HTTP y en el navegador.

## 2026-11-21 — etapa1-platform-assets (Etapa 1)

**Resumen:** se creó el directorio `assets/` en la raíz con la identidad visual común de todas
las interfaces (logo, favicon y una hoja de estilos con variables `--tk-*`), y el paquete
`ticketera-assets`, cuya función `sync_shared_assets` copia ese directorio al
`assets/shared/` de cada servicio Reflex, que lo sirve en `/shared/...`.

**Decisiones:**
- Copia en lugar de symlinks: los symlinks requieren permisos en Windows y Docker no los sigue
  fuera del contexto copiado. La copia queda ignorada en git, así que no se duplica nada
  versionado.
- La sincronización se llama desde el `rxconfig.py` de cada servicio, que Reflex importa en cada
  comando y proceso: no hay un paso extra que alguien pueda olvidar, ni en desarrollo ni en el
  build.
- Solo se escriben los archivos cuyo contenido cambió, de forma atómica (archivo temporal y
  `os.replace`), para no disparar recargas en bucle del servidor de desarrollo y para tolerar
  procesos que sincronizan a la vez.
- La raíz se busca subiendo hasta el directorio con `uv.lock` y `assets/` (el propio servicio
  también tiene un `assets/`), o se indica con `TICKETERA_SHARED_ASSETS_DIR`.
- La rama sale de `feature/platform/etapa1-platform-auth`, para que su PR contra
  `service/platform` no incluya el commit de identity.

**Problemas:**
- En Windows, `os.replace` falla con `PermissionError` si otro proceso tiene abierto el archivo
  destino (lo detectó el test de sincronizaciones simultáneas). Se resolvió con reintentos
  cortos y dando la copia por buena si otro proceso ya escribió el mismo contenido.

## 2026-11-21 — etapa1-platform-brand (Etapa 1)

**Resumen:** la marca visible pasa a ser **tiketeAR**. Los assets compartidos tienen ahora el
logo del equipo vectorizado (`assets/brand/logo.svg`, con fondo transparente), un favicon con
"AR" y una hoja de estilos de tema oscuro con los colores del logo. El README, `assets/README.md`
y los READMEs de los paquetes usan la marca nueva; los nombres internos (`ticketera-*`, la base
`ticketera`, el repositorio) no cambian.

**Decisiones:**
- El logo se vectorizó con `vtracer` (trazado por capas de color), comparando configuraciones
  renderizadas contra el original; se eligió la de 320 KB. Embeber el JPEG en un SVG no lo hacía
  vectorial y redibujar las ilustraciones no era viable.
- Para el fondo transparente se reemplazó la capa azul que cubre todo por la silueta del logo
  (los huecos de la capa blanca de fondo) y se eliminó el fondo blanco.
- El JPEG original queda en `docs/brand/`, fuera de los assets que se sincronizan y se sirven.
- La paleta sale del logo (celeste de "AR", azul del boleto, azul noche); las interfaces usan
  el tema oscuro de Radix con `accent_color="blue"` y `gray_color="slate"`.
- La adopción en cada interfaz va en su propia rama: identity en `etapa1-identity-brand`, y
  catalog, sales y payments en un commit de sus ramas base.

**Problemas:**
- Ninguno en el change. En la verificación, el build de las cuatro imágenes en paralelo siguió
  fallando por la memoria de la PC de desarrollo (ver `etapa1-payments-base`); se construyeron
  de a una.

## 2026-11-21 — etapa1-identity-brand (Etapa 1)

**Resumen:** la interfaz de identity adoptó los assets compartidos y la marca tiketeAR: el logo en
el encabezado, el favicon, la hoja de estilos común y el tema oscuro de Radix. Los títulos de las
páginas, Swagger y los mockups dicen "tiketeAR". La API y el flujo de las páginas no cambian.

**Decisiones:**
- identity sigue la misma convención de `ticketera-assets` que los servicios nuevos
  (dependencia, `rxconfig.py`, `.gitignore` y Dockerfile).
- `barra()` y `pagina()` usan las clases comunes (`tk-encabezado`, `tk-pagina`, `tk-link`) en
  lugar de colores fijos; los componentes de Radix toman el tema oscuro sin cambios en cada página.
- El Dockerfile deja de precompilar el bytecode, como los demás servicios (resuelve la pregunta
  abierta de `etapa1-catalog-base`).
- Change sin specs (`skip_specs`): el requisito de marca y tema está en
  `platform/shared-assets`.

**Problemas:**
- El test de registros concurrentes falló con `argon2.exceptions.HashingError: Memory allocation
  error` mientras el sistema de prueba seguía levantado: cada hash de Argon2id usa 64 MB y la PC
  se quedó sin memoria. Con el sistema detenido pasó, como todos los demás (255).

## 2026-11-21 — etapa1-catalog-base (Etapa 1)

**Resumen:** se creó la base del microservicio `catalog` (Catálogo de eventos, N = 2), con la interfaz en `:3002`
y la API en `:8002`. Tiene las capas DDD vacías con su responsabilidad documentada, `/health`,
`/health/ready`, Swagger y `GET /api/v1/sesion`, que valida el access token con el JWKS de
identity. La página `/` exige una sesión de identity y usa los assets compartidos. El servicio
tiene su schema con la migración inicial (`log_entry`), su Dockerfile y su contenedor en el
compose. Las reglas de negocio y los mockups llegan con los changes de dominio.

**Decisiones:**
- Misma estructura que identity (contenedor perezoso, frontend compilado en el build y servido
  por granian, backend con `reflex run --backend-only`), para que todos los servicios se lean
  igual. Se evaluó un paquete compartido de arranque y se postergó: el código repetido es corto.
- Un único `JwksKeyProvider` por proceso, compartido por la API y las páginas: un solo caché y
  un solo single-flight de consultas al JWKS.
- El contenedor no depende de identity para arrancar: el JWKS se consulta con el primer token y,
  si identity no responde, la API da 503 y la página muestra un aviso.
- Las URLs de identity que usa el navegador (logout y "Mi cuenta") entran como build args,
  porque quedan fijas en el frontend compilado.
- La imagen no precompila el bytecode (`UV_COMPILE_BYTECODE=0`); ver problemas.
- La rama sale de la de identity e incorpora `etapa1-platform-assets` con un merge, para que
  cada PR contenga commits que también llegan a su rama base.

**Problemas:**
- Con varias imágenes construyéndose a la vez, la VM de Docker Desktop se reiniciaba
  (`rpc error: ... EOF`) en la PC de desarrollo (8 GB para Docker, poca memoria libre en el
  host). Sacar la compilación de bytecode alcanzó para dos builds juntos, pero no para cuatro;
  construidas de a una, todas las imágenes andan.
- La verificación desde un clon limpio se hizo con una copia del working tree y otro nombre de
  proyecto de compose, construyendo las imágenes de a una. El flujo se verificó por HTTP y en el
  navegador.

## 2026-11-21 — etapa1-sales-base (Etapa 1)

**Resumen:** se creó la base del microservicio `sales` (Ventas, N = 3), con la interfaz en `:3003`
y la API en `:8003`. Tiene las capas DDD vacías con su responsabilidad documentada, `/health`,
`/health/ready`, Swagger y `GET /api/v1/sesion`, que valida el access token con el JWKS de
identity. La página `/` exige una sesión de identity y usa los assets compartidos. El servicio
tiene su schema con la migración inicial (`log_entry`), su Dockerfile y su contenedor en el
compose. Las reglas de negocio y los mockups llegan con los changes de dominio.

**Decisiones:**
- Misma estructura que identity (contenedor perezoso, frontend compilado en el build y servido
  por granian, backend con `reflex run --backend-only`), para que todos los servicios se lean
  igual. Se evaluó un paquete compartido de arranque y se postergó: el código repetido es corto.
- Un único `JwksKeyProvider` por proceso, compartido por la API y las páginas: un solo caché y
  un solo single-flight de consultas al JWKS.
- El contenedor no depende de identity para arrancar: el JWKS se consulta con el primer token y,
  si identity no responde, la API da 503 y la página muestra un aviso.
- Las URLs de identity que usa el navegador (logout y "Mi cuenta") entran como build args,
  porque quedan fijas en el frontend compilado.
- La imagen no precompila el bytecode (`UV_COMPILE_BYTECODE=0`); ver problemas.

**Problemas:**
- Con varias imágenes construyéndose a la vez, la VM de Docker Desktop se reiniciaba
  (`rpc error: ... EOF`) en la PC de desarrollo (8 GB para Docker, poca memoria libre en el
  host). Sacar la compilación de bytecode alcanzó para dos builds juntos, pero no para cuatro;
  construidas de a una, todas las imágenes andan.
- La verificación desde un clon limpio se hizo con una copia del working tree y otro nombre de
  proyecto de compose, construyendo las imágenes de a una. El flujo se verificó por HTTP y en el
  navegador.

## 2026-11-21 — etapa1-payments-base (Etapa 1)

**Resumen:** se creó la base del microservicio `payments` (Pagos, N = 4), con la interfaz en `:3004`
y la API en `:8004`. Tiene las capas DDD vacías con su responsabilidad documentada, `/health`,
`/health/ready`, Swagger y `GET /api/v1/sesion`, que valida el access token con el JWKS de
identity. La página `/` exige una sesión de identity y usa los assets compartidos. El servicio
tiene su schema con la migración inicial (`log_entry`), su Dockerfile y su contenedor en el
compose. Las reglas de negocio y los mockups llegan con los changes de dominio.

**Decisiones:**
- Misma estructura que identity (contenedor perezoso, frontend compilado en el build y servido
  por granian, backend con `reflex run --backend-only`), para que todos los servicios se lean
  igual. Se evaluó un paquete compartido de arranque y se postergó: el código repetido es corto.
- Un único `JwksKeyProvider` por proceso, compartido por la API y las páginas: un solo caché y
  un solo single-flight de consultas al JWKS.
- El contenedor no depende de identity para arrancar: el JWKS se consulta con el primer token y,
  si identity no responde, la API da 503 y la página muestra un aviso.
- Las URLs de identity que usa el navegador (logout y "Mi cuenta") entran como build args,
  porque quedan fijas en el frontend compilado.
- La imagen no precompila el bytecode (`UV_COMPILE_BYTECODE=0`); ver problemas.
- Como alternativa al build en paralelo, el README documenta construir las imágenes de a una y
  levantar con `docker compose up --wait`. Se descartó por ahora una imagen base común, porque
  los cuatro `reflex export` seguirían en paralelo.

**Problemas:**
- Con varias imágenes construyéndose a la vez, la VM de Docker Desktop se reiniciaba
  (`rpc error: ... EOF`) en la PC de desarrollo (8 GB para Docker, poca memoria libre en el
  host). Sacar la compilación de bytecode alcanzó para dos builds juntos, pero no para cuatro;
  construidas de a una, todas las imágenes andan.
- `COMPOSE_PARALLEL_LIMIT=1` no serializa el build: Compose 5.7 sigue construyendo en
  paralelo, con y sin bake.
- La verificación desde un clon limpio se hizo con una copia del working tree y otro nombre de
  proyecto de compose, construyendo las imágenes de a una. El flujo se verificó por HTTP y en el
  navegador.

## 2026-11-21 — etapa1-platform-background (Etapa 1)

**Resumen:** las páginas de todas las interfaces tienen como fondo el boleto ilustrado del logo
(sin las letras), repetido como papel tapiz y atenuado por el tema oscuro. Es un asset nuevo,
`assets/brand/fondo.svg`, aplicado por la clase común `tk-pagina`.

**Decisiones:**
- Se vectorizó solo la parte ilustrada del logo original con `vtracer` y se le quitó el fondo
  blanco, con el mismo método que el logo.
- Mosaico repetido (boleto girado con espacio alrededor) en lugar de una imagen única, que se
  deformaría o recortaría según la pantalla; una capa del color de fondo al 86 % lo atenúa para
  que no compita con el contenido, y queda fijo al hacer scroll.
- Se define una sola vez en `tk-pagina`: las cuatro interfaces lo toman sin cambios en su código.
- La ruta en el CSS es absoluta, porque Reflex incorpora la hoja a sus estilos globales.

**Problemas:**
- Ninguno.

## 2026-11-21 — etapa1-platform-dev-branch (Etapa 1)

**Resumen:** se agregó la rama de integración `dev`. El recorrido de un cambio pasa a ser
`feature/<servicio>/<change>` → `service/<servicio>` → `dev` → `main`, y a `main` solo entra
`dev`. Quedó documentado en `CONTRIBUTE.md` y en `openspec/config.yaml`, y el workflow
`flujo-de-ramas` (check `origen-del-pr`) rechaza los PR cuya rama de origen no corresponde a la
rama destino.

**Decisiones:**
- Un workflow propio controla el origen del PR, porque la protección de ramas de GitHub puede
  exigir PR pero no restringir desde qué rama viene.
- Los nombres de rama se leen de variables de entorno y nunca se interpolan en el script: se
  probó que una rama llamada `$(touch pwned)"; touch pwned2 #` no ejecuta nada.
- Las `service/*` nuevas salen de `dev`; las existentes no se recrean porque `dev` y `main`
  parten del mismo commit.
- Sin protección de ramas: el equipo decidió quedarse con el workflow y la regla documentada en
  lugar de activar GitHub Pro o hacer público el repositorio. Los pasos para activarla quedaron
  en `CONTRIBUTE.md`.

**Problemas:**
- Al configurar la protección con `gh`, la API respondió 403 ("Upgrade to GitHub Pro or make this
  repository public") tanto para rulesets como para la protección clásica: el repositorio es
  privado y la cuenta es gratuita. Por eso hoy GitHub no impide mergear un PR con el check en rojo
  ni pushear directo a `main`.

## 2026-11-22 — etapa1-identity-service-clients (Etapa 1)

**Resumen:** identity emite tokens para que los microservicios se identifiquen entre sí. Cada
servicio que llama a otro se declara como cliente de servicio por variables de entorno
(`SERVICE_CLIENTS`, `SERVICE_CLIENT_<ID>_SECRET`, `SERVICE_CLIENT_<ID>_ROLES`) y pide su token con
`POST /api/v1/oauth/token` (OAuth 2.0 client credentials). El token se firma con la misma clave
que los de usuario, dura 5 minutos, tiene `sub` `svc:<client_id>`, los roles del cliente y
`token_use` `service`, y no tiene refresh token. El compose declara los clientes `sales` y
`payments-simulador`.

**Decisiones:**
- Client credentials en lugar de una API key por servicio: el JWT se valida sin consultar a
  identity, vence en minutos y lleva los roles.
- Un cliente solo puede tener roles con prefijo de servicio (`payments:client`); un rol de negocio
  hace fallar el arranque. Sin claim `aud`: el prefijo del rol ya acota el servicio destino.
- Los clientes se sincronizan al arrancar con un advisory lock (réplicas simultáneas), se
  desactivan si salen de la configuración y solo se guarda el hash argon2 del secreto.
- Cliente inexistente, inactivo o secreto incorrecto responden igual (`invalid_client`) y
  verifican contra un hash ficticio para no revelar por tiempo si el cliente existe.
- Rate limit en Redis: 10 fallos por cliente e IP en 5 minutos y 30 pedidos por minuto por IP,
  fail-open como el login.

**Problemas:**
- El middleware compartido de la bitácora rechaza con 401 cualquier `Authorization` que no sea
  `Bearer`, así que HTTP Basic nunca llegaba al endpoint. Se resolvió en identity con un
  middleware que, solo en `/api/v1/oauth/token`, saca el header `Authorization: Basic` antes de la
  autenticación y lo deja en el estado del request. Los demás endpoints siguen rechazando Basic y
  el secreto no llega a los logs.

## 2026-11-22 — etapa1-platform-service-tokens (Etapa 1)

**Resumen:** `ticketera-auth` distingue los tokens de usuario de los de servicio (claim
`token_use`) y resuelve lo común a todos los servicios para usarlos. Del lado entrante, los
endpoints y páginas de usuario rechazan los tokens de servicio, y hay dependencias para endpoints
exclusivos de servicios (`require_service`) o mixtos (`require_roles(..., servicios=True)`). Del
lado saliente, `ServiceTokenProvider` obtiene y cachea el token de identity y `ServiceAuth` lo
adjunta a los requests de httpx. Se agregan helpers de prueba (`issue_service_token`,
`fake_token_endpoint`).

**Decisiones:**
- Las dependencias existentes rechazan servicios por defecto (403): un endpoint nuevo queda
  cerrado a servicios salvo que lo declare. 403 y no 401, para que el cliente no renueve y
  reintente.
- El tipo se resuelve en `TokenValidator`, así el rechazo de un token de servicio en la cookie
  cubre a la vez la API, la bitácora y las páginas.
- Caché del token por proceso, renovado al 80% de `expires_in` contado desde la recepción (no
  depende del reloj de identity), con un solo pedido concurrente y 5 segundos de espera tras una
  falla.
- Ante un 401 del destino se reintenta una sola vez: es seguro porque el destino rechaza el token
  antes de ejecutar el endpoint.
- Credenciales por HTTP Basic, como recomienda RFC 6749, para que el secreto no vaya en el cuerpo.

**Problemas:**
- El timeout de httpx es por fase (conexión, lectura) y los transportes simulados no lo aplican,
  así que un identity lento podía demorar el pedido más que el timeout configurado. Se acotó el
  tiempo total con `asyncio.wait_for`.
- `httpx` ya era dependencia del paquete (lo usaba el JWKS), así que la tarea de agregarlo se
  redujo a verificar el lock.

## 2026-11-22 — etapa1-payments-core (Etapa 1)

**Resumen:** payments cobra las órdenes de sales a través de gateways de pago. sales crea un
intento de pago por la API con su token de servicio y redirige al cliente al checkout de payments,
que vuelve a sales al terminar. payments avisa el resultado con los eventos
`payments.pago.aprobado` y `payments.pago.vencido` (outbox transaccional). Los gateways son
simulados ("Mercado Pago (simulado)" y "MODO (simulado)") y recorren el flujo real: página de pago,
webhook firmado, consulta de estado y fallas inyectables. Un ledger de doble entrada separa la
comisión de tiketeAR de lo que le corresponde al owner, retiene el dinero de cada evento hasta su
fin + N días, lo libera y lo liquida. El simulador (`/simulador`, admin) permite probar y mostrar
todo el flujo sin sales.

**Decisiones:**
- La ticketera cobra todo y liquida después a los owners (en lugar de dividir el pago en el
  gateway), con un ledger de doble entrada inmutable; la base exige el balance y rechaza
  modificaciones con triggers.
- El webhook es solo un aviso: se verifica la firma y se consulta el estado real al gateway. Una
  conciliación periódica cubre los webhooks perdidos.
- Resiliencia con librerías existentes: timeouts de `httpx`, reintentos de `tenacity` solo en
  operaciones idempotentes (crear un cobro reusa su clave de idempotencia) y un circuit breaker de
  `pybreaker` por gateway con estado en Redis. Los adaptadores son sincrónicos porque `pybreaker`
  envuelve llamadas sincrónicas.
- Un pago rechazado deja el intento `pendiente` para reintentar con otro medio; `aprobado` y
  `vencido` son finales y excluyentes. Un pago aprobado después del vencimiento queda registrado
  para devolverlo (Etapa III).
- La fecha de fin del evento llega como snapshot desde sales; los eventos de catalog quedan
  definidos en `etapa1-catalog-contrato-eventos`.
- Bloqueo pesimista en las transiciones del intento (webhook, conciliación y vencimiento compiten
  por él), con la llamada al gateway fuera del bloqueo.

**Problemas:**
- La interfaz de Reflex se compila en el build de la imagen, así que `/simulador` no podía
  registrarse según una variable de arranque: la ruta existe siempre y sin
  `PAYMENTS_SIMULADOR=true` muestra "Página no encontrada".
- Reflex crea variables de estado con los nombres de los parámetros de las rutas dinámicas y los
  mezcla con los de query: las páginas toman los ids de la URL y sus variables tienen otros nombres.
- El almacenamiento en Redis de `pybreaker` necesita un cliente que devuelva bytes y su constructor
  falla si Redis no responde: se usa un cliente propio y, sin Redis, un breaker en memoria.
- `httpx` no tiene un transporte ASGI sincrónico, así que los tests de integración levantan la app
  real con uvicorn en un hilo para que los adaptadores y los webhooks usen HTTP de verdad.

## 2026-11-22 — etapa1-sales-reservas (Etapa 1)

**Resumen:** sales permite a un cliente (`customer`) reservar por 10 minutos asientos numerados y
entradas generales de un evento, todo o nada y sin sobreventa, por la API
(`POST /api/v1/reservations` con `Idempotency-Key` y `GET /api/v1/reservations/{id}`) y desde la
página del evento, que ahora permite seleccionar lugares y lleva a `/reservas/{id}` con la cuenta
regresiva. Una tarea periódica vence las reservas y libera el inventario. Cada intento queda en
`intento_reserva` y los eventos `ReservaCreada` / `ReservaVencida` se registran en el outbox (se
publican en la Etapa III). El checkout con payments, las órdenes y los tickets son el próximo
change de sales.

**Decisiones:**
- Bloqueo pesimista con un orden global de locks (reserva → evento → asientos → sectores):
  `SELECT ... FOR UPDATE` de los asientos y `UPDATE` condicional del cupo general, con los `CHECK`
  de la base como garantía final. El evento se bloquea `FOR SHARE`, así una reserva nunca se
  confirma sobre un evento que se está cancelando.
- Locks cortos en Redis, tomados antes de abrir la transacción: un asiento tomado falla rápido
  (409); un sector general espera hasta 1 s y, si se agota la espera, sigue sin el lock y decide
  PostgreSQL (la espera nunca es un error). Si Redis no responde, se reserva solo con la base. El
  único 503 es `RESERVATION_BUSY`, por `lock_timeout` o deadlock de PostgreSQL.
- Idempotencia: advisory lock por usuario y clave, `UNIQUE(usuario_id, clave_idempotencia)` y hash
  canónico de la solicitud; el token del lock de Redis se deriva de la clave para que un reintento
  simultáneo no se rechace a sí mismo. Un rechazo no consume la clave.
- Solo el job (cada 60 s) libera el inventario vencido: hasta entonces los lugares siguen
  apartados. Consultar la reserva la muestra "Vencida" desde `vence_en`, sin escribir.
- Un evento existente que no está a la venta responde 409 `EVENT_NOT_ON_SALE` (no 404); una
  reserva ajena responde 404, igual que una inexistente. Máximo de 10 entradas por reserva (y por
  compra), sin límite por usuario. Las reglas entre tablas se validan en el caso de uso: no se usan
  triggers. Estas decisiones también quedaron en `docs/sales/modelo-de-datos.md`.

**Problemas:**
- La rama se apiló sobre `feature/sales/etapa1-sales-inventario` porque el inventario todavía no
  estaba en `service/sales`; el PR se abre después de mergear el de inventario.
- La FK nueva de `inventario_asiento.reserva_id` rompió dos tests de inventario que usaban un
  `reserva_id` inventado; ahora crean una reserva real.
- En la verificación con `RESERVA_TTL_MINUTOS=1` quedó ese valor activo y una reserva de prueba
  duró un minuto; el README aclara cómo volver a los 10 minutos.

## 2026-11-22 — etapa1-sales-checkout (Etapa I)

**Resumen:** se completó el flujo de compra de entradas en `sales`: checkout idempotente de una
reserva con payments, una orden por reserva, aplicación única de pagos aprobados o vencidos,
emisión de tickets, consultas de órdenes y entradas, páginas de compra y "Mis entradas", variables
de compose y documentación del recorrido completo.

**Decisiones:**
- D1: el checkout usa transacción A para crear o recuperar la orden, payments fuera de toda
  transacción y transacción B para vincular el intento condicionado a `PENDIENTE` sin intento.
- D3: el resultado final se aplica bajo locks de reserva y orden; una orden ya pagada o vencida
  no confirma ni emite tickets otra vez.
- D5: las reservas `PROCESANDO_PAGO` no las vence el job de reservas; las resuelve payments o
  una orden sin intento al llegar `vence_en`.
- D6: se agregaron las tablas `orden` y `ticket` en el schema `sales`, con unicidad por reserva,
  clave de usuario, intento y código, además del índice único parcial de asiento vendido.
- D7: la lectura de compras expone solo datos públicos de tickets y nunca el id interno.
- Payments se consulta desde la página de regreso y desde una tarea periódica; el estado de la
  URL no se considera prueba de aprobación.

**Problemas:**
- Las páginas nuevas necesitan el mismo patrón de sesión y caché nulo que las páginas de
  reservas existentes, para no consultar payments ni revelar compras ajenas.
- El test viejo de la página de reserva esperaba el texto deshabilitado anterior; se actualizó
  para comprobar el botón "Pagar" habilitado.

## 2026-11-22 — etapa1-platform-lint (Etapa 1)

**Resumen:** el monorepo tiene un linter y formateador único, ruff. Su configuración está en el
`pyproject.toml` raíz y vale para todos los servicios y paquetes. Ruff está en un grupo `lint` de
`uv.lock`, que `uv sync` instala, y no entra en las imágenes Docker. Todo el código existente quedó
formateado y sin hallazgos, sin cambios de comportamiento. El workflow `lint` (check `ruff`)
verifica lint y formato en cada PR contra `main`, `dev` y `service/*`. Spec nueva:
`platform/code-quality`.

**Decisiones:**
- Línea de 120, el estilo que ya tenía el código. Con 100 se reformateaban 174 archivos en vez de
  90. `E501` queda ignorada porque el formateador mantiene el código en 120, y lo que sobra son
  strings y comentarios.
- Reglas `F`, `E`, `W`, `I`, `UP`, `B`, `SIM`, `BLE` y `PGH004`. Los `Depends`/`Query` de FastAPI y
  las fábricas `require_roles`/`require_service` de ticketera-auth no cuentan como `B008`.
- Las excepciones van en la línea afectada, con el código de la regla y el motivo. Los health
  checks, el relay del outbox y las tareas periódicas mantienen `except Exception` porque capturar
  todo es parte de su contrato.
- Tres commits: reformateo automático (en `.git-blame-ignore-revs`), correcciones manuales, y CI
  con documentación.
- En la CI se instala solo el grupo `lint`, así que el check tarda unos 10 segundos. Las acciones
  están fijadas por SHA y el workflow tiene permisos de solo lectura.

**Problemas:**
- Ruff 0.17 formatea también los bloques de código Python de los Markdown y había reformateado un
  `design.md` de un change archivado. `openspec/` quedó excluido.
- Si fallaba `ruff check`, el paso de formato no corría y el PR no informaba los archivos sin
  formatear. Se descubrió en la prueba con un PR descartable y se corrigió con
  `if: ${{ !cancelled() }}`.
- La protección de ramas no está disponible en el plan actual del repositorio. El check `ruff`,
  como `origen-del-pr`, marca el PR en rojo pero no bloquea el merge hasta que haya protección.

## 2026-11-22 — etapa1-notifications-service (Etapa 1)

**Resumen:** nuevo microservicio `notifications` (N = 5, interfaz `:3005`, API `:8005`), el único que se
comunica con las personas. Consume los eventos de dominio de Redis Streams con el grupo
`notifications`, genera una sola notificación por `event_id` y la entrega por email con plantillas en
español. Primera regla: `sales.cortesia.emitida` v1, que avisa al invitado que tiene una cortesía. Para
los mensajes con secretos (el link de un solo uso para completar el registro), identity pide un envío
directo con `POST /api/v1/envios`, que es idempotente y no guarda el secreto. En local, los mails llegan
a Mailpit (`:8025`). El admin consulta los envíos en `/api/v1/envios` y en la página `/envios`. Specs
nuevas: `notifications/service-base`, `notifications/event-notifications`, `notifications/direct-send`
y `notifications/delivery`.

**Decisiones:**
- Se adelanta a la Etapa I como alcance adicional (no figura en el enunciado), para que los usuarios
  provisionales y las cortesías encuentren el servicio listo. Los productores reales (sales e identity)
  se conectan en sus propios changes; acá se definen sus contratos y se prueban con fakes.
- Los productores no conocen a notifications: este decide qué notificar a partir de los eventos. La
  excepción son los mensajes con secretos, que identity pide por llamada sincrónica para que el token
  no quede en el outbox ni en Redis.
- En el envío directo, identity manda el email en el pedido (volver a pedírselo sería circular). Se
  envía en el momento y, si el servidor de mail falla, responde 503 sin reintentos propios.
- Una notificación por evento con `UNIQUE (event_id, plantilla)` y el `XACK` después de registrar.
  Entrega con `FOR UPDATE SKIP LOCKED`, backoff exponencial y estado `fallida` después de N intentos.
  Envío directo idempotente con `INSERT ... ON CONFLICT` y `FOR UPDATE` de la clave.
- El email del destinatario se pide a identity por `user_id` al entregar (el vigente, sin guardarlo).
  El token de servicio, que es asincrónico en `ticketera-auth`, se obtiene en un loop propio en un hilo.
- Mailpit (`axllent/mailpit:v1.33.1`) como servidor simulado, con el mismo criterio que los gateways
  de payments.

**Problemas:**
- identity no arrancaba: sus roles solo admiten minúsculas, dígitos y `_`, así que
  `identity:contact-reader` pasó a `identity:contact_reader`.
- El cliente de Redis copiado de sales no aceptaba `decode_responses`, que necesita el breaker de
  `pybreaker`. Los tests inyectaban los adaptadores y no lo detectaron; se sumó un test que arma el
  contenedor real.
- Hasta que identity tenga `GET /api/v1/usuarios/{id}/contacto`, responde 404 y un evento de cortesía
  termina `fallida` con `destinatario_inexistente`. El envío directo funciona de punta a punta.
- Al recrear `ticketera-clean`, `db-init` falló una vez porque no resolvió el host `db` (DNS
  transitorio de Docker); al reintentar anduvo.

## 2026-11-23 — etapa1-sales-tickets (Etapa I)

**Resumen:** se agregó el detalle de una entrada en `sales`: `POST /api/v1/tickets/consulta`
(dueño o `admin`) con el código del ticket en el cuerpo, la página `/entradas` sin el código en la
URL y el acceso al detalle desde "Mis entradas" y la compra. Mockup `entrada.svg` y paso 14 del
README. Sin migración: la búsqueda usa el `UNIQUE(codigo_ticket)` existente.

**Decisiones:**
- D1: la lectura por código reutiliza la consulta de tickets existente; `TicketVista` suma el
  dueño (solo para decidir el acceso) y el fin del evento.
- D2: un ticket ajeno responde 404 `TICKET_NOT_FOUND`, igual que uno inexistente y sin el código en
  el mensaje, porque el código va a ser el contenido del QR de la Etapa III.
- D3: el código viaja en el cuerpo de un `POST` (lectura sin efectos, desvío deliberado de REST)
  para que no quede en URLs, historial ni bitácora de solicitudes; no exige `Idempotency-Key`.
- D5: la página guarda el código en el estado de la sesión de Reflex y navega a `/entradas`;
  abierta directamente, vuelve a "Mis entradas".

**Problemas:**
- El design inicial suponía que la bitácora de solicitudes registraba solo la plantilla de la
  ruta, pero `ticketera-logging` guarda también el path crudo. Se cambió el endpoint de
  `GET /api/v1/tickets/{codigo_ticket}` a `POST` con cuerpo y la página a `/entradas`, y la
  corrección general del middleware quedó planificada en el change aparte
  `etapa1-platform-log-ruta`.
- La rama `feature/sales/etapa1-sales-tickets` quedó apilada sobre
  `feature/sales/etapa1-sales-checkout`, porque inventario, reservas y checkout todavía no están
  en `service/sales`; su PR se abre después de mergear el del checkout.
- La verificación con Docker se hizo sobre el árbol de trabajo con el sistema levantado
  localmente (no desde un clon limpio), con la compra y la navegación revisadas a mano.

## 2026-11-23 — etapa1-catalog-listar-eventos (Etapa 1)

**Resumen:** listado público de eventos de catalog: `GET /api/v1/events` anónimo con paginación
estable, orden por `fecha_inicio`/`id`, `precio_desde` y sectores, y página `/events` en español
con encabezado de visitante sin sesión. Semilla demo idempotente (3 eventos, 6 sectores), SQL
parametrizado y errores genéricos (422/503/500). Spec nueva: `catalog/event-catalog`.

**Decisiones:**
- Implementación en ramas por sección con PRs propios a `service/catalog` (#47, #49, #51); el
  cierre documental va en rama aparte desde `service/catalog` para no repetir código ya mergeado.
- Verificación 5.1 desde un clon limpio solo con Docker (proyecto `ticketera-e2e`): `catalog`
  healthy, contrato y paginación de la API, `/docs` con el tag `events`, UI anónima con etiquetas
  en español, reinicio sin duplicar la semilla y parámetros con SQL respondidos con 422 comprobado.
- XSS verificado en navegador real (Edge headless por CDP) en un entorno aislado (`ticketera-xss`,
  puertos propios): el nombre `<script>alert(1)</script>` se renderiza como texto literal en el
  `H1` de la tarjeta, sin nodos script ni diálogos; el test unitario solo cubre el enlace a
  `rx.heading`/`rx.text`.
- 5.2: suite completa con 158 tests aprobados (integración con testcontainers) y validación
  estricta del change y de las 25 specs.

**Problemas:**
- El pytest del workspace está en el grupo dev de la raíz: `uv sync` desde `services/catalog` no
  lo instala; hizo falta `uv sync --frozen --all-packages` (ya documentado en `monorepo-workspace`).

## 2026-11-23 — etapa1-sales-ids-catalog (Etapa 1)

**Resumen:** sales guarda los ids que vienen de catalog (`evento_id`, `sector_evento_id`,
`asiento_evento_id`) como VARCHAR(36) y el `owner_id` como VARCHAR(64), igual que catalog, y la API
los envía y recibe como strings JSON. Migración de Alembic con conversión de los datos existentes
(incluido el outbox) y downgrade verificado. Es la Etapa 1 del plan de
`.scratch/sales-integracion-catalog/spec.md`; el evento demo sigue, con ids de texto.

**Decisiones:**
- D1: se cambió `/api/v1` en el lugar, como excepción a la convención de `/api/v2`, porque la
  Etapa I no está entregada y ningún otro servicio consume esos endpoints.
- D2: un id de catalog tiene de 1 a 36 letras, dígitos, `-` o `_` (UUIDs y `e-1`); otro formato o un
  número JSON responde 422. `abc` pasa a ser un id válido: un evento desconocido responde 404.
- D3: el `owner_id` es texto de hasta 64 caracteres, sin validarse como UUID (catalog usa `o-1`).
- D4: la migración borra y recrea las FKs hacia `estado_venta_evento.evento_id`; el downgrade
  verifica antes que los ids sean numéricos y los owners UUID, y si no falla sin cambios.
- D5: el hash de idempotencia de la reserva usa los ids como strings; una reserva hecha antes del
  despliegue y reintentada después con la misma clave responde como contenido distinto (las
  reservas duran 10 minutos).
- D6: el evento demo conserva sus valores (`"900001"`, `"900101"`, `"900102"`), así las URLs y el
  downgrade siguen funcionando.

**Problemas:**
- El `env.py` de Reflex configura `compare_type=False`, así que `alembic check` no detecta cambios
  de tipo de columna. El test de migraciones compara además los tipos de los ids de los modelos
  contra la base.
- En las páginas, `.to_string()` sobre una variable de texto de Reflex agrega comillas JSON; los
  links a `/eventos/` concatenan el string directamente.
- La base local de desarrollo ya no existía, así que la migración sobre datos previos se verificó
  con el test de integración que siembra ids numéricos (reserva, orden, ticket y outbox) y migra.
  El stack se levantó con volúmenes nuevos desde el árbol de trabajo (no desde un clon limpio): la
  reserva, el checkout y la compra aprobada en el gateway simulado funcionaron con los ids de
  texto, y los asientos vendidos quedaron no disponibles.

## 2026-11-23 — etapa1-sales-eventos-catalog (Etapa 1)

**Resumen:** sales vende los eventos reales de catalog: los sincroniza al arrancar y cada 60 s
desde el listado público `GET /api/v1/events`, completando con datos provisorios lo que el listado
no trae, y se quitó el evento demo. Es la Etapa 2 del plan de `.scratch/sales-integracion-catalog/`.

**Decisiones:**
- D1: un cliente del listado reemplaza al de `sales-configuration`; sin token, porque el listado es
  público y así una caída de identity no frena la sincronización. Una página que falla después de
  la primera deja el listado incompleto en lugar de fallar.
- D2: datos provisorios en el dominio: inicio en UTC−3 fijo, fin = inicio + 3 h, venta hasta el
  inicio, owner provisorio y asientos generados desde la capacidad en filas de 10 con ids `uuid5`
  (un id `sector-fila-número` superaba los 36 caracteres con sectores UUID).
- D3: el ciclo sincroniza cada evento con `SincronizarInventario` (mismo lock y conciliación); un
  evento inválido o con cambio comercial se saltea con aviso. Un evento `CANCELADO` no se reactiva.
- D4: `PUT .../inventory` se conserva como "sincronizá ya" sobre el listado.
- D5: un evento `HABILITADO` que deja de publicarse pasa a `SUSPENDIDO`, solo con el listado
  completo; un evento publicado pero inválido no se suspende.
- D6: sin migración de datos para el evento demo: queda `SUSPENDIDO` por D5, con sus compras.
- D7: variables nuevas `CATALOG_SYNC_INTERVALO_SEGUNDOS`, `SALES_DURACION_EVENTO_HORAS`,
  `SALES_OWNER_PROVISORIO_ID` y `CATALOG_UI_URL`; se quitaron `SALES_DEMO_SEED` y
  `SALES_DEMO_OWNER_ID`. La configuración comercial sigue inmutable (decisión del usuario).

**Problemas:**
- El listado de catalog no expone `owner_id`: payments liquida todas las ventas al owner
  provisorio hasta que catalog lo agregue (sumado al issue 02).
- Los tests que corren el `lifespan` ahora también lanzan la sincronización con catalog: usan un
  catalog caído simulado para no tocar la red ni suspender sus eventos.
- Verificación con Docker sobre la base local que ya tenía la compra del evento demo (no desde un
  clon limpio): el primer ciclo creó `e-1`, `e-2` y `e-3` y suspendió `900001`, cuyos tickets
  siguieron `VALIDO`; dos compras de `e-1` hechas desde la interfaz y aprobadas en el gateway
  simulado quedaron `PAGADA` con sus tickets y los asientos `VENDIDO`.
- La página `/compra/{id}` con el pago pendiente no ofrece un link para ir a pagar (ya pasaba
  antes de este change): una orden creada por API no se puede pagar desde la interfaz.

## 2026-11-24 — etapa1-platform-menu-usuario (Etapa 1)

**Resumen:** el header de cada interfaz termina con un menú de usuario compartido (paquete
`ticketera-ui`): un ícono de persona que sin sesión lleva al login de identity y con sesión
muestra "Perfil" y "Cerrar sesión", más la sección "Servicios" para administradores. Cada servicio
conserva su propio header. Surge de `.scratch/menu-usuario/spec.md`.

**Decisiones:**
- D1: paquete nuevo `ticketera-ui` solo con el menú (regla pura, configuración, estado y
  componente); no hay header compartido, a pedido del usuario, para que cada servicio mantenga sus
  links y el buscador de catalog.
- D2: el menú resuelve la sesión al montarse (`on_mount`), validando la cookie con el JWKS en el
  backend del servicio; nunca redirige y nunca manda el token al navegador.
- D3: sin sesión, el ícono es un link a la página de login de identity con `next` en la página actual
  (salvo en el login y el registro, donde conserva el `next` que traían); con sesión, abre un menú
  desplegable. La primera versión desplegaba el login en un popover y se quitó al probarla, porque
  confundía. Los ítems son el propio link o botón (`as_child`) para que
  Enter navegue o cierre la sesión; el logout envía un formulario oculto por su id.
- D4: Pagos lleva a `/simulador` (liquidaciones); Catálogo y Ventas a su inicio porque no tienen
  página de administración; "Dashboard" detrás de `TICKETERA_MENU_DASHBOARD`. El menú
  no tiene entradas de cliente ni de owner: se quitaron al probarlo, a pedido del usuario.
- D5: URLs por `TICKETERA_<SERVICIO>_UI_URL`, definidas una vez en compose con un ancla YAML.
- D6: "Mi saldo" va en el header de payments, para `event_owner`, con los roles que ya resolvió el
  menú. El menú tampoco muestra el email: se había previsto con un claim nuevo en el token y se quitó
  al probarlo, junto con el soporte en `ticketera-auth`.

**Problemas:**
- `rx.menu` de Reflex 0.11 no tiene `label` y no acepta un `<form>` como padre de un ítem: el
  título es texto común y el logout usa el atributo `form` del botón.
- La spec `catalog/event-catalog` pedía "Ingresar"/"Registrarse" y "Mi cuenta"/"Cerrar sesión" en el
  encabezado de `/events` y no se había actualizado: se modificó ese requisito en este change.
- `rx.el.a` se compila como link de React Router, igual que el `rx.link` que ya usaban los
  servicios para ir a otro puerto.
- Durante el change entraron a `dev` los headers de customer de sales (#72) y de catalog (#78), con
  sus propios links de sesión: se conservó su navegación ("Inicio", "Mis reservas", "Mis entradas" y
  "Configuración" en catalog) y los links de sesión pasaron al menú. Los dos siguen leyendo la sesión
  para decidir esos links, además del menú.

## 2026-11-24 — etapa1-identity-solicitudes-roles (Etapa 1)

**Resumen:** el servicio dueño de un rol (catalog para `event_owner`) le pide a identity que se apruebe
para un usuario y un administrador lo decide en `/admin/solicitudes`. El servicio también puede quitar
los roles que tiene habilitados. `identity:admin` administra los roles comunes y `/admin/usuarios`
permite asignar cualquier rol. Surge de `.scratch/solicitudes-de-roles/spec.md`.

**Decisiones:**
- D1: `SolicitudRol` como agregado propio; una pendiente por usuario y rol con un índice único parcial.
- D2: toda operación sobre roles, estado o solicitudes de una cuenta bloquea primero su fila
  (`FOR NO KEY UPDATE`, que no frena los logins) y después relee la solicitud.
- D3: una regla de permisos en el dominio para la API y las páginas. `admin` y todo `<servicio>:admin`
  los asigna solo `admin`; si no, un `identity:admin` llegaría a otro servicio con una segunda cuenta.
- D4: endpoints separados por tipo de token: un usuario con `identity:role_manager` no pide roles y un
  servicio con `identity:admin` no los aprueba.
- D5: los roles de cada servicio van en `SERVICE_CLIENT_<ID>_MANAGED_ROLES`; sumar uno es configuración.
- D6: los eventos van a un stream propio, `identity:events:solicitud_rol`, sin resumen, link ni datos
  personales.
- D8: la baja por el servicio es directa, sin aprobación (decisión del usuario): solo reduce permisos y
  el servicio es quien sabe que las condiciones dejaron de cumplirse.
- D9: el detalle de una solicitud y la asignación de roles son popups, y el estado de cada cuenta es el
  botón que la activa o desactiva (pedidos del usuario al probar). El nombre de un rol de servicio se
  escribe porque ningún servicio publica los suyos.
- Sin motivos de decisión y sin nada visible para el usuario en identity (decisiones del usuario).

**Problemas:**
- Un rol de más de 64 caracteres terminaba en un error 500 (límite de la columna): ahora responde 422.
- El test que bajaba una migración usaba `-1` y dejó de apuntar a la suya: ahora nombra la revisión.
- Falta el change de catalog (condiciones, datos, página de detalle y reacción al evento) para cerrar el
  flujo de `event_owner`.

## 2026-11-29 — etapa1-sales-header-limpieza (Etapa 1)

**Resumen:** el header de las seis páginas de sales (evento, reserva, compra, entrada, mis entradas
y mis reservas) dejó de mostrar el link "Inicio", que repetía el logo, y `encabezado()` y sus States
perdieron el parámetro y el campo `siguiente`, que ya no se usaban. Se agregó a `sales/service-base`
el requisito "Encabezado de las páginas de sales".

**Decisiones:**
- Es la primera parte de `.scratch/sales-menu-usuario/` (issue 01), separada del issue 02
  (`etapa1-sales-menu-usuario`: logo y raíz de `ticketera-ui` y "Mis entradas" en el menú) para no
  esperar a platform.
- `siguiente` se quitó de la firma en lugar de dejarlo opcional e ignorado: todas las llamadas están
  dentro de sales. Un test revisa que ningún State de las seis páginas vuelva a tener ese campo.
- El requisito nuevo describe el header tal como queda, con "Mis entradas" todavía en el header; el
  issue 02 lo va a modificar.

**Problemas:**
- `uv run pytest` desde la raíz no encuentra `ticketera_ui`: los tests de sales se corren con
  `uv run --package sales pytest`.
- Al probar con `admin@ticketera.local` se vio que la entrada "Identity" del menú de usuario está en
  inglés. Es de platform: quedó como issue en
  `.scratch/menu-usuario/issues/01-etiqueta-identity-en-espanol.md`.
- La verificación con Docker se hizo sobre la copia de trabajo y no sobre un clon limpio; alcanza
  porque el change solo toca la interfaz de sales, sin migraciones ni contenedores nuevos.

## 2026-11-30 — etapa1-sales-historial-admin (Etapa 1)

**Resumen:** un usuario con `admin` ya no puede reservar ni pagar en sales, aunque también tenga
`customer`, y sí puede ver como historial las entradas que compró antes. `GET /api/v1/tickets` acepta
`customer` o `admin`. `POST /api/v1/reservations` y el checkout responden 403 a un admin, y en las
páginas "Reservar" y "Pagar" muestran "Tu usuario no puede comprar entradas." El link al catálogo de
`/mis-entradas` aparece solo para quien puede comprar. Se modificaron requisitos de `sales/tickets`,
`sales/reservations` y `sales/checkout`.

**Decisiones:**
- Parte de la spec `.scratch/admin-sin-customer/` (issue 01): un usuario no es `admin` y `customer` a
  la vez (D1) y el admin conserva su historial (D4).
- Sales aplica D1 sin esperar a identity: `puede_comprar(roles)` (`customer` y sin `admin`) en
  `presentation/roles.py`, usado por la dependencia `require_comprador` de la API y por las páginas.
  Se decidió al probar: el admin inicial tiene `[admin, customer]` y compraba. El issue 02 (identity
  quita `customer` al asignar `admin`) sigue haciendo falta para que los datos queden coherentes.
- `GET /api/v1/reservations/mine` y "Mis reservas" en el header no cambian: ver las reservas propias
  no es comprar.
- La rama se apiló sobre `feature/sales/etapa1-sales-header-limpieza` (PR todavía abierto), para no
  tener conflictos en `mis_entradas.py`, `reserva.py`, `evento.py` y esta bitácora.

**Problemas:**
- "Pagar" en `/reservas/{id}` no miraba los roles, solo que la reserva fuera del usuario: ahora usa
  `puede_comprar`.
- Como el admin ya no compra, la verificación del historial en Docker se hace con el cliente: se le
  asigna `admin` en `/admin/usuarios` y vuelve a entrar.

## 2026-11-25 — etapa1-platform-navegacion (Etapa 1)

**Resumen:** `/events` de catalog es la entrada única a tiketeAR: el logo, la `/` de cada interfaz y el
cierre de sesión llevan ahí, y cada persona llega al iniciar sesión a la página que corresponde a sus
roles. El menú suma "Mis entradas" y "Mis eventos". Surge de `.scratch/navegacion/spec.md`.

**Decisiones:**
- D1: una sola regla de destino por rol (`url_inicio`, en `ticketera-ui`), que comparte la tabla de
  páginas con el menú. Reemplaza a las URLs por rol configurables en identity de la spec de dashboards.
  `admin` e `identity:admin` van a la administración de usuarios, `event_owner` a `/owner/events`,
  `customer` a `/mis-entradas` y el resto a la entrada.
- `/owner/events` todavía no existe: `TICKETERA_MENU_MIS_EVENTOS` está apagada por defecto y el owner va a
  la entrada, aunque también sea cliente. La activa el change de catalog que agregue la página.
- Los demás `<servicio>:admin` no tienen URL de inicio ni ven Pagos o Notificaciones: `/simulador` y
  `/envios` solo aceptan `admin`, y Ventas se oculta hasta que sales tenga una página de administración.
- D3: `/login` con sesión vigente redirige; `sesion=requerida`, que agregan `resolve_page_session` y la
  renovación fallida, lo evita cuando una página no aceptó esa sesión, para no entrar en un ciclo.
- D4: el logo y la `/` toman su destino del estado en ejecución, porque la interfaz se compila al
  construir la imagen. Con el estado sin cargar usan la URL de la compilación.
- El link a "Mis entradas" de `/cuenta`, para quien compró antes de ser admin u owner, va en la tarjeta y
  no en el header.
- Se quitaron las páginas de prueba de catalog, sales, payments y notifications.

**Problemas:**
- La cookie vencida en la `/` era un riesgo del diseño (el middleware podía rechazar el estado de
  Reflex): en el navegador las cinco raíces redirigen igual. El link de respaldo queda para otros fallos.
- Con identity detenido, una sesión vigente y las claves sin cachear, `/events` tarda unos 8 segundos en
  mostrar el catálogo, por los reintentos del JWKS. Ya pasaba antes de este change.
- `service/platform` no tenía las solicitudes de roles de identity: se llevó `dev` a la rama antes de
  implementar.
- La restricción de compra de `admin` y `event_owner` queda para `etapa1-sales-restriccion-compra`.
- Al traer `dev` (30/11) entró `etapa1-sales-header-limpieza`, que dejaba "Mis entradas" en el header
  de sales: los conflictos se resolvieron a favor de este change y su delta de `sales/service-base`
  modifica ese requisito para sacar "Mis entradas" del header.
- Sales ya no deja comprar al `admin` (`etapa1-sales-historial-admin`), pero sí al `event_owner`, y la
  spec `.scratch/admin-sin-customer/` pide "Mis entradas" en el menú del admin. Se decidió verlo en otro
  change.

## 2026-12-02 — etapa1-platform-fondo-logo (Etapa 1)

**Resumen:** las páginas interiores dejan la ilustración del logo como papel tapiz y pasan a la base
lisa con una trama de boletos de contorno (`assets/brand/fondo-boletos.svg`) y un brillo azul bajo el
header. La landing (`/events`) queda con el color liso (`tk-pagina--landing`). El logo pasa a ser el
logo-boleto: un solo boleto con el contorno de las tarjetas de la landing, con la ilustración
enderezada como póster y "tiketeAR" como talón. Se modificaron dos requisitos de
`platform/shared-assets`. Surge de los mockups `docs/mockups/platform/fondo.svg` y
`docs/mockups/catalog/landing.svg`, hechos con el skill `formidable`.

**Decisiones:**
- La trama lleva la opacidad en el SVG (trazo al 6 %), así que no hace falta la capa de color que
  apagaba la ilustración. Queda en 1,13:1 contra la base y no afecta el contraste del texto.
- Con `prefers-reduced-transparency: reduce` y al imprimir, solo la base lisa.
- El logo reutiliza los trazos del original: lo define una vez en `<defs>` y lo usa dos veces
  recortado, con la ilustración girada +12°. Conserva la proporción 1340 × 370, así que el header no
  cambia de tamaño.
- Se quitó `assets/brand/fondo.svg`.

**Problemas:**
- Al enderezar la ilustración, sus bordes quedan rectos sobre las figuras en los costados del póster.

## 2026-12-03 — etapa1-identity-roles-excluyentes (Etapa 1)

**Resumen:** los roles de negocio pasan a ser excluyentes: `admin` y `event_owner` nunca tienen
`customer`. Identity quita `customer` al asignar o aprobar cualquiera de los dos, lo devuelve al
revocar el último (por un admin o por la baja de un servicio) y responde 409 si se intenta asignar
`customer` a esas cuentas. Una migración normalizó las cuentas existentes, la semilla deja al admin y
al owner de demo sin `customer` y `/cuenta` perdió el link "Mis entradas". Se modificaron requisitos de
`identity/role-management`, `identity/role-requests` y `identity/user-accounts`.

**Decisiones:**
- Surge del grill-me del 2026-12-03, que extendió al owner la D1 de `.scratch/admin-sin-customer/`.
- La regla vive en el agregado `Usuario`: `asignar_rol` y `revocar_rol` devuelven la lista de cambios,
  con el `customer` implícito, y `aplicar_cambios_de_roles` los persiste. Así la aplican igual los
  cuatro caminos (asignar, revocar, aprobar y baja por servicio).
- El `customer` implícito se publica como `RolRevocado` o `RolAsignado` con el mismo actor.
- La migración `c4e1a7d2f905` no publica eventos y no tiene vuelta atrás (no hay producción).
- Los `<servicio>:admin` siguen pudiendo convivir con `customer`.

**Problemas:**
- Unos 30 tests suponían roles acumulables y un solo evento por cambio; se ajustaron y los que cuentan
  eventos filtran por rol.
- La suite de integración de identity tarda unos 11 minutos: se corrieron primero solo los archivos
  afectados.
## 2026-12-03 — etapa1-platform-menu-ajustes (Etapa 1)

**Resumen:** en el menú de usuario de `ticketera-ui`, la entrada "Identity" de la sección Servicios
pasa a "Usuarios" y "Mis entradas" se muestra a quien tiene `customer`, sin mirar otros roles. Se
modificaron cuatro requisitos de `platform/user-menu`. Surge del grill-me del 2026-12-03 (issue
`menu-usuario/01` y revisión de `.scratch/admin-sin-customer/`).

**Decisiones:**
- "Usuarios" y no "Identidad": nombra lo que el admin hace en `/admin/usuarios`.
- La regla de "Mis entradas" queda en `customer` porque `admin` y `event_owner` ya no lo tienen
  (`etapa1-identity-roles-excluyentes`); el menú no repite la exclusión.
- Los tests dejan de usar combinaciones de `event_owner` o `admin` con `customer`, que ya no pueden darse.

**Problemas:**
- En el worktree, los tests corrían contra el paquete instalado del repo principal: se corren con
  `PYTHONPATH` apuntando al `src` del worktree.

## 2026-12-03 — etapa1-catalog-landing (Etapa 1)

**Resumen:** `/events` pasa de un listado plano a la landing de tiketeAR: buscador en el header,
hero con fotos, filas "Este fin de semana" y "Esta semana" y grilla "Próximos eventos" de boletos con
el color de su tipo. El evento suma `tipo` (seis valores, obligatorio para publicar), `imagen_hero` e
`imagen_tile`. `GET /api/v1/events` acepta `q`, `desde` y `hasta`. La semilla tiene nueve eventos,
uno o más por tipo, todos entre el 21 y el 30 de diciembre de 2026. Se modificaron requisitos de
`catalog/event-catalog` y `catalog/event-management`.

**Decisiones:**
- La búsqueda es un formulario GET: los filtros quedan en la URL, se pueden compartir y la página
  los lee en `on_load`. En SQL, `ILIKE` con `%` y `_` escapados y parámetros enlazados.
- `FiltroEventos` vive en el puerto del dominio, junto a `listar_publicados`.
- Las imágenes las define la semilla: la API de gestión rechaza `imagen_*` con 422. Las seis fotos del
  mockup (Wikimedia Commons) se recortaron con Pillow a 960×540 y 600×750 (las originales tienen 960
  px de ancho, así que el hero no se agranda). Los eventos del mismo tipo comparten foto.
- Los colores del talón cumplen 10:1 con el texto principal y 7:1 con el secundario; un test compara
  `colores_tipo.py` con la hoja de estilos.
- "Hoy" sale de un reloj del contenedor en la zona de Buenos Aires, reemplazable en los tests.

**Problemas:**
- Los tests de integración que insertaban eventos sin tipo dejaron de poder publicarlos: se les
  agregó `tipo`.
- "teatro" también encuentra "Anfiteatro del Lago": la búsqueda es por subcadena, como pide la spec.

## 2026-12-03 — El contrato de eventos de catalog pasa a la Etapa II

**Resumen:** `etapa1-catalog-contrato-eventos` (eventos de dominio publicado, reprogramado y
cancelado en el stream `catalog.evento`, con outbox, y la consulta de un evento por id) se renombra
a `etapa2-catalog-contrato-eventos` y queda para la Etapa II. Sigue como propuesta, sin tareas.

**Decisiones:**
- La Etapa I cierra con la sincronización periódica de sales desde `GET /api/v1/events` y los datos
  que sales completa de forma provisoria (fin del evento = inicio + 3 h, owner provisorio).
- El contrato llega en la Etapa II junto con el servicio de notificaciones, que también reacciona a
  eventos de dominio.
- Los pedidos de sales que dependen del contrato (consulta por id, fin del evento, estados y aviso de
  cambios) quedan listos para la Etapa II en `.scratch/sales-integracion-catalog/`.

**Problemas:**
- Mientras tanto, payments sigue recibiendo el fin del evento y el owner solo en el snapshot que
  manda sales: una reprogramación o una cancelación se corrige a mano.

## 2026-12-04 — etapa1-identity-ids-demo, etapa1-catalog-owner-moneda y etapa1-sales-owner-catalog (Etapa 1)

**Resumen:** el dinero de una venta llega al organizador real. Identity crea los usuarios demo con
ids fijos (`00000000-0000-4000-8000-000000000101` el organizador, `...0102` el cliente). Catalog pasa
los nueve eventos demo a ese organizador y su listado suma `owner_id` y `moneda` (siempre `ARS`).
Sales toma el owner del listado en lugar del provisorio y saltea un evento con otra moneda. Resuelve
los issues 02 y 10 de `.scratch/sales-integracion-catalog`. Se modificaron requisitos de
`identity/user-accounts`, `catalog/event-catalog` y `sales/inventory-sync`.

**Decisiones:**
- Ids fijos en identity, en lugar de que catalog busque al owner demo por email al arrancar: no suma
  una dependencia de arranque ni un permiso nuevo.
- Una base existente conserva sus ids (identity lo avisa en el log); la migración de catalog solo
  cambia los eventos demo que siguen con su owner inventado.
- `SALES_OWNER_PROVISORIO_ID` queda como respaldo para un listado sin `owner_id`. Un evento ya
  sincronizado pasa al owner real en el ciclo siguiente; las compras anteriores conservan su owner.
- La API de gestión de catalog no cambia.

**Problemas:**
- Para tener los ids fijos en una base local ya creada hay que recrear los volúmenes.

## 2026-12-05 — Cierre de la Etapa 1

**Resumen:** la Etapa I cierra con el tag `etapa-1` sobre `main`. Incluye 37 changes archivados:

- platform: `base`, `dev-branch`, `lint`, `auth`, `service-tokens`, `assets`, `brand`, `background`,
  `fondo-logo`, `menu-usuario`, `menu-ajustes` y `navegacion`;
- identity: `auth`, `brand`, `service-clients`, `solicitudes-roles`, `roles-excluyentes` e
  `ids-demo`;
- catalog: `base`, `listar-eventos`, `gestion-eventos`, `landing` y `owner-moneda`;
- sales: `base`, `inventario`, `reservas`, `checkout`, `tickets`, `ids-catalog`,
  `eventos-catalog`, `restriccion-compra`, `header-limpieza`, `historial-admin` y `owner-catalog`;
- payments: `base` y `core`;
- notifications: `service`.

Todos con el prefijo `etapa1-<servicio>-`. Con la release, catalog, identity, notifications,
payments, sales, `ticketera-assets`, `ticketera-auth` y `ticketera-ui` pasan a 0.2.0, con sus tags
`<componente>-v0.2.0`. `ticketera-dbtools` y `ticketera-logging` siguen en 0.1.0.

**Decisiones:**
- Pasan a la Etapa II: el contrato de eventos de catalog (`etapa2-catalog-contrato-eventos`) y la
  solicitud del rol `event_owner` desde catalog (`etapa2-catalog-solicitud-event-owner`). Hasta
  entonces, un administrador asigna `event_owner` desde identity.
- Fuera del contrato de eventos, sales sigue con datos provisorios: fin del evento = inicio + 3 h, y
  owner provisorio solo si el listado no trae `owner_id`.

**Problemas:**
- Ninguno al cerrar: desde un clon limpio de `dev`, `docker compose up --build --wait` levantó el
  sistema completo.

## 2026-12-08 — etapa2-catalog-gestion-sectores-asientos (Etapa 2)

**Resumen:** Catalog ahora modela la configuración comercial del evento con sectores y asientos
numerados propios. El alta y la edición guardan metadatos, sectores y asientos en una única
transacción; solo el dueño gestiona sectores en borradores; la publicación exige al menos un sector
válido y la configuración comercial queda inmutable al publicar. La migración es aditiva y conserva
los ids UUID5 de asientos que Sales ya usa. La UI de gestión incorpora sectores, previsualización y
las correcciones de usabilidad y accesibilidad acordadas.

**Decisiones:**
- Los asientos viven en `catalog.asiento`, con ids UUID5 deterministas compatibles con
  `sales.domain.listado`; Sales conserva su inventario y sus reglas de venta.
- La edición es atómica por `PUT /api/v1/owner/events/{evento_id}` y los sectores son opcionales en
  el alta. Un `admin` puede editar metadatos, pero no enviar `sectores`.
- La migración es aditiva y la restricción transitoria de 10 asientos por fila se mantiene mientras
  Sales no lea la configuración de Catalog.

**Problemas:**
- La verificación desde un clon limpio con `docker compose up --build` (antes tarea 7.4) queda
  aplazada hasta el cierre de la Etapa II por limitaciones de espacio en disco. No se ejecutó ni se
  registra como completada.
- La regresión completa de Catalog se aprobó antes del último ajuste exclusivamente CSS; las
  correcciones UX manuales se verificaron visualmente.

## 2026-12-09 — etapa2-notifications-cola-plantillas (Etapa 2)

**Resumen:** notifications pasa a encolar todos los pedidos antes de entregarlos. La tabla
`notificacion` es la cola; tras el commit, un aviso en el stream de Redis `notifications.cola`
despierta al worker, que toma filas con `FOR UPDATE SKIP LOCKED`; sin Redis, sondea. El envío
directo responde 202 y no 201. Sus secretos se guardan cifrados con Fernet y se borran al llegar a un
estado final. Las plantillas pasan de constantes Python a la base: Jinja2 en sandbox, una variante
de email (asunto, HTML y texto) y otra de SMS, y las variables llegan en un diccionario. Se
administran con `/api/v1/plantillas` y con un editor en `/plantillas`, al que se llega con un botón
desde `/envios`. Los mails llevan el logo de tiketeAR embebido. El canal SMS usa un gateway HTTP que
en local es un simulador con bandeja en `/fake-sms`. Se modificaron `notifications/delivery` y
`notifications/direct-send`, y se crearon `notifications/sms` y `notifications/templates`.

**Decisiones:**
- La cola vive en PostgreSQL, no en Redis, para que un pedido aceptado no se pierda si Redis se cae.
  El stream solo acorta la espera; se recorta a unos mil avisos.
- La clave de cifrado admite varias claves separadas por coma (`MultiFernet`) para rotar. Un secreto
  que no se puede descifrar termina en `secreto_ilegible`, sin reintentos.
- Las plantillas tienen versión optimista: un `PUT` con una versión vieja responde 409, y el editor
  ofrece ver la versión actual o mantener lo escrito. Cada envío guarda la versión que usó.
- Las plantillas del sistema se siembran desde un literal congelado en la migración, con
  `ON CONFLICT DO NOTHING`, para que volver a migrar no pise lo editado. No se pueden desactivar ni
  perder las variantes o variables que usan las reglas de eventos.
- El teléfono llega en el pedido (E.164). Los SMS van con el prefijo `tiketeAR: `, hasta 480
  caracteres. Un 4xx del gateway es un rechazo definitivo; un 5xx o un timeout se reintenta, con un
  circuit breaker propio.
- El logo va como parte `multipart/related` (CID `logo-tiketear`). La vista previa lo reemplaza por
  un `data:` URI.
- La sesión vencida en el editor sigue la ADR-0001: el borrador se guarda en el backend y se
  recupera solo para el mismo usuario y la misma operación, durante una hora.

**Problemas:**
- Con psycopg, `rowcount` vale -1 en `INSERT … ON CONFLICT`: el alta usa `RETURNING`.
- Un test de punta a punta de SMS fallaba a veces porque compartía el transporte de un `TestClient`
  entre hilos: usa un cliente propio.
- Dos builds de Docker fallaron por cortes de red al bajar paquetes de PyPI; el tercero levantó todo.
- El endpoint de contacto de identity todavía no existe: los envíos por `user_id` siguen dependiendo
  de él, y el README lo aclara.

## 2026-12-10 — etapa2-platform-dataset-eventos (Etapa 2)

**Resumen:** fase 1 de la semilla de eventos. Se creó el paquete `ticketera-eventos-ar` con un
SQLite versionado de espectáculos de Argentina que se ensambla sin red desde instantáneas en texto:
31 eventos, 18 lugares y 29 artistas reales con referencia a Wikidata, 10 productoras y 30 personas
ficticias. Incluye una API de lectura en solo lectura y el comando `cargar-eventos`, que carga
eventos por las APIs de identity y catalog con un owner por productora, borradores, corrimiento de
fechas por semanas, factor de precios, tope de numerados, registro por corrida y reanudación.

**Decisiones:**
- El contenido curado tiene como mucho 3.000 asientos numerados por evento, verificado por un test,
  porque catalog crea cada asiento en la transacción del alta y un evento de 18.000 numerados superó
  el timeout de 10 s del cargador.
- `--concurrencia` vale 1 por defecto, no 8: medido contra catalog real, un alta tarda 0,35 s en
  serie y unos 13 s con 8 en paralelo. Queda para revisar en catalog.
- El test de reconstrucción compara solo el contenido del SQLite (tablas y filas), porque con otra
  versión de SQLite (3.46.1 en Linux contra 3.53.1 en Windows) los bytes cambian con el mismo
  contenido. La igualdad de bytes se prueba entre dos ensamblados en el mismo entorno.
- El lock de una corrida guarda `PID@hostname`: entre contenedores los PID se repiten, así que un
  lock de otro host pide `--forzar`.

**Problemas:**
- El tag de uv con versión fijada y Debian bookworm no existe; el README usa
  `ghcr.io/astral-sh/uv:0.13.5-python3.12-trixie-slim`.
- En Git Bash, `$PWD` puede ser una ruta de MSYS que Docker no monta; el README indica
  `MSYS_NO_PATHCONV=1` y `"$(pwd -W)"`.
- La verificación desde un clon limpio corrió con otro nombre de proyecto (`ticketera-clon`) y con
  los cambios sin commitear copiados sobre el clon.

## 2026-12-10 — etapa2-sales-layout-catalog (Etapa 2)

**Resumen:** Sales genera los asientos numerados según `asientos_por_fila` del listado de Catalog.

**Decisiones:**
- Mantener 10 cuando el campo falta o es `null` y conservar el UUID5 para no alterar el inventario existente.
- Integrar Sales primero, antes de habilitar layouts variables en Catalog.

**Problemas:** Ninguno.

## 2026-12-10 — etapa2-platform-config-integracion-catalog-sales (Etapa 2)

**Resumen:** Compose configura el cliente de servicio de Catalog para notificar a Sales.

**Decisiones:**
- Reutilizar el cliente `catalog` y su rol `sales:inventario`.
- Mantener las filas de 10 asientos del dataset, independientemente de los tamaños admitidos por el dominio.

**Problemas:** Ninguno.

## 2026-12-10 — etapa2-catalog-layouts-y-publicacion (Etapa 2)

**Resumen:** Catalog expone `asientos_por_fila`, permite configurar 1–100 en borradores y notifica
a Sales después de persistir la publicación.

**Decisiones:**
- Conservar los UUID5 y la inmutabilidad de sectores publicados.
- Reutilizar `PUT /inventory`; si falla la notificación, Sales reconcilia con el ciclo periódico.

**Problemas:** Ninguno.

## 2026-12-11 — etapa2-sales-reserva-invitado (Etapa 2)

**Resumen:** sales permite reservar sin sesión (ADR-0002, issue 03 de `compra-sin-sesion`). Un
comprador sin cuenta se identifica con un token de invitado opaco que sales emite en su primera
reserva, y con él ve sus reservas. El pago sin cuenta queda para el issue 04: por ahora la página de
la reserva muestra un aviso en lugar de "Pagar". Se creó `sales/guest-buyer` y se modificó
`sales/reservations`.

**Decisiones:**
- Una reserva tiene un solo dueño, usuario o invitado (`ck_reserva_un_dueno`). La idempotencia, los
  locks y el registro de intentos usan la clave del dueño (`u:<id>` o `i:<id>`).
- El token es `secrets.token_urlsafe(32)`, vence en 24 h y en la base se guarda solo su sha256. Viaja
  en el header `X-Guest-Token` o en la cookie `tiketear_invitado` (`HttpOnly`, `SameSite=Lax`), y el
  header manda. No aparece en ningún log.
- Una sesión siempre manda sobre el token, y una cuenta que no puede comprar (admin, event_owner o sin
  roles) recibe 403 aunque mande un token.
- El websocket de Reflex no puede escribir una cookie `HttpOnly`: la página reserva primero y después
  pasa por `GET /api/v1/invitado/sesion`, que escribe la cookie solo si el token tiene menos de 2
  minutos y redirige a una ruta relativa de sales.
- Límites: 2 reservas activas por token (lock por invitado y conteo, 409
  `TOO_MANY_ACTIVE_RESERVATIONS`), y por IP 10 reservas cada 10 minutos y 5 tokens por hora en Redis
  (429 con `Retry-After`; si Redis no responde, deja pasar). Un reintento idempotente no consume
  límites.

**Problemas:**
- Los tests de logs pasaban en falso porque no configuraban el logging del servicio; al corregirlos,
  el token aparecía solo en el logger de httpx del cliente de pruebas, que se excluye.
- En la prueba local, `cliente@ticketera.local` no podía entrar: en una base del 2026-11-30 estaba
  desactivado y sin roles, por cambios de roles hechos antes de la regla de roles excluyentes. Se
  le asignó `customer` a mano y quedó anotado como issue 04 de `admin-sin-customer`.
## 2026-12-11 — etapa2-notifications-plantillas-compra (Etapa 2)

**Resumen:** notifications suma dos plantillas del sistema para la compra sin sesión (ADR-0002):
`verificacion-email`, solo por email, con el código de 6 dígitos que confirma el mail del comprador
invitado, y `compra-confirmada`, por email y SMS, con el evento, las entradas, el código de compra y
el link a "mi compra". Sales las va a usar por envío directo (`POST /api/v1/envios`). Se modificó
`notifications/templates`.

**Decisiones:**
- Las plantillas se siembran con una migración nueva (`b7e4d2a9c513`) que congela su contenido y usa
  `ON CONFLICT (nombre) DO NOTHING`, así una base ya migrada suma las dos sin tocar las existentes y
  una plantilla con el mismo nombre creada antes por un admin se conserva.
- El `downgrade` borra solo las plantillas que siguen siendo del sistema y en la versión 1: una
  editada sobrevive.
- `codigo`, `link` y `codigo_compra` son variables secretas: se redactan en el registro y no quedan en
  la base.
- `PLANTILLAS_SISTEMA` del dominio pasa a tener las cuatro; un test unitario compara cada migración
  con esas constantes para que no se separen.

**Problemas:**
- Tres tests de integración tenían la lista de las dos plantillas del sistema escrita a mano; se
  actualizaron a cuatro.
- Al probar en local, levantar el stack desde otra carpeta sin la migración dejó a notifications sin
  arrancar ("Can't locate revision"), porque la base ya estaba migrada. Se resolvió levantando desde
  el worktree del change.

## 2026-12-11 — etapa2-platform-db-init-eventos (Etapa 2)

**Resumen:** El dataset de eventos de Argentina se carga a demanda con
`docker compose run --rm db-init cargar-eventos ...`: la imagen de `db-init` incluye el cargador, el
servicio trae las URLs internas y las credenciales del admin, y el volumen `eventos-ar-estado` guarda los
registros de las corridas.

**Decisiones:**
- Subcomando a demanda del contenedor de aprovisionamiento en lugar de un servicio nuevo o una carga
  automática: `db-init` corre antes que identity y catalog, y la carga es opcional.
- Volumen nombrado para los registros, así una corrida se reanuda entre contenedores y `down -v` la borra.
  El lock `PID@host` de cada corrida evita duplicados entre dos contenedores simultáneos.
- Una sola imagen: el paquete suma solo `httpx`, `tzdata` y un SQLite de unos cientos de KB.

**Problemas:** Ninguno.

## 2026-12-11 — etapa2-payments-checkout-invitado (Etapa 2)

**Resumen:** payments acepta intentos de pago de compradores invitados (ADR-0002), con
`cliente_id = invitado:<orden_id>`. La `checkout_url` de esos intentos lleva un token de checkout, y
con él el invitado ve el checkout y paga sin sesión; los intentos de usuario siguen pidiendo login.
Se modificaron `payments/payment-intents` y `payments/checkout`.

**Decisiones:**
- El token es determinístico y no se guarda: HMAC-SHA256 del id del intento con
  `PAYMENTS_CHECKOUT_TOKEN_SECRET` (mínimo 32 caracteres), en base64url recortado a 32, y se compara
  con `compare_digest`. La respuesta de idempotencia se guarda sin token y se completa al responder,
  así el token no llega a ninguna tabla.
- Sin token válido, el checkout de un invitado responde "Pago no encontrado" y no redirige al login,
  para no revelar que el pago existe. Una sesión abierta no autoriza el intento de un invitado.
- El parámetro se llama `token` para que el log de pedidos lo enmascare.
- La `return_url` del cobro y la URL de cancelación del gateway simulado conservan el token, para que
  el invitado vuelva a su checkout.
- La rama sale de `dev` porque `service/payments` estaba 287 commits atrás; el PR también la
  sincroniza.

**Problemas:**
- Al probar en local, el stack se levantó desde la carpeta principal del repo y no desde el worktree:
  corría el payments viejo, que manda todo al login. Se resolvió levantándolo desde el worktree.
- Pasar de un worktree con la migración nueva de notifications a otro sin ella deja a notifications
  sin arrancar; hubo que bajar esa migración antes de cambiar.

## 2026-12-13 — etapa2-identity-nombres-redis (Etapa 2)

**Resumen:** identity adopta la convención de nombres en Redis de ADR-0004 (issue 01 de
`nombres-en-redis`). Sus streams de eventos pasan a `identity.usuario` e `identity.solicitud_rol`, y
el relay del outbox publica con un tope aproximado de 10.000 mensajes. Se modificaron
`identity/role-management` e `identity/role-requests`.

**Decisiones:**
- El outbox guarda el stream en cada fila, así que una migración de datos (`e5b2c8d1f047`) renombra
  las filas: los eventos pendientes al desplegar salen por el stream nuevo. Tiene downgrade.
- Sin `RENAME` en Redis: ningún servicio consume estos streams todavía.

**Problemas:**
- Ninguno.

## 2026-12-13 — etapa2-payments-nombres-redis (Etapa 2)

**Resumen:** payments adopta la convención de nombres en Redis de ADR-0004 (issue 03 de
`nombres-en-redis`). La configuración de fallas de las pasarelas simuladas pasa a
`payments:simulador_de_pagos:<pasarela>:fallas` y el stream `payments.pago` se publica con un tope
aproximado de 10.000 mensajes. Se modificaron `payments/simulator` y `payments/payment-intents`.

**Decisiones:**
- Sin migrar la clave vieja: la configuración de fallas es de prueba y se reinicializa desde
  `FAKE_GW_*`.
- `MAXLEN ~ 10000` aproximado: Redis recorta por bloques, y la fuente durable de cada evento es el
  outbox.

**Problemas:**
- Con un tope aproximado chico Redis no recorta, así que el test del tope verifica los argumentos
  del `XADD` con un cliente espía en lugar de contar mensajes.

## 2026-12-11 — etapa2-catalog-contrato-eventos (Etapa 2)

**Resumen:** se fija el contrato que catalog ofrece a los demás servicios sobre un evento publicado:
el mensaje `catalog.evento.publicado` en el stream `catalog.evento`, con outbox, y la consulta
`GET /api/v1/events/{evento_id}` para servicios con `catalog:reader` y para `admin`. Es solo
contrato: lo implementa un change posterior de catalog. Se creó `catalog/event-contract`.

**Decisiones:**
- El alcance se recortó a la publicación: reprogramar y cancelar pasan a la Etapa III (minuta del
  2026-12-09) y llegarán como tipos de mensaje nuevos en el mismo stream, compatibles con este
  contrato.
- La ruta va en inglés, como el resto de la API de catalog, y no en español como proponía el
  borrador.
- Ids string; `inicio` y `fin` en UTC desde la hora de Argentina, con `fin` `null` si el evento no
  tiene fecha de fin. En la Etapa II `estado` siempre es `publicado`.
- `version_evento` entra ahora aunque en la Etapa II vale siempre 1: ordena los cambios de un evento
  en la Etapa III sin cambiar `version` del contrato. El change que lo implemente agrega el contador
  al evento.
- El aviso HTTP a sales al publicar (`etapa2-catalog-layouts-y-publicacion`) sigue vigente; el
  stream no lo reemplaza.

**Problemas:**
- El recorte estaba sin commitear en la rama de platform; se pasó a su propia rama desde
  `service/catalog`.
- Quedan desactualizados fuera de este change los issues 01 y 03 de `sales-integracion-catalog` y
  `docs/sales/modelo-de-datos.md` §8; se corrigen en platform y en sales para no chocar con `dev`.

## 2026-12-11 — etapa2-identity-customer-minimo (Etapa 2)

**Resumen:** toda cuenta de identity conserva un rol de negocio (`admin`, `event_owner` o
`customer`). Revocar `customer` responde 409, `/admin/usuarios` ya no ofrece quitarlo, y la migración
`673363b0e71b` le asigna `customer` a las cuentas que habían quedado sin rol de negocio. Sale del issue
04 de `.scratch/admin-sin-customer/`. Se modificó `identity/role-management`.

**Decisiones:**
- La regla vive en el agregado `Usuario`, con el error `CustomerObligatorio`, que la API ya traduce a
  409; como `customer` nunca convive con `admin` ni `event_owner`, revocarlo siempre falla mientras la
  cuenta lo tenga como único rol de negocio. Los permisos `<servicio>:<rol>` no cuentan.
- Sin código de error propio: `ErrorOut` de identity solo tiene `detail`, y el 409 se distingue por el
  mensaje.
- La migración incluye cuentas desactivadas, no publica eventos y su downgrade no hace nada, igual que
  la de roles excluyentes.
- La concurrencia con una asignación de `event_owner` la resuelve el lock de la cuenta que ya existía.

**Problemas:**
- Se encontró en la prueba local de la compra sin sesión: `cliente@ticketera.local` estaba activo y
  sin roles por cambios hechos antes de la regla de roles excluyentes.
- Para la prueba local se levantó el stack desde el worktree de sales y solo identity desde este
  worktree, porque `service/identity` trae el sales anterior, que no conoce la migración de sales que
  ya tenía la base. Mientras esta rama no llegue a `dev`, un identity de otra rama no arranca sobre esa
  base.

## 2026-12-11 — etapa2-sales-checkout-invitado (Etapa 2)

**Resumen:** un invitado ya puede pagar su reserva sin cuenta (issue 04 de `compra-sin-sesion`,
parte 04a). La página de la reserva pide los datos del comprador, verifica el email con un código y
recién después muestra "Pagar". La compra y sus entradas se ven sin sesión con la cookie del
invitado. Se modificaron `sales/checkout`, `sales/guest-buyer`, `sales/reservations` y
`sales/tickets`.

**Decisiones:**
- El código de verificación es de 6 dígitos, vence en 10 minutos, admite 5 intentos y se puede
  reenviar cada 60 segundos. En la base se guarda solo su HMAC, y ni el código ni el token aparecen
  en los logs. Lo manda notifications con la plantilla `verificacion-email`.
- `SALES_VERIFICACION_EMAIL=false` apaga la verificación para desarrollo: alcanzan los datos del
  comprador.
- Checkout, órdenes y tickets aceptan la sesión o el token del invitado. Sin ninguno de los dos
  responden 401. Un `admin` o `event_owner` recibe 403 aunque mande un token, y un invitado que paga
  sin verificar su email recibe 409 `BUYER_NOT_VERIFIED`.
- Un `customer` con sesión puede pagar una reserva hecha como invitado desde su mismo navegador. Un
  token solo no alcanza para ver ni pagar una reserva de usuario: responde 404.
- El acceso del invitado a su compra dura lo que el token, 24 h. El mail de compra confirmada, el
  código de compra y `/mi-compra` quedan para 04b (`etapa2-sales-compra-confirmada`).

**Problemas:**
- El checkout sin credenciales respondía 400 por la clave de idempotencia antes de responder 401: se
  verifica la identidad primero.
- Los handlers de Reflex se prueban con `SimpleNamespace`, que no tiene los métodos auxiliares del
  state: se pasaron a funciones del módulo.
- En la prueba local el mail del código no llegó a la casilla real porque Mailpit lo atrapa (se ve
  en `http://localhost:8025`). También quedó a la vista que, si el invitado cierra la ventana sin
  guardar la URL de la compra, no tiene cómo volver: lo resuelve 04b.
- Con `SALES_VERIFICACION_EMAIL=false` el formulario seguía diciendo "Enviar el código" y avisando
  de un código que no se manda: el botón pasó a "Continuar", como dice la spec, y el aviso del
  código sale solo con la verificación prendida.

## 2026-12-11 — etapa2-sales-compra-confirmada (Etapa 2)

**Resumen:** con el pago aprobado, el comprador recibe la confirmación por mail y, si cargó
teléfono, por SMS (issue 04 de `compra-sin-sesion`, parte 04b). El invitado recibe además un código
de compra con el que vuelve a ver su compra en `/mi-compra` desde cualquier dispositivo, sin sesión
ni cookie. Se agregó `sales/purchase-confirmation` y se modificaron `sales/guest-buyer` y
`sales/checkout`.

**Decisiones:**
- El código de compra se deriva con HMAC de `SALES_COMPRA_SECRET` y el id de la orden: no hace
  falta guardarlo para reenviarlo, el mail y el SMS llevan el mismo y la orden guarda solo su hash.
- Los envíos se encolan en `envio_confirmacion` en la misma transacción que aprueba el pago, y una
  tarea los manda con reintentos y backoff hasta 20 intentos. Así la compra no depende de
  notifications y un reintento no manda dos mails (`Idempotency-Key` `<orden_id>-<canal>`).
- El email del `customer` se lee de identity en el checkout con su propio token. Si identity no
  responde, la compra sigue y solo se pierde el mail.
- "Ver mi compra" responde el mismo 404 para cualquier dato incorrecto y cuenta solo los intentos
  fallidos por IP y por email u orden: suma antes de consultar y devuelve el intento si acierta.
- El link del mail lleva el código en la URL, pero la página lo consulta al abrirse y redirige a
  `/mi-compra` con `replace`, así no queda en el historial.

**Problemas:**
- `confirmaciones` y `puertos` se importaban entre sí: la vista de tickets se importa solo para los
  tipos.
- El asiento se armaba como "Fila A, asiento 1", pero la plantilla ya escribe ", asiento": se manda
  "A1".
- La prueba del limitador con Redis caído tardaba más de un minuto en esperar el timeout: se usa un
  cliente falso que falla enseguida.
- En la página de la compra, el botón "Ver" de cada entrada abre el detalle por el token o la
  sesión, que no existen desde otro dispositivo: `/mi-compra` muestra sector, lugar y código sin ese
  botón.

## 2026-12-13 — etapa2-sales-cache-disponibilidad (Etapa 2)

**Resumen:** la disponibilidad de un evento (`GET /api/v1/events/{id}/availability` y la página del
evento) se lee de una copia en Redis con TTL de 5 s, según ADR-0003 y el issue 03 de
`estrategia-de-cache`. Sales la reescribe después del commit de cada cambio de inventario: reserva,
vencimiento, resultado del pago, sincronización con catalog y suspensión. Si Redis falla, se lee de
la base sin cortar el pedido. `SALES_CACHE_HABILITADA` la apaga y `GET /api/v1/cache/estadisticas`
informa aciertos, fallos y errores. Se agregó `sales/cache` y se modificó `sales/availability`.

**Decisiones:**
- Write-through y no invalidación: con muchas reservas por segundo, borrar la clave dejaría la caché
  casi siempre vacía. `a_la_venta` se calcula en cada lectura, así la apertura y el cierre de la
  venta no esperan a que venza la copia.
- `CACHE_TIMEOUT_SEGUNDOS` es el plazo total de cada operación, con el DNS incluido: cada operación
  corre en un pool de 8 hilos y se espera con plazo. Con todo ocupado, se sigue con la base.
- Corte propio (`CorteDeCache`) en lugar de `pybreaker`: 5 fallas lo abren 10 s y después deja pasar
  una sola prueba a la vez. El lock solo protege los cambios de estado.
- Escritura ordenada: la copia guarda la marca de tiempo de su lectura de la base, y un script Lua
  descarta una escritura más vieja que la guardada.
- En una consulta sin copia, la escritura va en segundo plano para no sumar un segundo plazo a la
  respuesta. El write-through después de una reserva sí espera, para que el cambio se vea enseguida.
- Los contadores se llaman `aciertos` y `fallos`, como en la API; ADR-0003 se corrigió en platform.

**Problemas:**
- Con el contenedor de Redis detenido, resolver `redis` tarda unos 4 s y los timeouts del socket no
  lo cubren. `pybreaker` además serializa las llamadas con su lock: 10 consultas simultáneas tardaban
  19,4 s cada una. Con el plazo total y el corte propio, 0,57 s.
- Redis 7 deshabilita `DEBUG SLEEP`: para simular un Redis lento se usó `CLIENT PAUSE`.
- Una copia de otro test con el mismo id de evento hacía fallar una prueba: las de integración usan
  ids propios y borran la copia al empezar.
- Queda pendiente un change aparte sobre la resiliencia de Redis en sales: con Redis detenido, una
  reserva de invitado tarda 12,2 s por los locks y los límites, y los breakers de catalog y payments
  siguen con `pybreaker`.

## 2026-12-13 — etapa2-sales-mis-entradas-visual (Etapa 2)

**Resumen:** `/mis-entradas` destaca arriba el próximo evento, con su `imagen_hero` en un banner, la
cuenta regresiva en días de Argentina y sus entradas como talones; debajo van los demás próximos por
fecha y, al final, los pasados, atenuados y plegados. Para eso sales guarda el lugar y las dos rutas
de imagen de cada evento en `estado_venta_evento` (migración `a9d3f6b2c8e5`) y catalog los suma a la
consulta individual. Se modificaron `sales/tickets`, `sales/inventory-sync` y
`catalog/event-contract`.

**Decisiones:**
- Guardar en sales y no consultar a catalog al mostrar: la página no depende de que catalog responda.
- El lugar y las imágenes son datos descriptivos: se actualizan como el nombre y no bloquean la venta.
  Una ruta que no pasa la validación se descarta con el warning `imagen_de_catalog_descartada`.
- Un catalog anterior, sin los campos nuevos, se toma como "no informado": sales conserva lo
  guardado en lugar de borrarlo.
- Sin imagen, o si no carga, se ve la inicial del evento por CSS, sin `onerror`.
- El destacado pasó de una imagen grande a un banner bajo con el título encima de la foto, encuadrado
  más arriba (`center 30%`), después de verlo en el navegador.
- La etiqueta de cada entrada dice "Válida", "Cancelada" o "Devuelta", como en `/entradas`.

**Problemas:**
- Un `rx.foreach` le pasa el índice como segundo argumento a la función: `tarjeta_evento(e,
  pasado=False)` recibía el índice en `pasado`. Se separó en `tarjeta_proxima` y `tarjeta_pasada`.
- Los días de la semana de los tests y del mockup estaban mal calculados; se corrigieron.
- En el render de Reflex los acentos van escapados (`\u00d3`): las aserciones buscan clases o textos
  sin acentos.

## 2026-12-13 — etapa2-sales-compra-visual (Etapa 2)

**Resumen:** `/compra/{id}` usa el mismo banner del evento, con un chip por estado ("Compra
confirmada", "Procesando tu pago", "El pago venció", "Compra cancelada"), una línea con la cantidad
de entradas y el total, y lo de cada estado: con el pago pendiente, "Actualizar" y "Continuar el
pago"; con la compra pagada, los talones, "Ver mis entradas" (o "Ver mi compra" para un invitado) y
"Seguir explorando eventos"; con el pago vencido, "Volver al evento". Se modificaron
`sales/checkout` y `sales/tickets`.

**Decisiones:**
- El banner, el talón compacto y los formatos pasaron de `mis_entradas.py` a
  `componentes_evento.py`, que usan las tres páginas.
- `DatosDeEvento` suma el lugar y la imagen, y `VistaCompra` lo lleva completo. El pedido a payments
  no cambia: se arma campo por campo.
- La cantidad sale de los ítems de la reserva, porque con el pago pendiente todavía no hay tickets.
- En esta página los talones van en una sola columna: la tarjeta es más angosta que la de mis
  entradas y en dos columnas quedaban apretados.

**Problemas:**
- La tabla de tickets anterior no entraba en el celular; los talones la reemplazan.

## 2026-12-13 — etapa2-sales-entrada-visual (Etapa 2)

**Resumen:** `/entradas` usa el mismo banner con un chip por estado y muestra la entrada como un
ticket: sector, ubicación y precio arriba de la línea de corte, y abajo el código con "Copiar". Una
entrada cancelada o devuelta se ve apagada, con el código tachado y sin "Copiar". Se modificó
`sales/tickets`.

**Decisiones:**
- Se dejó de mostrar la hora de fin ("a 00:00 h"), que confundía y ninguna otra página muestra.
- "Copiar" usa `rx.set_clipboard` y vuelve a decir "Copiar" a los 2 s con un evento en segundo plano;
  un contador hace que una segunda copia reinicie la espera.
- En el celular el código se parte por el guion del medio, en dos partes, y no en cualquier
  carácter.

**Problemas:**
- `componentes_evento.py` importaba `TEXTOS_ESTADO` y `EntradaState` de `entrada.py`, y ahora
  `entrada.py` importa de él: los textos de estado pasaron a `componentes_evento.py` y el talón
  importa `EntradaState` dentro de la función.
- El portapapeles del navegador exige `localhost` o HTTPS: en otro host sin HTTPS "Copiar" puede no
  funcionar, aunque el código sigue visible.
## 2026-12-12 — etapa2-platform-dataset-fuentes (Etapa 2)

**Resumen:** fase 2 del dataset de eventos. Se agregan las etapas de construcción por fuentes
reales al paquete `ticketera-eventos-ar`: pares artista–lugar desde el sitemap de Ticketek
(12.783 únicos), resolución contra Wikidata de lugares y artistas (controles de 50/100 y
resolución dirigida de los 200 artistas más frecuentes), instantáneas nacionales del SINCA
(salas, centros, casas y 3.243 fiestas/festivales con provincias INDEC, coordenadas y
procedencia CC-BY-4.0 preservadas), semillas de fiestas con mapeo temático honesto y el
generador reproducible que produce el dataset ampliado de 1.500 eventos en `datos/generado/`
(1.295 de fiestas y 174 de pares, determinista byte a byte, con reporte de trazabilidad). La
carga integral de los 1.500 en un entorno aislado verificó correspondencia completa con sales
y midió la degradación del escaneo por listado, que motivó la sincronización directa por ID
(entrega de Catalog/Sales aparte). Se ajustaron las reglas de calidad para eventos sin artistas
y lugares sintéticos con referencia, sin tocar el esquema SQLite.

**Decisiones:**
- Orden de fuentes: SINCA como fuente principal de lugares y fiestas, Ticketek para los pares
  artista–lugar y Wikidata como enriquecimiento; YVERA/SINTA descartada por inaccesible por
  programa (Cloudflare), con el hallazgo asentado en el design.
- Carnaval no es cuarteto ni las temáticas comunitarias se fuerzan a géneros musicales: nueve
  géneros temáticos nuevos (`fiesta/*`, `cultura/*`) cuya correspondencia con los seis tipos de
  Catalog es una aproximación documentada existente.
- Las asociaciones fiesta–recinto por proximidad se identifican como sintéticas, nunca como
  verificadas; los asistentes históricos no se usan como capacidad simultánea (factor 0,25
  acotado cuando la generación estima).

**Problemas:**
- El dataset de fiestas perdía la localidad por un nombre de columna mal escrito en la
  normalización del incremento A; se corrigió regenerando desde los crudos, sin descargar de
  nuevo.
- Los códigos de provincia del SINCA difieren del INDEC estándar en cuatro códigos (14/18/22/26);
  se verificó contra texto y coordenadas fila por fila antes de mapearlos.
- Varias temáticas del SINCA (religiosa, cívica, productiva) no tienen género honesto en la
  taxonomía clásica: quedan en géneros temáticos nuevos en vez de forzarse a folklore o cuarteto.

## 2026-12-13 — etapa2-notifications-nombres-redis (Etapa 2)

**Resumen:** notifications adopta la convención de nombres en Redis de ADR-0004 (issue 02 de
`nombres-en-redis`). El aviso de encolado pasa a `notifications:cola` y el simulador de SMS a
`notifications:simulador_de_sms:*`. Los streams de la Etapa III (`sales.cortesia`) no se crean ni se
leen salvo con `NOTIFICATIONS_CONSUMIR_ETAPA_III=true`, y al crear los grupos se borran los
consumidores de reinicios anteriores sin pendientes. Se modificaron
`notifications/event-notifications` y `notifications/delivery`.

**Decisiones:**
- La cortesía queda escrita y probada: `STREAMS_ETAPA_III` saca el stream de la lista que lee el
  consumidor, y la variable lo vuelve a encender para probarla a mano.
- Un consumidor con mensajes pendientes nunca se borra: sus mensajes los reclama `XAUTOCLAIM`.
- El aviso de encolado no se migra: si se pierde al desplegar, el sondeo de la cola lo cubre.

**Problemas:**
- `XREADGROUP` sin streams es un error de Redis y el ciclo lo reintentaría para siempre: sin streams,
  el consumidor espera la parada sin tocar Redis.
- Cada reinicio dejaba un consumidor nuevo (`<host>-<pid>`) en el grupo: había 18 en
  `sales.cortesia`.

## 2026-12-13 — etapa2-notifications-avisos-identity (Etapa 2)

**Resumen:** notifications consume los streams `identity.usuario` e `identity.solicitud_rol` y manda
avisos por email: bienvenida al registrarse, contraseña restablecida, solicitud de rol nueva (a cada
admin activo), solicitud aprobada o rechazada, cambios de rol hechos por un admin y estado de la
cuenta. Siembra ocho plantillas del sistema, entre ellas `recuperar-contrasena`, que identity pide
por envío directo. Lee los contactos en las rutas nuevas de identity (`/api/v1/users/{id}/contact` y
`/api/v1/users/contacts?role=admin`). Spec nuevo `notifications/identity-notices`; se modificaron
`notifications/event-notifications`, `notifications/delivery` y `notifications/templates`.

**Decisiones:**
- La idempotencia pasa a ser por destinatario: `(event_id, plantilla, user_id)`. Un evento puede
  generar varias notificaciones, todas en una transacción.
- La bienvenida sale solo con `origen=registro`: no a los demo, al alta por admin ni al registro de
  compra.
- Un `RolAsignado` o `RolRevocado` con `solicitud_id` no avisa: ya avisó la aprobación, así llega un
  solo mail. Revocar `customer` tampoco avisa.
- Las plantillas del sistema que solo usan las reglas de eventos se pueden desactivar (así se apaga
  un aviso); las de envío directo (`completar-registro`, `verificacion-email`, `compra-confirmada`,
  `recuperar-contrasena`) siguen dando 409. Con la plantilla inactiva, el evento se confirma sin aviso.
- Sin admins activos, la solicitud se confirma sin aviso; si quien pide el rol no existe en
  identity, el evento es inválido.
- Los roles se nombran de forma legible ("organizador de eventos", "administrador de usuarios").

**Problemas:**
- El editor de plantillas seguía deshabilitando "Desactivar" en todas las del sistema; se habilita
  según la misma regla que la API.
- La verificación con Docker se hizo con otro nombre de proyecto y sin publicar los puertos de la base
  y de Redis, porque los del stack local estaban en uso.
- `curl` desde Git Bash rompe los JSON con tildes (`Lucía`): el 400 era de la consola, no del servicio.
## 2026-12-13 — etapa2-identity-notificaciones (Etapa 2)

**Resumen:** la parte de identity de la spec `notificaciones-identity`.
- Identity expone los contactos de los usuarios a los servicios con `identity:contact_reader`: `GET /api/v1/users/{id}/contact` y `GET /api/v1/users/contacts?role=admin`.
- Suma campos aditivos a sus eventos: `origen` en `UsuarioRegistrado` y `solicitud_id` en `RolAsignado` y `RolRevocado`. Publica un evento nuevo, `ContrasenaRestablecida`.
- Agrega la recuperación de contraseña completa: API, páginas `/recuperar` y `/restablecer`, un link de un solo uso de 30 minutos, límites por IP y por email, y el envío del mail por el envío directo de notifications.
- Capacidades nuevas: `identity/password-recovery` e `identity/user-contacts`. Se modificaron `identity/role-management` e `identity/role-requests`.

**Decisiones:**
- Los contactos usan la ruta `/api/v1/users`, como el resto de identity. El cliente de notifications, que llama a `/api/v1/usuarios/{id}/contacto`, se actualiza en `etapa2-notifications-avisos-identity`.
- El token de recuperación es uno por cuenta: la tabla `token_recuperacion` tiene la cuenta como PK, y pedir otro link reemplaza al anterior. Solo se guarda el hash SHA-256. El consumo es atómico con `UPDATE ... RETURNING`, así dos usos simultáneos del mismo link no pueden ganar los dos.
- El pedido responde 202 con el mismo cuerpo exista o no la cuenta. Hay dos límites:
  - por IP: 10 por minuto, con 429;
  - por email: uno por minuto y 5 por hora. Al superarlo no se envía nada, pero la respuesta sigue siendo la misma.
- Si Redis no responde, los límites dejan pasar el pedido.
- Identity firma su propio token de servicio para llamar a notifications. La llamada tiene un timeout de 3 s y un reintento ante timeout, error de red o 5xx; los 4xx no se reintentan. Si el envío falla, el token se anula y la respuesta no cambia.
- Restablecer la contraseña cierra todas las sesiones abiertas y publica `ContrasenaRestablecida` en la misma transacción. Si la cuenta está inactiva, responde como un link inválido.
- `solicitud_id` también va en el `RolRevocado` del `customer` que se quita al aprobar, y en la asignación directa de un rol que tenía una solicitud pendiente.

**Problemas:**
- Al archivar, el requisito "Eventos de cambios de usuarios" superó los 500 caracteres y no pasaba `openspec validate --specs --strict`; la validación del change no lo había detectado en el bloque MODIFIED. Las reglas de `origen` y `solicitud_id` pasaron a un requisito nuevo, "Origen y solicitud en los eventos de usuarios", y se actualizaron tanto la spec principal como el delta archivado.
- Como el compose fija `name: ticketera`, la verificación desde un clon aparte corrió sobre los volúmenes locales. Se repitió con `-p tkverif` sobre volúmenes nuevos, y lo que había quedado en los volúmenes locales se limpió a mano: el usuario de prueba, la plantilla, los streams y la migración.
- Con notifications detenido, el pedido tarda unos 7 s en responder, por el timeout y el reintento.

## 2026-12-14 — etapa2-platform-redisinsight (Etapa 2)

**Resumen:** el `docker-compose.yml` suma RedisInsight (`redis/redisinsight:3.10.2`) como inspector
opcional del Redis local. Arranca solo con `docker compose --profile herramientas up -d --wait`,
escucha únicamente en `127.0.0.1:5540` (`REDISINSIGHT_PORT`) y trae la conexión `ticketera` al Redis
del compose. Sirve para mirar los streams y sus grupos de consumidores, la cola de notifications, los
locks, la caché con TTL y la memoria. Se modificó `platform/local-deployment`.

**Decisiones:**
- Perfil `herramientas` y no arranque por defecto: ningún servicio lo necesita, y la imagen no tiene
  autenticación y puede escribir en el Redis compartido.
- El puerto se publica solo en localhost, a diferencia de los demás contenedores.
- La licencia (SSPL / EULA) no se acepta por variable: cada persona la acepta en la interfaz.
- Versión fija de la imagen, como Mailpit. La conexión se carga con `RI_REDIS_*`, sin un JSON montado.

**Problemas:**
- El healthcheck con `localhost` daba `unhealthy`: dentro del contenedor resuelve a IPv6 y la app solo
  escucha en IPv4. Se usa `127.0.0.1`.
- La conexión precargada no aparecía: RedisInsight la crea recién al aceptar la EULA (está así en su
  código). Quedó en la spec y en el README.
- Para verificarlo con el stack local corriendo, el proyecto de prueba usó los puertos corridos por
  variables (`13001`, `18001`…).
- Las consultas de RedisInsight a internet fallan por TLS con el antivirus local; no afectan su uso.
## 2026-12-14 — etapa2-identity-limite-login-configurable (Etapa 2)

**Resumen:** el límite de login de identity, que estaba fijo en el código (30 intentos por IP por
minuto y 5 fallos por email en 15 minutos), se configura con `LOGIN_INTENTOS_POR_IP`,
`LOGIN_VENTANA_IP_SEGUNDOS`, `LOGIN_FALLOS_POR_EMAIL` y `LOGIN_VENTANA_EMAIL_SEGUNDOS`, con los
mismos valores por defecto. Desbloquea el stress test, cuya carga sale toda de una IP. Se modificó
`identity/sessions`.

**Decisiones:**
- El límite no se puede apagar: un `0` o un texto impiden que identity arranque. Para una carga grande
  se sube el valor.
- Se configuran también los fallos por email, aunque el stress test no los necesita, para que el
  requisito quede completo.
- El compose deja los valores actuales; el entorno del simulador define los suyos. Los límites de
  `oauth/token` y de la recuperación de contraseña siguen fijos.

**Problemas:**
- El test de 150 intentos simultáneos con 150 hilos agotaba el pool de conexiones del cliente de Redis
  del test. Se corre con 30 hilos que reparten los 150 intentos.

## 2026-12-14 — etapa2-platform-simulador-fase1 (Etapa 2)

**Resumen:** fase 1 del simulador de carga del stress test. El servicio nuevo `services/simulador`, con
Locust, genera navegación del catálogo y alta de usuarios solo por las APIs públicas:
- un visitante anónimo pide portada, páginas, búsquedas con términos del dataset y la disponibilidad de
  sales como detalle;
- un cliente nuevo se registra con emails `sim-<corrida>-…@example.com`, inicia sesión y consulta sus
  entradas.

Al terminar, la corrida evalúa los umbrales de p95 y de errores y fija el código de salida. Corre con la
interfaz web de Locust o sin interfaz, con CSV y HTML por corrida, en un entorno separado (perfil
`simulador`, proyecto `ticketera-sim`). Se agregó la spec `platform/load-simulator`.

**Decisiones:**
- El detalle de un evento es la disponibilidad pública de sales, porque el detalle de catalog pide
  `admin` o `catalog:reader`.
- La lógica de los escenarios va fuera de Locust, para testearla con un cliente HTTP falso.
- Protección del entorno de trabajo:
  - el entrypoint exige `SIM_ENTORNO=simulador`, que solo define `simulador.env.example`;
  - ese archivo fija `COMPOSE_PROJECT_NAME=ticketera-sim`, que le gana a `name: ticketera`.
- El estado para el dashboard, las compras y la comparación de caché quedan para changes siguientes.

**Problemas y hallazgos:**
- Arrancar justo después de cargar eventos dio 404 en el detalle: sales copia los eventos de catalog cada
  60 s. Se documentó esperar un minuto.
- Con 100 registros en unos 2 s, todos superaron los 10 s de timeout aunque identity creó las cuentas:
  el hash Argon2 satura identity. Queda para el informe del stress test.
- `cargar-eventos --eventos 200` cargó 31 eventos. Queda para revisar en el cargador.
- Locust ya antepone la operación al motivo de una falla: el motivo quedó solo con el código HTTP.


## 2026-12-14 — etapa2-platform-dashboard-central (Etapa 2)

**Resumen:** servicio nuevo `services/dashboard` (N = 7, interfaz :3007 y API :8007), solo para `admin`.
Muestra en una página si cada servicio está disponible, sus dependencias (PostgreSQL, Redis), los
indicadores que publica y el estado del mail simulado. El paquete nuevo `ticketera-estadisticas` define el
contrato de `GET /api/v1/estadisticas` que cada servicio va a publicar. Se agregaron las specs
`platform/service-statistics` y `dashboard/status-panel`, y la entrada "Dashboard" del menú quedó
habilitada.

**Decisiones:**
- El dashboard no tiene base ni Redis propios. Consulta en vivo y en paralelo:
  - el `/health/ready` de cada servicio;
  - las estadísticas, con el token de servicio del cliente `dashboard` (`<servicio>:stats_reader`);
  - el `/readyz` de Mailpit.
- Un servicio sin la ruta de estadísticas (404) sigue disponible: solo sus indicadores dicen
  "todavía no publica estadísticas". Ninguno la publica todavía; cada servicio la suma en su change.
- Caché de 25 s por servicio y consulta, con una sola consulta en curso por clave. "Refrescar" la ignora
  y la página se actualiza sola cada 30 s durante dos horas como máximo.
- Los servicios del panel salen de `DASHBOARD_SERVICIOS` (`nombre=url`): sumar uno no cambia código.
- Puertos 3007/8007, porque 3006/8006 son de recommendations.

**Problemas y hallazgos:**
- Con sales detenido, el motivo es `timeout` y no "error de conexión": Docker tarda en resolver el nombre
  de un contenedor detenido. El README acepta los dos.
- Con los puertos corridos, el login falla si `AUTH_ALLOWED_ORIGINS` no incluye los orígenes 1300x.
- `service/platform` incluye `recommendations` en el compose, pero su carpeta todavía no está en esa rama:
  el `up --build` completo falla. La verificación levantó solo los servicios necesarios.

## 2026-12-14 — etapa2-identity-estadisticas (Etapa 2)

**Resumen:** identity es el primer servicio que publica `GET /api/v1/estadisticas` con el contrato de
`ticketera-estadisticas`. El dashboard ya muestra sus indicadores:
- usuarios activos y desactivados;
- la tabla de usuarios activos por rol;
- las solicitudes de roles pendientes;
- los eventos del outbox sin publicar.

Se agregó la spec `identity/service-statistics`.

**Decisiones:**
- Autorización estricta: `identity:stats_reader` solo vale en un token de servicio, y `admin` o
  `identity:admin` solo en uno de usuario. Con `require_roles(..., servicios=True)`, una persona a la que
  le asignaran el rol de lectura podría ver las estadísticas. El README de `ticketera-estadisticas` ahora
  recomienda esta forma.
- La salud usa los mismos chequeos que `/health/ready`, movidos a `api/dependencias.py`:
  - con la base y Redis disponibles, `ok`;
  - con Redis caído, `degradado`, con indicadores;
  - con la base caída, 200 con salud `caido` y sin indicadores.
- Los conteos se hacen en cada pedido, sin caché en identity: el dashboard ya guarda la respuesta 25 s.
- La rama salió de `dev`, porque `service/identity` no tenía el paquete; se sincronizó con el PR #259.

**Problemas y hallazgos:**
- Un escenario de la spec ponía `customer` y `event_owner` en la misma cuenta, cuando son excluyentes.
  Se corrigió.
- En `dev`, `recommendations` queda `unhealthy`: el healthcheck del compose consulta `/api/v1/health` y
  el servicio expone `/health`. Queda para un change de platform.
- Con Redis detenido, identity responde `degradado` en unos 4 s, porque Docker resuelve lento el nombre
  del contenedor detenido. El dashboard corta a los 3 s y lo muestra con `timeout`, y pedir un token de
  servicio sin Redis también es lento. Queda para un change de platform: subir el timeout del dashboard
  o hacer que el limitador de identity falle rápido.
## 2026-12-14 — etapa2-platform-recommendations-healthcheck (Etapa 2)

**Resumen:** `recommendations` deja de quedar `unhealthy`: su healthcheck del compose pasa a
`curl -fsS http://localhost:8006/health/ready`, como el de los demás servicios. Antes consultaba
`/api/v1/health`, una ruta que no existe, y `docker compose up --wait` terminaba con código 1. Además,
`recommendations` se suma al panel del dashboard:
- `DASHBOARD_SERVICIOS` lo incluye en el compose, en `.env.example` y en el valor por defecto;
- el cliente `dashboard` recibe `recommendations:stats_reader`.

La spec `dashboard/status-panel` suma el requisito "Todos los servicios del compose en el panel".

**Decisiones:**
- El healthcheck usa `/health/ready`, que controla la base, y no `/health`.
- Recommendations se suma solo por configuración, sin cambiar su código. Hasta que publique estadísticas,
  el panel muestra su salud y `postgres`, porque su `ReadyOut` no informa `redis`.

**Problemas y hallazgos:**
- Lo encontró la verificación en Docker de `etapa2-identity-estadisticas`.
- El primer `up` de la verificación falló por DNS al bajar `psycopg-binary` desde PyPI. El reintento anduvo.
- Con `recommendations` detenido, el panel lo muestra con `timeout`, por la resolución DNS lenta de
  Docker. Lo trata `etapa2-platform-dashboard-timeout`.

## 2026-12-14 — etapa2-platform-dashboard-timeout (Etapa 2)

**Resumen:** el plazo por defecto de cada consulta del dashboard pasa de 3 s a 6 s. El token de servicio
se pide antes de consultar las estadísticas, con su propio plazo, `DASHBOARD_TOKEN_TIMEOUT_SEGUNDOS`
(10 s), que no se descuenta del de cada servicio. Con Redis detenido, los servicios ahora aparecen
disponibles y `degradado` en lugar de no disponibles por `timeout`. Se modificó el requisito "Servicios
no disponibles" de `dashboard/status-panel`.

**Decisiones:**
- Seis segundos cubren los ~4 s que tarda Docker en resolver el nombre de un contenedor detenido. El
  timeout de Redis de cada servicio no cubre ese paso.
- El token se pide en `FuenteHttp` con `asyncio.wait_for` y su plazo propio. El proveedor ya lo guarda y
  serializa los pedidos: las consultas simultáneas de los seis servicios piden un solo token.
- Se descartó acelerar el limitador de identity o la resolución DNS: lo primero sería un change de
  identity y lo segundo es propio del entorno.

**Problemas y hallazgos:**
- Lo encontró la verificación en Docker de `etapa2-identity-estadisticas`.
- El build de la verificación falló dos veces por la red: el DNS de PyPI y un timeout bajando `granian`.
  El tercer intento anduvo.
- En Docker, con Redis detenido y sin token guardado, el panel respondió en 5,5 s, con los cinco
  servicios que usan Redis `degradado` y sin indicadores por `timeout`.

## 2026-12-14 — etapa2-catalog-localidad-estructurada (Etapa 2)

**Resumen:** localidad opcional en el evento, filtros de ciudad, provincia y tipo en el
listado, y adaptación de la carga del dataset. Se actualizó `catalog/event-catalog`.
**Decisiones:** backfill conservador y compatibilidad para eventos sin localidad.
**Problemas:** una dirección histórica no identifica necesariamente la ciudad; lo no
inferible queda sin completar. Integraciones #246 y #257.

## 2026-12-14 — etapa2-sales-recommendations-contratos (Etapa 2)

**Resumen:** se agregó `sales/recommendations-data`: historial de compras confirmadas
y vendidos por evento.
**Decisiones:** agregados SQL de tickets válidos y órdenes pagadas, solo para el cliente
con el rol debidamente autorizado; sin acceso directo a la base de Sales. Integración #252.
**Problemas:** las recomendaciones ya cacheadas se actualizan por TTL después de una compra.

## 2026-12-14 — etapa2-recommendations-servicio-base (Etapa 2)

**Resumen:** sexto microservicio, schema propio, preferencias y vistas deduplicadas;
se agregó `recommendations/preferences`.
**Decisiones:** persistencia propia y cliente de servicio de Identity; UI propia en 3006
y API en 8006. Integraciones #254, #257 y #269.
**Problemas:** el correctivo #269 completó el aprovisionamiento desde `.env.example` y
alineó el puerto interno de la UI con el entrypoint.

## 2026-12-14 — etapa2-recommendations-motor (Etapa 2)

**Resumen:** tres estrategias deterministas en `recommendations/engine`, con variantes
anónima y autenticada y motivos derivados de señales observables.
**Decisiones:** ponderaciones normalizadas por señal disponible, consumo de Catalog y
Sales por API y exclusión de eventos comprados o con venta cerrada. Ver ADR-0005.
**Problemas:** la evaluación offline es sintética; no acredita precisión con usuarios reales.

## 2026-12-14 — etapa2-recommendations-cache (Etapa 2)

**Resumen:** caché de candidatos, vendidos y resultados, estadísticas, invalidación y
fallback. Se agregó `recommendations/cache` y se amplió `recommendations/engine`.
**Decisiones:** TTL de 60 s por defecto, invalidación por preferencias/vista, y último
barrido de Catalog utilizable hasta 300 s. No se cachean resultados parciales como normales.
**Problemas:** HTTP 200 en 27,56 s con Redis detenido; otro intento agotó 22 s. No se
considera acotada la latencia degradada. Ver ADR-0003.

## 2026-12-14 — etapa2-catalog-recomendaciones-ui (Etapa 2)

**Resumen:** nueva spec `catalog/landing-recommendations` para la integración de la
landing, el filtro de localidad, preferencias y el registro de vistas.
**Decisiones:** la landing consume el motor en servidor, muestra motivos sin puntajes y
se mantiene usable si el motor no responde. Integración #267 (#263 en Catalog).
**Problemas:** el layout móvil y sus controles forman parte de la spec; no se repitieron
las verificaciones visuales históricas en el cierre documental.

## 2026-12-14 — etapa2-catalog-sales-inventario-directo (Etapa 2)

**Resumen:** se actualizó el alcance HTTP de `catalog/event-contract` y
`sales/inventory-sync`: Sales sincroniza el inventario por ID tras un aviso y mantiene
la reconciliación periódica por listado.
**Decisiones:** se reutiliza el endpoint autenticado de Catalog, sin agregar índices ni
fallback al escaneo en la consulta individual.
**Problemas:** Redis Streams, outbox transaccional y versionado incremental de eventos
siguen pendientes de alineación; `version_evento: 1` no implementa versionado.

## 2026-12-14 — Validación integrada de Recommendations (Etapa 2)

**Resumen:** en `91e3ced0dbd951380bb48bd4c10584d40aa454f7` pasaron 5.018 pruebas,
sin fallos, errores ni omitidas; también lock, Ruff, OpenSpec estricto y Compose.
**Decisiones:** entorno aislado para probar navegación, preferencias y vistas, compra
simulada, contratos HTTP, filtros, caché, degradación y recuperación.
**Problemas:** degradación lenta sin Redis y evaluación de calidad sintética. Ver
[evidencia y limitaciones](validacion-recommendations-etapa2.md). No es un cierre de
etapa en `main` ni un tag de entrega.

## 2026-12-14 — etapa2-platform-ui-estadisticas (Etapa 2)

**Resumen:** la tarjeta de estado de un servicio, sus vistas y el formato de valores y horas
pasan del dashboard a `ticketera_ui.estadisticas`. Nueva spec `platform/statistics-ui`.
**Decisiones:** el dashboard usa los componentes compartidos sin cambios visibles; el paquete
suma la dependencia `ticketera-estadisticas`. Prepara `etapa2-identity-mini-dashboard`.
**Problemas:** ninguno; la comparación visual antes y después no mostró diferencias.

## 2026-12-14 — etapa2-notifications-estadisticas (Etapa 2)

**Resumen:** notifications publica `GET /api/v1/estadisticas` con el contrato de `ticketera-estadisticas`
y el dashboard muestra sus indicadores:
- envíos pendientes;
- el pendiente más antiguo, en minutos;
- enviados y fallidos de las últimas 24 h;
- la tabla por canal (`email` y `sms`).

Además de `postgres` y `redis`, informa `smtp`, `sms` e `identity` según su circuit breaker. La salud
queda así:
- `caido` con la base caída: responde 200 sin indicadores;
- `degradado` con Redis caído o un circuito abierto;
- `ok` en los demás casos.

Pueden leerla el token de servicio con `notifications:stats_reader` y los usuarios con `admin` o
`notifications:admin`. Se agregó la capability `notifications/service-statistics`.

**Decisiones:**
- La ventana de 24 h se mide por `creada_en`, porque tiene índice y la tabla no guarda la fecha de la
  falla. Los pendientes se cuentan todos, sin importar la fecha.
- El estado de los circuitos se lee de los breakers en Redis. Sin Redis no se lee: se informa "sin datos
  del circuito", porque pybreaker devolvería `closed` como si lo supiera y la lectura sumaría otra espera
  de Redis.
- El circuito no prueba la conexión al SMTP. Refleja las entregas reales, y el panel ya consulta Mailpit
  directamente.
- La autorización estricta se repite en notifications, igual que en identity, en lugar de moverla a
  `ticketera-estadisticas`, que es solo el formato.

**Problemas y hallazgos:**
- El primer build de la verificación se colgó unos 20 minutos en el `reflex export` de recommendations.
  El reintento anduvo.
- En el entorno de verificación se cambió por error `NOTIFICATIONS_SMTP_PORT`, que es el puerto SMTP
  interno y no uno publicado, y las entregas fallaron. Al quitarlo, la verificación pasó entera.
- Al levantar Mailpit después de abrir el circuito, la cola tardó unos 70 s en vaciarse: cada envío
  espera su reintento con backoff. El README dice "uno o dos minutos".
- El paso 26 del README raíz tenía un párrafo duplicado del merge de #265 y #266. Se reescribió.

## 2026-12-14 — etapa2-identity-mini-dashboard (Etapa 2)

**Resumen:** identity suma `/admin/estado`, su mini dashboard para `admin` e `identity:admin`, con la
tarjeta compartida de `ticketera-ui` y un botón "Refrescar", y un link "Estado del servicio" en
`/admin/usuarios`. Se amplió `identity/service-statistics`.
**Decisiones:** la ruta de estadísticas y la página calculan el estado con la misma función
(`identity.presentation.estado`) y el mismo contenedor, sin HTTP; los chequeos de base y Redis reciben
el `Container`. Sin refresco automático ni entrada en el menú.
**Problemas:** ninguno. En Docker la tarjeta quedó igual a la del panel central, el `identity:admin` la
ve sin acceso al panel (403) y "Refrescar" sumó el registro nuevo.

## 2026-12-14 — Corrección: token de servicio de sales para catalog (Etapa 2)

**Resumen:** sales ya no se queda sin token de servicio para consultar a catalog cuando identity no
responde en el primer uso del cliente. Antes, ese cliente sin token quedaba guardado hasta reiniciar
sales, y cada aviso de publicación de catalog terminaba en 502.

**Decisiones:**
- Sin token, el cliente se devuelve sin guardarlo: el listado público sigue funcionando y la llamada
  siguiente vuelve a pedir el token. El proveedor ya espacia los reintentos (5 s), así que identity no
  recibe una ráfaga.
- No se agregó una dependencia de sales sobre identity en `docker-compose.yml`: el arreglo cubre
  también una caída de identity con el sistema en marcha.

**Problemas y hallazgos:**
- Apareció al verificar `etapa2-catalog-contrato-eventos-a-etapa3` desde un clon limpio. Se reprodujo
  en Docker: se arrancó sales con identity detenido y luego se levantó identity. Con el arreglo, el
  aviso siguiente respondió 200 y el evento llegó a sales.

## 2026-12-14 — etapa2-recommendations-cache-sin-redis (Etapa 2)

**Resumen:** con Redis caído, recommendations responde en menos de 2 s, que es el objetivo obligatorio
de la decisión Q3 del cierre de la Etapa II (antes: 27,56 s y otra solicitud que llegó al timeout de
22 s). Cada operación de la caché tiene un plazo total, el breaker pasa a ser un corte con una sola
prueba, los contadores viajan con la lectura y las escrituras no se esperan. Se modificó el requisito
"Caché compartida de candidatos y agregados" de `recommendations/cache`.

**Decisiones:**
- Se copió el patrón de sales (`CorteDeCache` y `EjecutorConPlazo`): los timeouts del socket no cubren
  la resolución del nombre `redis`, que con el contenedor detenido tarda segundos.
- La lectura y su contador son un script de Lua (`GET` + `INCR`); antes había un `INCR` aparte en cada
  lectura, que esperaba su timeout aunque el breaker estuviera abierto.
- `ProveedorConCache` y `VentasConCache` leen con `asyncio.to_thread`; antes bloqueaban el event loop
  y las solicitudes simultáneas se encolaban.

**Problemas y hallazgos:**
- Medido en Docker con 10 solicitudes simultáneas a `GET /api/v1/recommendations`, en rondas. Código
  anterior: con Redis detenido, ninguna respondió en 60 s; con Redis pausado, entre 14 y 22 s y algunas
  con 503. Con el cambio: máximo 1,09 s con Redis detenido y 0,45 s con Redis pausado, las demás rondas
  en unos 0,3 s, y al volver Redis la caché se recupera sola.

## 2026-12-14 — etapa2-catalog-contrato-eventos-a-etapa3 (Etapa 2)

**Resumen:** el contrato asíncrono de eventos de catalog pasa a la Etapa III: Redis Stream
`catalog.evento`, outbox transaccional, orden, entrega al menos una vez y versionado. Se quitaron sus
seis requisitos de `catalog/event-contract`. La spec describe ahora lo entregado en la Etapa II: la
consulta individual `GET /api/v1/events/{evento_id}`, con `version_evento` fijo en `1`. Se actualizaron
`docs/arquitectura.md`, `docs/sales/modelo-de-datos.md` y el issue 11 de `.scratch`. Además, el issue I4
de catalog (borrador ante el vencimiento de la sesión) quedó verificado con Playwright y cerrado.

**Decisiones:**
- Q6 del cierre de la Etapa II. El enunciado no pide el contrato asíncrono de catalog en la Etapa II, y
  la comunicación asíncrona ya está cubierta por los streams de identity, payments y notifications.
- `version_evento` queda como requisito propio y se mantiene en la respuesta para no cambiar el
  contrato HTTP. El Purpose de la spec se reescribió a mano.

**Problemas y hallazgos:**
- La validación estricta marcó como demasiado largo el requisito de la consulta, así que
  `version_evento` pasó a un requisito separado.
- En la verificación con Docker desde un clon limpio, el aviso de catalog a sales respondió 502: sales
  guardaba su cliente de catalog sin token si identity no atendía en el primer uso. Se corrige aparte,
  en sales.

## 2026-12-14 — etapa2-catalog-cache-listado (Etapa 2)

**Resumen:** el listado público de eventos (`GET /api/v1/events`, la landing y el polling de sales) se
lee de Redis con la clave `catalog:cache:eventos:v<N>:<parámetros>` y TTL de 60 s. Publicar sube la
versión del catálogo antes de avisar a sales. La respuesta lleva `Cache-Control: public, max-age=10`, y
hay interruptor (`CATALOG_CACHE_HABILITADA`) y estadísticas (`GET /api/v1/cache/estadisticas`). Cierra
el issue 02 de `.scratch/estrategia-de-cache`, obligatorio para cerrar la Etapa II (decisión Q2). Se
agregó la capacidad `catalog/listing-cache`.

**Decisiones:**
- Se cachea el `ResultadoListado` del caso de uso y no la respuesta HTTP, porque la landing usa el caso
  de uso directo.
- La lectura es un solo viaje a Redis (script de Lua): versión, copia y contador. La escritura usa la
  versión leída, así que una página escrita durante una publicación queda en la versión vieja y nadie
  la lee.
- La base de la caché (`CorteDeCache` y `EjecutorConPlazo`) es copia de la de sales, para que el PR toque
  solo catalog. Los contadores del endpoint se leen de Redis, como en sales.

**Problemas y hallazgos:**
- Un `tests/unit/conftest.py` tapaba al de integración (`from conftest import run_migrations`); se
  sacó y los helpers de los tests unitarios apagan la caché explícitamente.
- Las escrituras en segundo plano de un test podían caer en Redis después de que el siguiente lo
  vaciara. Los tests de integración existentes usan el container sin caché, y los de caché esperan sus
  escrituras.
- En Docker, sales arrancado a la par de identity guardó su cliente de catalog sin token y la consulta
  del evento recién publicado dio 401. Es un comportamiento previo de sales: reiniciado sales, la
  publicación se sincronizó. No se cambió en este change.
- Medido en Docker con 30 lecturas seguidas de la primera página: p50 16 ms con caché. Con Redis
  detenido o pausado, el listado respondió 200 desde la base, con 5 errores contados y los contadores
  del endpoint en `null`.

## 2026-12-15 — Cierre de la Etapa 2

**Resumen:** la Etapa II cierra con el tag `etapa-2` sobre `main`. Incluye 44 changes archivados:

- platform: `config-integracion-catalog-sales`, `dataset-eventos`, `dataset-fuentes`,
  `db-init-eventos`, `dashboard-central`, `dashboard-timeout`, `recommendations-healthcheck`,
  `redisinsight`, `simulador-fase1` y `ui-estadisticas`;
- identity: `customer-minimo`, `nombres-redis`, `notificaciones`, `limite-login-configurable`,
  `estadisticas` y `mini-dashboard`;
- catalog: `gestion-sectores-asientos`, `layouts-y-publicacion`, `contrato-eventos`,
  `localidad-estructurada`, `recomendaciones-ui`, `sales-inventario-directo`, `cache-listado` y
  `contrato-eventos-a-etapa3`;
- sales: `layout-catalog`, `reserva-invitado`, `checkout-invitado`, `compra-confirmada`,
  `cache-disponibilidad`, `mis-entradas-visual`, `compra-visual`, `entrada-visual` y
  `recommendations-contratos`;
- payments: `checkout-invitado` y `nombres-redis`;
- notifications: `cola-plantillas`, `plantillas-compra`, `nombres-redis`, `avisos-identity` y
  `estadisticas`;
- recommendations: `servicio-base`, `motor`, `cache` y `cache-sin-redis`.

Todos con el prefijo `etapa2-<servicio>-`. Con la release, catalog, identity, notifications, payments,
sales y `ticketera-ui` pasan a 0.3.0, y dashboard, recommendations, simulador,
`ticketera-estadisticas` y `ticketera-eventos-ar` a 0.2.0, con sus tags `<componente>-vX.Y.Z`.
`ticketera-assets` y `ticketera-auth` siguen en 0.2.0, y `ticketera-dbtools` y `ticketera-logging`, en
0.1.0.

**Decisiones:**
- La comparación con y sin caché cierra con una corrida por modo. Cumple el criterio (0 errores y
  aciertos en las dos cachés). El detalle está en
  [`validacion-cache-etapa2.md`](validacion-cache-etapa2.md).
- Pasan a la Etapa III: el contrato asíncrono de eventos de catalog; la solicitud del rol `event_owner`
  desde catalog; el login con Google y Microsoft; las compras simuladas con competencia por butacas y el
  informe del stress test; las estadísticas de catalog, sales, payments y recommendations, con el
  dashboard del owner y los demás mini dashboards; los UUID de la semilla demo; y las cortesías.
- Las versiones se calculan desde el tag `etapa-1` (`semver.py --desde etapa-1`). Los tags `-v0.2.0`
  están sobre el merge de `main`, que no es parte del historial de `dev`, y sin esa opción el script
  vuelve a contar los commits de la Etapa I.

**Problemas:**
- Con las dos cachés encendidas, la latencia fue mayor que con la de catalog sola, en las dos corridas
  hechas. No se encontró la causa; queda para la Etapa III. `cache.ps1 -OrdenInvertido` permite
  repetir la comparación con los modos al revés.
- Ninguno al levantar: desde un clon limpio de `dev` (`239dcb5`) se construyeron las imágenes de a una,
  como indica el README para equipos con poca memoria, y `docker compose up --wait` dejó sanos todos
  los servicios.
