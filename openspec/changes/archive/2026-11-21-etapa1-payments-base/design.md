# Design

## Context

identity (`etapa1-identity-auth`) fijó la forma de un microservicio de la Ticketera: app Reflex
0.11 con la API FastAPI montada por `api_transformer`, capas DDD, contenedor perezoso, frontend
compilado en el build y servido por granian en el puerto de la interfaz, y backend con
`reflex run --backend-only` en el puerto de la API. `etapa1-platform-assets` agregó los assets
compartidos. `payments` (N = 4) es uno de los tres servicios nuevos de la Etapa I (catalog,
sales y payments) y este change crea solo su base.

## Goals / Non-Goals

**Goals:**
- Que `payments` levante con `docker compose up --build`, con su schema, migraciones,
  healthchecks y Swagger.
- Comprobar de punta a punta que valida los tokens de identity, en la API y en una página.
- Dejar la estructura DDD lista para los changes de dominio.

**Non-Goals:**
- Reglas de negocio, tablas de dominio, eventos y mockups de `payments` (changes de dominio).
- Componentes de interfaz compartidos entre servicios.

## Decisions

### 1. Misma forma que identity

Se repite la estructura de identity (capas, `container.py` perezoso, `settings.py`,
`frontend_server.py`, Dockerfile y `entrypoint.sh`) para que todos los servicios se lean igual.
Se evaluó extraer un paquete compartido con el arranque y los healthchecks, pero el código
repetido es corto y cada servicio va a divergir en sus dependencias de readiness; se revisará
cuando haya cuatro servicios con dominio.

### 2. `GET /api/v1/sesion` como comprobación de la autenticación

El servicio todavía no tiene recursos propios, pero tiene que validar los tokens de identity
desde el primer día. Un endpoint que devuelve el `Principal` permite verificarlo con curl y con
Swagger, y cubre los casos 401 y 503 de `ticketera-auth`. Se mantiene cuando lleguen los
endpoints de dominio, porque sirve para diagnosticar la sesión.

### 3. Un único proveedor de claves por proceso

`Container.key_provider` crea un `JwksKeyProvider` que comparten el `JwtAuthenticator` de la API
y el `TokenValidator` de las páginas, así hay un solo caché y un solo single-flight de consultas
al JWKS por proceso. En los tests se inyecta un `StaticKeyProvider`.

### 4. Página inicial que exige sesión

La página `/` usa `resolve_page_session` sin roles requeridos: demuestra el inicio de sesión
único entre interfaces (el usuario entra en identity y llega a `payments` con la misma cookie). Los
changes de dominio decidirán qué páginas son públicas.

### 5. Arranque independiente de identity

El contenedor no declara `depends_on` sobre identity: el JWKS se consulta recién al validar el
primer token y, si identity no responde, `ticketera-auth` devuelve 503 en la API y la página
muestra un aviso. Así cada servicio se puede desplegar y reiniciar por separado. La readiness
solo mira la base y Redis, que son dependencias propias.

### 6. Migración inicial escrita a partir de la de identity

La única tabla del servicio es `log_entry` (de `ticketera-logging`), idéntica a la de identity,
así que la migración inicial reproduce esa parte de la migración generada por
`reflex db makemigrations` en identity. Los changes de dominio generarán las siguientes con
`reflex db makemigrations`.

### 7. Puertos 3004 y 8004

Siguen la convención N: interfaz `300N` y API `800N`, con N = 1 identity, 2 catalog, 3 sales y
4 payments. Los orígenes `:3001` a `:3009` ya están permitidos por defecto en
`AUTH_ALLOWED_ORIGINS`, así que el logout desde la interfaz de `payments` funciona sin
configuración extra.

### 8. Imagen sin bytecode precompilado

Al verificar desde un clon limpio, `docker compose up --build` falló porque BuildKit se cortaba
(`rpc error: ... EOF`) cuando identity y catalog se construían a la vez, justo después de
`uv sync`: la compilación de bytecode de uv usa un proceso por CPU y, en paralelo con otro build,
tira abajo BuildKit en una máquina con 8 GB para Docker. Construida sola, cada imagen termina
bien, y sin compilación las dos juntas también. El Dockerfile de `payments` usa
`UV_COMPILE_BYTECODE=0`: Python compila cada módulo la primera vez que lo importa, con un costo
despreciable en el arranque.

### 9. Build de a una imagen como alternativa documentada

Con payments, `docker compose up --build` construye cuatro imágenes Reflex a la vez. En la PC
de desarrollo eso reinicia la VM de Docker aun sin bytecode precompilado, y
`COMPOSE_PARALLEL_LIMIT=1` no lo evita (Compose 5.7 sigue construyendo en paralelo, con y sin
bake). Se eligió documentar en el `README.md` la alternativa de construir las imágenes de a una
y levantar con `docker compose up --wait`. Se descartó, por ahora, una imagen base común: baja
la carga de `uv sync`, pero los cuatro `reflex export` seguirían en paralelo.

## Risks / Trade-offs

- [Código repetido entre servicios] → aceptado por ahora (decisión 1).
- [La página exige sesión aunque el servicio vaya a tener partes públicas] → se ajusta en los
  changes de dominio.

## Migration Plan

Servicio nuevo, sin datos previos. `db-init` crea el schema al levantar el sistema. Rollback:
revertir el commit y borrar el schema con `ticketera-db deprovision payments --yes`.

## Open Questions

- El Dockerfile de identity todavía precompila el bytecode, y alcanza con que una sola imagen lo
  haga para que el build en paralelo falle. Corregirlo toca otro microservicio, así que queda
  para un change de identity (o una excepción acordada).
