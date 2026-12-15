# Design

## Context

`FallasStore` guarda en un hash de Redis las fallas de cada pasarela simulada y las inicializa
desde `FAKE_GW_<PASARELA>_*` solo si la clave no existe. `OutboxRelay.publicar_pendientes` publica
cada fila del outbox con `XADD` sin tope. El único consumidor de `payments.pago` dentro del sistema
es el panel del simulador, con su propio grupo.

## Goals / Non-Goals

**Goals:** nombre de la clave según ADR-0004 y stream acotado.

**Non-Goals:** renombrar rutas, páginas, variables de entorno o módulos del simulador; cambiar el
formato de los eventos.

## Decisions

- **Sin migración de la clave vieja.** La configuración de fallas es de prueba y se reinicializa
  desde el entorno. Copiarla con `RENAME` agregaría código que solo corre una vez.
- **`MAXLEN ~ 10000` aproximado.** El `~` deja que Redis recorte por bloques, que es mucho más
  barato que un tope exacto. El número es una constante del relay (`MAXLEN_STREAM`).
- **El tope recorta también mensajes sin leer.** Un consumidor que quede caído más de 10.000
  eventos pierde los más viejos del stream; los eventos siguen en el outbox de la base. Con el
  volumen del stress test (miles de pagos) no se llega al tope en una corrida.

## Risks / Trade-offs

- Un consumidor futuro que dependa de leer toda la historia del stream no puede hacerlo: tiene que
  leer el outbox. Aceptado por ADR-0004.
