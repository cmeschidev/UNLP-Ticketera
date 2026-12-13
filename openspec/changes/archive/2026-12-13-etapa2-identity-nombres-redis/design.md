# Design

## Context

El outbox guarda en cada fila el stream de destino (`outbox.stream`), elegido al registrar el
evento según su tipo (`STREAM_USUARIO` o `STREAM_SOLICITUD_ROL`). El relay publica cada fila
pendiente con `XADD` en ese stream, sin tope.

## Goals / Non-Goals

**Goals:** nombres con punto según ADR-0004 y streams acotados.

**Non-Goals:** cambiar los tipos de evento, su versión o su contenido; agregar consumidores.

## Decisions

- **Migración de datos del outbox.** Como el stream vive en cada fila, cambiar solo las constantes
  dejaría salir por el nombre viejo los eventos pendientes al desplegar. La migración actualiza todas
  las filas (publicadas y pendientes), es idempotente y tiene downgrade, como la de roles
  excluyentes.
- **`MAXLEN ~ 10000`**, igual que payments: el `~` deja que Redis recorte por bloques.
- **Sin `RENAME` en Redis.** Nadie consume estos streams; los mensajes viejos no se migran.

## Risks / Trade-offs

- Un consumidor futuro que necesite la historia completa tiene que leer el outbox, no el stream.
  Aceptado por ADR-0004.
- Un proceso viejo de identity que siga corriendo durante el despliegue registra eventos con el
  nombre viejo después de la migración. Con un despliegue que reinicia identity entero, no pasa.
