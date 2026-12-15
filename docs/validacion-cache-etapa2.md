# Validación de las cachés de Catalog y Sales — Etapa II

- **Fecha:** 2026-12-15, de 00:47 a 01:02 (hora local), lote `76b9c83e`.
- **Base validada:** `dev` en `239dcb592500641741f3a691f7cd3379c8d36c6e`.
- **Criterio acordado:** cero errores y aciertos de caché mayores que cero, sin umbral de mejora.
- **Resultado: cumple.** Hubo 0 errores en 22.035 requests medidos. La caché de Catalog resolvió
  el 96,6 % de las consultas y la de Sales, el 67,9 %.
- **Efecto en la latencia:** con la caché de Catalog, la media de sus tres operaciones bajó entre
  51 % y 60 %. Con la de Sales no se observó una mejora: el modo con ambas cachés fue más lento
  que el de solo Catalog, y no se determinó la causa.

## Cómo se midió

Se usó el procedimiento de
[`services/simulador/comparacion`](../services/simulador/comparacion/README.md) en un proyecto
Compose aislado (`ticketera-sim`), con 1.434 eventos publicados: 1.425 del dataset de 1.500 y 9
de la carga inicial.

| Orden | Modo | Caché de Catalog (TTL 60 s) | Caché de Sales (TTL 5 s) |
|---|---|---|---|
| 1 | `sin-cache` | apagada | apagada |
| 2 | `solo-catalog` | encendida | apagada |
| 3 | `ambas` | encendida | encendida |

- **Carga por modo:** 100 visitantes anónimos que solo leen, 10 usuarios/s de rampa, 30 s de
  calentamiento y 3 min de medición, con 10 % de búsquedas sin resultado.
- **Entre modos:** Catalog y Sales se detuvieron 65 s para que vencieran las copias y se
  recrearon con las mismas imágenes. No se borró ninguna clave de Redis.
- **Equipo:** notebook con Intel Core i7-1255U (10 núcleos, 12 hilos), 16 GB de RAM y Windows 11.
  Docker 29.10.1 disponía de 12 CPU y 7,6 GiB. Locust corrió en el mismo equipo que los servicios.
- **Script:** se ejecutó con dos cambios posteriores al SHA: una carga de biblioteca que faltaba
  en PowerShell 5.1 y mensajes de avance. La carga y las mediciones no cambiaron.

## Resultados

Latencias en milisegundos. Ninguna operación tuvo errores.

| Operación | Modo | Requests | Media | p50 | p95 | p99 |
|---|---|---:|---:|---:|---:|---:|
| Catalog: portada | `sin-cache` | 3.398 | 14,6 | 12 | 32 | 70 |
| | `solo-catalog` | 3.396 | 7,1 | 6 | 14 | 31 |
| | `ambas` | 3.422 | 18,8 | 9 | 39 | 280 |
| Catalog: página siguiente | `sin-cache` | 947 | 14,6 | 12 | 28 | 82 |
| | `solo-catalog` | 997 | 7,2 | 6 | 14 | 34 |
| | `ambas` | 944 | 20,8 | 10 | 44 | 380 |
| Catalog: búsqueda | `sin-cache` | 1.486 | 18,1 | 15 | 37 | 73 |
| | `solo-catalog` | 1.456 | 7,2 | 5 | 18 | 31 |
| | `ambas` | 1.439 | 19,6 | 9 | 45 | 450 |
| Sales: detalle | `sin-cache` | 1.518 | 17,4 | 12 | 52 | 74 |
| | `solo-catalog` | 1.512 | 15,9 | 12 | 44 | 61 |
| | `ambas` | 1.520 | 23,9 | 13 | 79 | 140 |
| **Total** | `sin-cache` | 7.349 | 15,9 | 12 | 38 | 72 |
| | `solo-catalog` | 7.361 | 9,0 | 6 | 25 | 48 |
| | `ambas` | 7.325 | 20,3 | 10 | 50 | 240 |

El throughput fue de 41 requests/s en los tres modos. Es lo esperable: cada usuario simulado
espera entre acciones, así que la carga no mide cuánto más podría atender el sistema.

Aciertos durante la medición (contador final menos contador posterior al calentamiento):

| Modo | Caché | Aciertos | Fallos | Tasa de aciertos | Errores de caché |
|---|---|---:|---:|---:|---:|
| `sin-cache` | ambas apagadas | 0 | 0 | — | 0 |
| `solo-catalog` | Catalog | 5.677 | 202 | 96,6 % | 0 |
| `ambas` | Catalog | 5.638 | 197 | 96,6 % | 0 |
| `ambas` | Sales | 1.032 | 488 | 67,9 % | 0 |

## Lectura

**Caché de Catalog (`solo-catalog` contra `sin-cache`).** La media bajó 51 % en portada, 51 % en
página siguiente y 60 % en búsqueda. El p95 bajó entre 50 % y 56 %.

**Caché de Sales (`ambas` contra `solo-catalog`).** La caché funcionó, porque hubo aciertos y
ningún error, pero el detalle no fue más rápido: la media pasó de 15,9 a 23,9 ms y el p95, de
44 a 79 ms.

**El modo `ambas` se degradó a mitad de la medición.** En los primeros 65 s la media fue de
9,4 ms, similar a los 9,6 ms de `solo-catalog`. Después subió a 26,3 ms, contra 8,6 ms. Cuatro
segundos tuvieron medias de más de 100 ms, pero no explican todo: sin ellos, ese tramo
promedia 18,3 ms.

La demora también alcanzó a las operaciones de Catalog, cuya configuración y tasa de aciertos
eran iguales en los dos modos. Por eso no se puede atribuir a una caché de Catalog
menos efectiva. Tampoco se puede descartar un efecto de la caché de Sales: `ambas` siempre corrió
último, y el procedimiento no separa el efecto del modo del efecto del orden o del equipo.

## Corrida anterior descartada

El lote `5789a008`, del mismo día y con las mismas imágenes, quedó incompleto: el contenedor de
Locust no terminó de cerrarse en el modo `ambas` y faltó el contador final de caché. No se usa
para el resultado, pero sus latencias sirven de contraste:

| Modo | Requests | Errores | Media (ms) | p50 | p95 | p99 |
|---|---:|---:|---:|---:|---:|---:|
| `sin-cache` | 7.292 | 0 | 25,9 | 17 | 71 | 160 |
| `solo-catalog` | 7.271 | 0 | 10,0 | 7 | 29 | 57 |
| `ambas` | 7.195 | 0 | 28,8 | 9 | 85 | 540 |

Se repiten los dos patrones: la mejora con la caché de Catalog y la degradación de `ambas` a
partir del primer minuto. Los valores absolutos cambian bastante entre lotes.

## Límites y seguimiento

- Hay una sola corrida válida por modo, en una notebook y siempre en el mismo orden. Es una
  comparación local descriptiva, no una medida de capacidad ni un resultado estadístico.
- Solo se midieron lecturas anónimas. Las compras, la competencia por butacas y el informe del
  stress test corresponden a la Etapa III.
- **Pendiente:** encontrar la causa de la degradación de `ambas`. El primer paso es repetir la
  comparación con el orden invertido y agregar un modo con solo la caché de Sales, registrando
  el uso de CPU y memoria de cada contenedor.
- Al terminar, Catalog y Sales volvieron a su configuración original, con ambas cachés
  encendidas, y el total de eventos publicados no cambió.

Los CSV, informes HTML, logs y contadores de cada fase no se versionan. Quedan en
`resultados-simulador/cache-76b9c83e/`, en la raíz del despliegue usado para la prueba.
