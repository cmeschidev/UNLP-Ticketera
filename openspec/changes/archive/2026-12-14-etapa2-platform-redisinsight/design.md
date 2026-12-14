# Design

## Context

- El Redis del compose (`redis:7-alpine`) es compartido. Corre con `--maxmemory 512mb` y
  `noeviction` (ADR-0003), y los nombres de sus claves siguen ADR-0004: `<servicio>:<cosa>` para las
  claves internas y `<dominio>.<agregado>` para los streams de eventos.
- Mailpit ya es una herramienta de desarrollo dentro del compose, pero arranca siempre porque
  notifications lo necesita para entregar los mails. RedisInsight, en cambio, ningún servicio lo
  necesita.
- La imagen oficial es `redis/redisinsight`. La versión estable al escribir esto es la `3.10.2`.
  - Escucha en el puerto 5540 y guarda sus datos en `/data`.
  - Corre como el usuario 1000.
  - Su estado se consulta en `/api/health/`.
  - Acepta variables `RI_REDIS_*` para precargar conexiones.
  - No tiene autenticación.

## Goals / Non-Goals

**Goals:**
- Inspeccionar claves, streams, grupos de consumidores, TTL y memoria del Redis local desde el
  navegador, sin instalar nada fuera de Docker.
- Que no cambie nada para quien no lo usa: ni el arranque por defecto, ni los tiempos, ni la memoria.

**Non-Goals:**
- No reemplaza al servicio de dashboard de la Etapa II, que publica estado y estadísticas para el
  admin.
- No va en entornos compartidos ni en el entorno del stress test.
- No es una herramienta para operar datos: no se documenta cómo editar ni borrar claves.
- No suma inspectores de PostgreSQL (como pgAdmin); eso sería otro change.

## Decisions

### D1. Perfil `herramientas`, no arranque por defecto

El servicio lleva `profiles: ["herramientas"]`.
- `docker compose up --build --wait`, que es el comando del README y de la spec "Arranque completo
  con un solo comando", no lo crea.
- `docker compose --profile herramientas up -d --wait` lo suma al sistema que ya está corriendo.

*Alternativa descartada:* que arranque siempre, como Mailpit. Agrega una imagen más a la descarga
del clon limpio, que ya es lenta, y deja abierta una interfaz sin autenticación que puede escribir en
el Redis compartido aunque nadie la use.

*Alternativa descartada:* un `docker-compose.override.yml` o un archivo aparte. Son dos archivos que
mantener, y `-f` hay que recordarlo. El perfil vive en el mismo archivo y Compose lo entiende sin más.

### D2. Versión fija de la imagen

Se usa `redis/redisinsight:3.10.2`, igual que Mailpit tiene `axllent/mailpit:v1.33.1`. Con `latest`,
dos clones del mismo commit podrían levantar versiones distintas. Para actualizarla se cambia el tag
en un PR.

### D3. Conexión precargada por variables de entorno

```yaml
environment:
  RI_REDIS_HOST: redis
  RI_REDIS_PORT: "6379"
  RI_REDIS_ALIAS: ticketera
```

RedisInsight crea esa conexión al arrancar. Según su documentación, si arranca sin esas variables
también la quita, así que la conexión siempre coincide con el compose y no se duplica al reiniciar.

*Alternativa descartada:* `RI_PRE_SETUP_DATABASES_PATH` con un JSON exportado. Agrega un archivo
montado y su formato lo define la herramienta. Con una sola conexión alcanzan las variables.

### D4. Puerto publicado solo en `127.0.0.1`

```yaml
ports:
  - "127.0.0.1:${REDISINSIGHT_PORT:-5540}:5540"
```

Los demás contenedores publican en todas las interfaces. Este no, porque cualquiera en la red podría
borrar claves del Redis (D1). Desde el host, `localhost:5540` funciona igual.

### D5. Licencia: no se acepta por variable

RedisInsight tiene licencia SSPL y una EULA. La variable `RI_ACCEPT_TERMS_AND_CONDITIONS` la acepta
sin mostrarla, y aceptar la licencia en nombre de cada persona que clone el repo no le corresponde al
compose. Por eso no se define, y la interfaz pide aceptar los términos la primera vez con un volumen
nuevo.

La documentación lista `true` como valor por defecto de esa variable en Docker. Verificado con
`3.10.2` y un volumen nuevo: sin definirla, `GET /api/settings` devuelve `agreements: null` y
`acceptTermsAndConditionsOverwritten: false`, así que la interfaz pide aceptar. No hace falta
definirla en `false`.

Además, RedisInsight crea la conexión precargada (D3) recién cuando se acepta la EULA: hasta
entonces la lista de conexiones está vacía.

### D6. Datos en un volumen propio

El volumen `redisinsight` se monta en `/data` y guarda las preferencias, la licencia aceptada y la
historia de Workbench. Verificado con Compose 5.8: tanto `docker compose down -v` (el reset del README, sin el perfil) como
`docker compose --profile herramientas down -v` borran el contenedor y el volumen.

### D7. Healthcheck sobre `/api/health/`

El contenedor queda `healthy` cuando `GET http://127.0.0.1:5540/api/health/` responde 200. Así
`--wait` espera de verdad y `depends_on` sobre `redis` con `condition: service_healthy` sigue la
convención del compose.

La imagen está basada en Alpine y trae `wget` (BusyBox), que es lo que usa el healthcheck. Va
`127.0.0.1` y no `localhost`, porque dentro del contenedor `localhost` resuelve primero a IPv6 y la
app solo escucha en IPv4.

### Compose resultante

| Contenedor | Imagen | Puerto | Healthcheck | Volumen | Perfil |
|---|---|---|---|---|---|
| `redisinsight` | `redis/redisinsight:3.10.2` | `127.0.0.1:${REDISINSIGHT_PORT:-5540}` → 5540 | `wget` a `127.0.0.1:5540/api/health/` | `redisinsight:/data` | `herramientas` |

- **Datos demo:** ninguno. Muestra lo que ya hay en Redis.
- **Microservicios y contratos:** no se toca ningún bounded context, agregado, evento ni API. Tampoco
  hay roles nuevos: la herramienta no usa la autenticación de identity. Es un cliente más de Redis
  dentro de la red del compose y su acceso se limita por D4.

## Risks / Trade-offs

- **Se pueden modificar o borrar claves del Redis compartido:** un `DEL` sobre un lock de butaca o un
  stream rompe el estado local. → Solo es local (D4), arranca solo si se pide (D1) y el README lo
  presenta como herramienta de lectura. `docker compose down -v` deja todo limpio.
- **Memoria:** sus consultas (por ejemplo el análisis de memoria) corren contra el Redis de 512 MB
  sin desalojo, pero solo leen. Si hubiera presión de memoria, se baja el perfil.
- **Licencia SSPL:** se usa sin modificar y no se distribuye, así que no afecta al código del
  proyecto. → D5: cada persona acepta los términos.
- **Telemetría:** según el README de RedisInsight es opcional y se elige en la misma pantalla de los
  términos. → No se activa desde el compose.
- **El puerto 5540 ocupado:** se cambia con `REDISINSIGHT_PORT`, como el resto de los puertos.

## Migration Plan

- **Despliegue:** mergear y, para usarlo, `docker compose --profile herramientas up -d --wait`.
  Quien no lo levante no ve ningún cambio.
- **Rollback:** revertir el commit. Si alguien lo levantó, `docker volume rm ticketera_redisinsight`
  borra su volumen.

## Open Questions

- ¿Conviene, más adelante, `RI_DATABASE_MANAGEMENT=false` para que no se puedan agregar otras
  conexiones? Hoy no hace falta, y se puede decidir después sin cambiar la spec.
