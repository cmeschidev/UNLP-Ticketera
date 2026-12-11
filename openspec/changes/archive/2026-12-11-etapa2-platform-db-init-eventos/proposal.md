## Why

Para mostrar la aplicación con el dataset de eventos de Argentina (`etapa2-platform-dataset-eventos`), hoy
hay que tener uv en el host o armar a mano un `docker run` con la imagen de uv, el repo montado y las URLs
de identity y catalog. Eso contradice la idea del despliegue local: que alcance con Docker y el README. Se
quiere poder cargar el dataset en la demo con un solo comando de compose, sin sumar un servicio nuevo y sin
que la carga corra sola en cada arranque.

Pertenece a la **Etapa II** de `docs/requerimientos.pdf`. Facilita la demo y las semillas de las pruebas de
rendimiento acordadas en la minuta del 2026-12-09, y el corpus del desafío "Sistema de recomendación". No
cubre requerimientos funcionales nuevos.

## What Changes

- **La imagen de `db-init` incluye el cargador.** La imagen de las herramientas de plataforma
  (`docker/platform-tools`) instala también `ticketera-eventos-ar`, así que trae `cargar-eventos` y el
  dataset versionado.
- **`db-init` queda configurado para cargar.** Recibe por variables las URLs internas de identity y catalog
  (`http://identity:8001` y `http://catalog:8002`) y las credenciales del admin del entorno.
- **La carga es opcional y a demanda.** Con el sistema levantado, se corre
  `docker compose run --rm db-init cargar-eventos --todos`. Acepta las mismas opciones que el comando del
  paquete.
- **Los registros de las corridas persisten.** Quedan en un volumen nuevo, `eventos-ar-estado`, así que
  repetir el comando con la misma `--corrida` reanuda. `docker compose down -v` los borra con el resto de
  los datos.
- **El arranque no cambia.** `db-init` sigue corriendo solo `ticketera-db provision-all` en cada
  `docker compose up`. No hay contenedores nuevos ni cambios en el orden de arranque.
- **Documentación:** el README raíz (paso de verificación del dataset) y el del paquete presentan este
  comando como la forma principal de cargar.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `platform/local-deployment`: se agrega la carga opcional del dataset de eventos desde el contenedor de
  aprovisionamiento, con el sistema levantado y sin servicios nuevos.

## Impact

- **Código:** `docker/platform-tools/Dockerfile` y `docker-compose.yml` (servicio `db-init` y volumen
  `eventos-ar-estado`). No cambia ningún servicio, contrato ni el paquete `ticketera-eventos-ar`.
- **Imagen:** la de `db-init` suma `httpx`, `tzdata` y el SQLite del dataset, de unos cientos de KB.
- **Datos:** la carga crea owners y eventos por las APIs públicas, como el comando del paquete. Nada se
  carga si no se pide.
- **Rollback:** volver a instalar solo `ticketera-dbtools` en el Dockerfile y quitar las variables y el
  volumen de `db-init`. Lo cargado se descarta con `docker compose down -v`, y el volumen huérfano con
  `docker volume rm ticketera_eventos-ar-estado`.
