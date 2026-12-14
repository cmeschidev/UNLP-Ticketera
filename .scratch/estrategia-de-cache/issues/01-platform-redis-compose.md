# Redis configurado para la caché

Status: done

Ver [la spec](../spec.md) y [ADR-0003](../../../docs/adr/0003-estrategia-de-cache.md).

## Qué se pide

- El servicio `redis` de `docker-compose.yml` arranca con
  `redis-server --maxmemory 512mb --maxmemory-policy noeviction`.
- `CACHE_TIMEOUT_SEGUNDOS=0.5` en `.env.example`, pasado por el compose a catalog y sales.
- `CATALOG_CACHE_HABILITADA` y `SALES_CACHE_HABILITADA` en el compose, encendidas por defecto, para
  que las corridas del stress test las cambien sin tocar código.

No toca código de los servicios: cada uno lee estas variables en su propio issue.

## Por qué

Redis es compartido y guarda locks de butacas: con `noeviction` nunca borra claves por su cuenta.
El timeout se define una sola vez para todo el proyecto.

## Pruebas

`docker compose config` muestra las variables en catalog y sales, y `redis-cli CONFIG GET maxmemory*`
devuelve `536870912` y `noeviction` con el entorno levantado.

## Dependencias

Ninguna. Puede ir en paralelo con los issues 02 y 03: si llegan antes, usan sus valores por defecto.

## Comments

- 2026-12-12: creado a partir de la entrevista con `/grilling`. Reemplaza al issue del paquete
  compartido `ticketera-cache`, descartado al revisar el ADR. Bloqueado hasta validar ADR-0003 en el
  PR de documentación.
- 2026-12-12: ready-for-agent. ADR-0003 aceptado después de revisarlo punto por punto.
- 2026-12-13: done en la rama `feature/platform/etapa2-platform-cierre-redis`: Redis arranca con
  `--maxmemory 512mb --maxmemory-policy noeviction`, y el compose pasa a catalog y sales
  `CACHE_TIMEOUT_SEGUNDOS` y su interruptor, con los valores de `.env.example`.
