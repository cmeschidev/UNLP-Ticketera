# Tasks

## 1. platform: imagen de herramientas

- [x] 1.1 En `docker/platform-tools/Dockerfile`, instalar `ticketera-eventos-ar` junto a `ticketera-dbtools`
  (`uv sync --locked --package ... --no-dev`) y mencionar en el comentario de cabecera el uso a demanda.
  Verificar: `docker compose build db-init` termina bien y
  `docker compose run --rm --no-deps db-init cargar-eventos --help` muestra la ayuda.

## 2. platform: compose

- [x] 2.1 En `docker-compose.yml`, darle a `db-init` las variables `TICKETERA_IDENTITY_URL`,
  `TICKETERA_CATALOG_URL`, `TICKETERA_ADMIN_EMAIL` y `TICKETERA_ADMIN_PASSWORD` con valores por defecto, y
  dejar el `command` explícito en `ticketera-db provision-all`. Verificar: `docker compose config -q` pasa y
  `docker compose up --build --wait` deja `db-init` terminado con código 0 y catalog solo con sus datos demo.
- [x] 2.2 Agregar el volumen `eventos-ar-estado`, montado en `/root/.cache/ticketera-eventos-ar` de
  `db-init`. Verificar: `docker volume ls` lo muestra después del `up` y `docker compose down -v` lo borra.

## 3. Documentación

- [x] 3.1 En `packages/ticketera-eventos-ar/README.md`, agregar la sección "Con el contenedor `db-init`
  (recomendado)" antes de "Con uv", y aclarar que el `docker run` manual es para otro entorno. Verificar:
  los comandos del README coinciden con los del compose.
- [x] 3.2 En el `README.md` raíz, cambiar el paso de verificación del dataset para que use
  `docker compose run --rm db-init cargar-eventos --eventos 10 --corrida demo1`. Verificar: seguir el paso
  tal como está escrito funciona.

## 4. Verificación

- [x] 4.1 Con el stack levantado, correr `docker compose run --rm db-init cargar-eventos --todos --corrida demo`:
  termina con código 0 y sin fallidos, y los eventos publicados se ven en `http://localhost:3002/events`.
  Repetir el comando: informa todos como salteados.
- [x] 4.2 Lanzar dos `docker compose run --rm db-init cargar-eventos --todos --corrida concurrente` a la vez:
  el segundo termina con el error de corrida en uso. Con identity detenido, la carga sale con código
  distinto de 0 sin crear nada.
- [x] 4.3 Desde un clon limpio y solo con Docker: `docker compose up --build --wait` levanta todo el sistema
  sin cargar el dataset, y el paso del README carga los eventos como describe. Después,
  `docker compose down -v` y otra carga con la misma `--corrida` vuelve a crear todo.
- [x] 4.4 `openspec validate etapa2-platform-db-init-eventos --strict` y
  `openspec validate --specs --strict` pasan.

## Workflow follow-up

- Archivar el change con su entrada en `docs/bitacora.md`, commitear y abrir el PR hacia `service/platform`.
