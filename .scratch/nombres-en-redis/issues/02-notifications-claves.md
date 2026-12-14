# Claves internas de notifications

Status: done

Ver [la spec](../spec.md) y [ADR-0004](../../../docs/adr/0004-nombres-de-claves-en-redis.md).

## Qué se pide

- `notifications.cola` pasa a `notifications:cola` (`STREAM_COLA` en
  `notifications/infrastructure/cola.py`). Es una señal interna para despertar a los workers, no un
  evento de dominio: la cola real es la tabla `notificacion`.
- `notifications:fake-sms:bandeja` y `notifications:fake-sms:fallas` pasan a
  `notifications:simulador_de_sms:bandeja` y `:fallas` (`fake_sms/bandeja.py`). Las rutas y páginas
  del simulador no cambian.
- El consumidor no crea el grupo de `sales.cortesia` hasta la Etapa III: el stream sale de
  `STREAMS` y la regla de la cortesía queda lista para volver a registrarse. Sin streams, el
  consumidor no arranca su ciclo (`XREADGROUP` sin streams es un error).
- Los nombres de consumidor (`<host>-<pid>`) cambian en cada reinicio y quedan registrados en el
  grupo para siempre (hoy hay 18 en `sales.cortesia`). Al arrancar, borrar con
  `XGROUP DELCONSUMER` los consumidores sin mensajes pendientes, o usar un nombre estable.

## Por qué

La cola tiene el formato de un evento sin serlo, `fake-sms` mezcla inglés y guion, y el grupo de
cortesías crea un stream vacío dos etapas antes de que alguien publique en él.

## Pruebas

Los tests de la cola, del simulador de SMS y del consumidor usan los nombres nuevos. Con el sistema
levantado, `sales.cortesia` no existe y el grupo de cada stream tiene un solo consumidor por proceso.

## Dependencias

Ninguna. Al desplegar, `RENAME notifications.cola notifications:cola`, o dejar que la señal se
pierda: los workers igual revisan la tabla periódicamente.

## Comments

- 2026-12-13: creado. needs-triage hasta revisar ADR-0004.
- 2026-12-13: done con el PR #221 (`etapa2-notifications-nombres-redis`). ADR-0004 aceptado.
