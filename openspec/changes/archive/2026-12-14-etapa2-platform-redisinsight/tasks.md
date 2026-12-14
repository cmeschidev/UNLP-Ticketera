# Tasks

## 1. platform — `docker-compose.yml`

- [x] 1.1 Agregar el servicio `redisinsight` (design D1–D4, D6, D7):
  - imagen `redis/redisinsight:3.10.2`, `profiles: ["herramientas"]`;
  - puerto `127.0.0.1:${REDISINSIGHT_PORT:-5540}:5540`;
  - `RI_REDIS_HOST=redis`, `RI_REDIS_PORT=6379`, `RI_REDIS_ALIAS=ticketera`;
  - volumen `redisinsight:/data`, declarado en `volumes:`;
  - `depends_on` de `redis` con `condition: service_healthy`;
  - healthcheck sobre `http://localhost:5540/api/health/`, con un comando que exista en la imagen
    (confirmarlo con `docker run --rm --entrypoint sh redis/redisinsight:3.10.2 -c 'command -v wget curl node'`).

  Verificar:
  - `docker compose config -q` pasa;
  - `docker compose config --services` no lista `redisinsight`;
  - `docker compose --profile herramientas config --services` sí lo lista.
- [x] 1.2 Licencia (design D5): levantar con un volumen nuevo y verificar que la interfaz pide
  aceptar los términos. Si los acepta sola, agregar `RI_ACCEPT_TERMS_AND_CONDITIONS: "false"` y
  repetir la verificación.
- [x] 1.3 Agregar `REDISINSIGHT_PORT=5540` a `.env.example`, junto a `MAILPIT_UI_PORT`, con un
  comentario de que es opcional (perfil `herramientas`).

  Verificar: con `REDISINSIGHT_PORT=5541` en `.env`, la interfaz queda en `http://localhost:5541`.

## 2. platform — documentación

- [x] 2.1 README, "Puertos y URLs": una fila para `redisinsight` (opcional, perfil `herramientas`),
  con el puerto 5540, la variable `REDISINSIGHT_PORT` y la aclaración de que solo escucha en
  localhost.
- [x] 2.2 README, un paso nuevo al final de "Verificar", sin pasos a mano fuera de la interfaz:
  - levantar con `docker compose --profile herramientas up -d --wait`;
  - abrir `http://localhost:5540` y aceptar los términos;
  - entrar a `ticketera` y ver `identity.usuario` con el grupo `notifications`, y `notifications:cola`;
  - bajarlo con `docker compose --profile herramientas down` (y `down -v` para borrar su volumen).

  Advertir que puede modificar claves y que es solo para mirar.

## 3. Verificación

- [x] 3.1 Desde un clon limpio (worktree temporal), solo con Docker, con otro nombre de proyecto (`-p`)
  y volúmenes nuevos, sin tocar los `ticketera_*`:
  - `docker compose up --build --wait` levanta todo como antes y no crea `redisinsight`;
  - con `--profile herramientas up -d --wait`, `redisinsight` queda `healthy` y la interfaz pide
    aceptar los términos;
  - después de registrar un usuario en identity, la conexión `ticketera` muestra `identity.usuario`
    con `UsuarioRegistrado` y el grupo `notifications`;
  - reiniciar el contenedor deja una sola conexión `ticketera`;
  - el puerto no responde desde la IP de la máquina en la red local (`curl http://<ip-lan>:5540`
    rechazado) y sí desde `localhost`;
  - seguir el paso 2.2 del README tal como está escrito;
  - `--profile herramientas down -v` borra el volumen `redisinsight`;
  - anotar qué hace `docker compose down -v` sin el perfil con ese volumen y reflejarlo en el paso
    2.2 del README (design D6).

  Al terminar, borrar el worktree.
- [x] 3.2 Mostrar el resultado al usuario y esperar su confirmación antes de commitear.

## Workflow follow-up

- Archivar el change, agregar la entrada en `docs/bitacora.md` y abrir el PR a `service/platform`.
