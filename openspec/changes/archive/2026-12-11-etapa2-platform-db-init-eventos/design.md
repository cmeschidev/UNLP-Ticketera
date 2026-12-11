# Design

## Context

El paquete `ticketera-eventos-ar` (change `etapa2-platform-dataset-eventos`) ya trae el comando
`cargar-eventos`. Ese comando crea owners y eventos por las APIs públicas de identity y catalog, guarda un
registro por corrida en `~/.cache/ticketera-eventos-ar` y toma un lock `PID@host` por corrida. El contenedor
`db-init` usa la imagen `docker/platform-tools` y corre `ticketera-db provision-all` una vez, antes que el
resto. Identity y catalog dependen de él con `service_completed_successfully`. Ver proposal.md (Why).

Contextos afectados: solo la infraestructura de **platform**. No cambia ningún agregado, evento de dominio
ni contrato entre servicios. La carga usa los endpoints que ya existen (login de identity, alta de usuarios
y de eventos de catalog) con el rol `admin`, como el comando del paquete.

## Goals / Non-Goals

**Goals:**

- Cargar el dataset con `docker compose run --rm db-init cargar-eventos ...`, sin uv en el host.
- Reanudar una corrida entre ejecuciones del contenedor.

**Non-Goals:**

- Cargar eventos en el arranque o por una variable de entorno.
- Cambiar el cargador, el dataset o sus opciones.
- Usar la carga desde el entorno del simulador de stress, que tendrá su propio compose.

## Decisions

### Subcomando a demanda en `db-init`, no un servicio nuevo ni una carga automática

`db-init` corre antes que identity y catalog, así que no puede cargar en el arranque: las APIs todavía no
existen. Las alternativas eran:

- **Servicio `seed-eventos` con `depends_on: service_healthy`.** Suma un contenedor, y sería automático salvo
  con perfiles. El usuario pidió explícitamente no sumar un servicio.
- **Paso posterior dentro de `db-init` con espera activa.** Rompe el orden de arranque, porque identity
  espera que `db-init` termine.

`docker compose run --rm db-init <comando>` reemplaza el `command` del servicio y reusa su imagen, sus
variables y sus volúmenes. Un `run` no arranca dependencias que no estén levantadas, y el contenedor se
borra al terminar.

```text
usuario ── docker compose run --rm db-init cargar-eventos --todos
             │  (contenedor efímero en la red del compose)
             ├─ POST identity:8001 login admin ─────────── sync; si falla: sale ≠ 0, nada creado
             ├─ por owner: alta en identity ────────────── sync; el fallo queda en el registro
             ├─ por evento: alta en catalog:8002 ───────── sync; el fallo queda en el registro
             └─ registro de corrida en el volumen eventos-ar-estado
```

### Variables con valores por defecto del compose

`TICKETERA_IDENTITY_URL` y `TICKETERA_CATALOG_URL` apuntan a los nombres internos de los servicios.
`TICKETERA_ADMIN_EMAIL` y `TICKETERA_ADMIN_PASSWORD` toman `ADMIN_EMAIL` y `ADMIN_PASSWORD` con los mismos
valores por defecto que identity, así que no hay que tocar `.env`. `provision-all` las ignora.

### Volumen nombrado para los registros

`eventos-ar-estado` se monta en `/root/.cache/ticketera-eventos-ar`. Sin él, cada `run --rm` perdería el
registro y no podría reanudar. Un volumen nombrado, en lugar de un bind mount, entra en `docker compose down -v`
y no deja archivos de root en el clon.

**Concurrencia e idempotencia:** el registro de corrida es la llave de idempotencia (cada evento se marca
creado y se saltea al reanudar). Dos contenedores con la misma `--corrida` comparten el volumen. El lock
guarda `PID@host` y cada contenedor tiene otro hostname, así que el segundo falla con "en uso" en lugar de
duplicar. Un lock huérfano de un contenedor muerto se libera con `--forzar`.

### Instalar el paquete en la misma imagen

`uv sync --locked --package ticketera-dbtools --package ticketera-eventos-ar --no-dev`. Suma `httpx`,
`tzdata` y el SQLite de unos cientos de KB. No vale la pena una segunda imagen por eso.

### Ejecución en el compose raíz

- Contenedores nuevos: ninguno de larga vida. Solo el efímero de cada `run`.
- Puertos y healthchecks: sin cambios.
- Datos demo: los de cada servicio no cambian. El dataset se suma solo si se pide.

## Risks / Trade-offs

- [Correr la carga con el sistema caído] → el login falla y el comando sale con error sin crear nada. El
  README dice que antes hay que levantar el stack con `--wait`.
- [Git Bash convierte rutas de los argumentos] → los argumentos de `cargar-eventos` no son rutas. El README
  del paquete conserva la nota de `MSYS_NO_PATHCONV` solo para el `docker run` manual.
- [Lock huérfano en el volumen si se mata el contenedor] → `--forzar`, que ya documenta el paquete.
- [La carga completa tarda minutos con concurrencia 1] → `--eventos N` para una demo rápida.

## Migration Plan

1. Reconstruir la imagen: `docker compose up --build --wait` crea el volumen y deja `db-init` como antes.
2. Cargar a demanda con `docker compose run --rm db-init cargar-eventos --todos`.

Rollback: ver proposal.md (Impact).
