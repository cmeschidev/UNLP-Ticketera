# Proposal

## Why

Redis ya concentra varias cosas del sistema: los streams de eventos (`identity.usuario`,
`identity.solicitud_rol`) con sus grupos de consumidores, la cola de notifications, los locks de
butacas, la caché de la Etapa II (ADR-0003) y los límites con TTL. Hoy solo se inspeccionan con
`redis-cli` (`XRANGE`, `XPENDING`, `SCAN`), lo que es lento para revisar un grupo con mensajes
pendientes, el TTL de la caché o la memoria frente al tope de 512 MB. Sumar RedisInsight al entorno
local da una vista gráfica de todo eso sin instalar nada.

Corresponde a la **Etapa II** de `docs/requerimientos.pdf` (integración de caché): ayuda a verificar
la caché y los eventos. También sirve para preparar el stress test de la Etapa III, pero no lo
implementa.

## What Changes

- Un contenedor nuevo `redisinsight` en el `docker-compose.yml` raíz, con una versión fija de la
  imagen oficial `redis/redisinsight`, detrás del perfil `herramientas`.
  - No arranca con `docker compose up`. Se levanta con `docker compose --profile herramientas up`.
- Viene con la conexión al Redis del compose ya cargada (alias `ticketera`): no hay que configurar
  nada al abrirlo.
- Publica la interfaz solo en la máquina local (`127.0.0.1`), en el puerto 5540, que se puede
  cambiar con `REDISINSIGHT_PORT`. La imagen no tiene autenticación.
- Guarda su configuración en un volumen propio, que `docker compose down -v` borra como los demás.
- No acepta la licencia (SSPL / EULA) en nombre del equipo: cada persona la acepta en la interfaz la
  primera vez.
- README: una fila en la tabla de puertos y un paso de verificación. `.env.example`: la variable
  `REDISINSIGHT_PORT`.

## Capabilities

### New Capabilities

_Ninguna._

### Modified Capabilities

- `platform/local-deployment`: se agrega la herramienta opcional de inspección de Redis. Cubre cómo
  se levanta, la conexión precargada, el acceso solo local, la licencia y el README. El arranque por
  defecto no cambia.

## Impact

- **Archivos:** `docker-compose.yml` (servicio `redisinsight` y volumen `redisinsight`),
  `.env.example`, `README.md`.
- **Servicios:** ninguno cambia. RedisInsight se conecta al mismo Redis que usan todos, con los
  mismos permisos.
- **Dependencias:** la imagen `redis/redisinsight`, con licencia SSPL. Se usa solo en desarrollo
  local y no se distribuye.
- **Sin efecto en:** el arranque por defecto, los tests y la CI.
- **Rollback:** borrar el servicio y el volumen del compose y revertir el README y `.env.example`.
  Nada depende de RedisInsight. Si alguien ya lo levantó, `docker volume rm ticketera_redisinsight`
  borra su configuración local.
