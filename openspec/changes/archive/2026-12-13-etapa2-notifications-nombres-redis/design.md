# Design

## Context

- `AvisoRedis` hace `XADD` a `STREAM_COLA` y `EsperaDeAviso` lo lee con `XREAD`, sin grupo.
- `ConsumidorDeEventos` recibe la lista de streams de `streams_con_regla()`, crea el grupo
  `notifications` en cada uno con `MKSTREAM` y lee con `XREADGROUP`. El nombre del consumidor es
  `<host>-<pid>`, así que cada reinicio agrega uno al grupo y nadie lo borra.
- `STREAMS` mapea cada stream con su tipo de evento; hoy solo `sales.cortesia`.

## Goals / Non-Goals

**Goals:** nombres según ADR-0004, nada creado antes de su etapa, consumidores acotados.

**Non-Goals:** cambiar la regla de la cortesía, la plantilla o las rutas del simulador de SMS.

## Decisions

- **Etapa III como conjunto de streams, no como regla borrada.** `STREAMS_ETAPA_III` marca los
  streams cuyo productor todavía no existe; `streams_con_regla(incluir_etapa_iii=...)` los saca de la
  lista. Así la regla y sus tests siguen vivos, y en la Etapa III alcanza con sacar el stream del
  conjunto (o encender la variable).
- **Variable `NOTIFICATIONS_CONSUMIR_ETAPA_III`**, apagada por defecto. Permite seguir probando la
  cortesía a mano (paso 5 del README raíz) y la usan los tests de punta a punta.
- **Consumidor sin streams.** `XREADGROUP` sin streams es un error de Redis, y el ciclo lo
  reintentaría con backoff para siempre. Con la lista vacía, `run` loguea `consumidor_sin_streams` y
  espera la señal de parada.
- **Limpieza de consumidores al crear los grupos.** Se borran con `XGROUP DELCONSUMER` los que no
  son el propio, no tienen pendientes y llevan sin leer al menos `reclamo_ms`. Uno con pendientes se
  conserva, porque borrarlo perdería esos mensajes; `XAUTOCLAIM` los reclama. Un consumidor vivo de
  otro proceso que se borre por error se recrea solo en su próximo `XREADGROUP`.
- **Sin `RENAME` del aviso.** El aviso solo acelera la entrega; si se pierde, el sondeo lo cubre.

## Risks / Trade-offs

- Si sales empezara a publicar cortesías antes de activar la variable, los eventos quedarían en el
  stream sin leer. Al crear el grupo después con `$`, notifications no los procesaría. Aceptado: la
  Etapa III activa la lectura antes de que sales publique.
