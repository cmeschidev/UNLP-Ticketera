# Tasks

## 1. Sales, dominio y configuración

- [x] 1.1 Agregar a `domain/puertos.py` el puerto `CacheDeInventario` (`leer` y `escribir`) y el
  objeto nulo `SinCache`, con un comentario que nombre los seis casos de uso que deben refrescar la
  copia (design D2). Verificar con un test unitario que `SinCache` no devuelve nada ni falla.
- [x] 1.2 Sumar `SALES_CACHE_HABILITADA` (bool, `true`) y `CACHE_TIMEOUT_SEGUNDOS` (positivo, 0.5)
  a `SalesSettings` (design D5). Verificar en `tests/unit/test_settings.py` los valores por
  defecto, valores válidos e inválidos, y que el error nombre la variable.

## 2. Sales, infraestructura: caché en Redis

- [x] 2.1 Conversor JSON de `InventarioDeEvento`, con asientos como listas compactas, fechas ISO
  con zona y precio como string decimal (design D3). Verificar con tests unitarios el ida y vuelta
  con igualdad del agregado, sectores numerados y generales, y que un JSON inválido se rechace.
- [x] 2.2 `CacheDeInventarioRedis`, con un script Lua para `GET` más `INCR aciertos|fallos`, `SET ... EX 5`,
  breaker en memoria (5 fallos, 10 s), contador de errores con lock y log `cache_no_disponible`
  (design D3). Sumar a `crear_cliente_redis` el timeout de conexión de 0.2 s. Verificar con un test
  de integración con Redis de testcontainers: acierto, fallo y vencimiento, contadores exactos con
  100 lecturas concurrentes, copia ilegible contada como fallo, puerto inválido o Redis detenido
  con `leer` en `None`, `escribir` sin lanzar y errores contados, y breaker que se abre a los 5
  fallos y vuelve a probar a los 10 s, con un reloj inyectado.

## 3. Sales, aplicación: lectura y write-through

- [x] 3.1 `ConsultarDisponibilidad(lectura, cache, reloj)` lee la copia, si no está lee la base y
  la escribe, salvo un 404, y calcula `a_la_venta` con la hora actual (design D2 y D4). Verificar
  en `tests/unit/test_casos_inventario.py`, con una caché falsa: acierto sin leer la base, fallo
  que escribe, 404 sin escribir, y apertura y cierre de la venta con la copia vigente.
- [x] 3.2 Caso de uso `RefrescarDisponibilidad`, con la caché pasada a `SincronizarInventario`
  (`CREADO`/`ACTUALIZADO`), `SuspenderEvento` (si suspendió) y `SincronizarCatalogo` (se la pasa
  a los dos), después del commit. Verificar con tests unitarios que refrescan solo cuando hubo
  cambio, y nunca en `SIN_CAMBIOS` ni en un evento salteado.
- [x] 3.3 Pasar la caché a `ReservarEntradas` (solo en una reserva nueva) y `VencerReservas.vencer`
  (si venció), y refrescar después del commit. Verificar en `tests/unit/test_casos_reservas.py`
  que una reserva repetida por idempotencia, un rechazo o una reserva no vencida no refrescan, y
  que una falla de la caché no cambia el resultado.
- [x] 3.4 Pasar la caché a `AplicarResultadoDePago` (`pagada` y `vencida`), `VencerOrdenSinIntento`
  (si venció), `ConsultarPagosEnCurso` y `ActualizarCompra`, que se la pasan a sus casos internos.
  Verificar en `tests/unit/test_casos_compras.py` que refrescan en esos desenlaces y no en
  `sin_cambios` ni en `anomalia`.

## 4. Sales, presentación y contenedor

- [x] 4.1 `Container.cache_inventario` (`CacheDeInventarioRedis` o `SinCache` con aviso
  `cache_deshabilitada`) y `Container.consultar_disponibilidad`. Pasar la caché a `reservar`,
  `vencer_reservas`, `consultar_pagos_en_curso`, `actualizar_compra` y `sincronizar_catalogo`
  (design D5). Verificar con tests unitarios del contenedor que la caché apagada da `SinCache` y
  loguea el aviso.
- [x] 4.2 El endpoint de disponibilidad y la página `/eventos/{id}` usan
  `c.consultar_disponibilidad`, y el `PUT .../inventory` le pasa la caché a `SincronizarInventario`.
  Actualizar la descripción OpenAPI ("sin caché" pasa a "copia de hasta 5 s, `no-store`").
  Verificar que siguen pasando `test_api.py`, `test_pagina_evento.py` y `test_api_inventario.py`,
  y que la respuesta mantiene `Cache-Control: no-store`.
- [x] 4.3 Router `GET /api/v1/cache/estadisticas` (`presentation/api/cache.py`), con
  `EstadisticasCacheOut`, roles `admin`, `sales:admin` y `sales:stats_reader` (`servicios=True`),
  montado en `create_app` (design D6). Verificar con tests de API: 200 para `admin`, `sales:admin`
  y un servicio con el rol; 401 sin token; 403 para `customer` y para un servicio sin el rol;
  `tasa_aciertos` en `null` sin lecturas; `habilitada: false` con la caché apagada; contadores en
  `null` con Redis caído; y el endpoint presente en `/openapi.json`.
- [x] 4.4 Actualizar `services/sales/README.md`: la disponibilidad con su copia de hasta 5 s, el
  endpoint de estadísticas, las variables `SALES_CACHE_HABILITADA` y `CACHE_TIMEOUT_SEGUNDOS`, y
  cómo apagar la caché en local. Verificar que los comandos del README funcionan tal como están
  escritos.

## 5. Sales, integración de punta a punta

- [x] 5.1 Tests de integración con PostgreSQL y Redis de testcontainers
  (`tests/integration/test_cache_disponibilidad.py`):
  - después de reservar, vencer una reserva, aprobar un pago, vencer un pago, vencer una orden sin
    intento, sincronizar y suspender, la copia en Redis coincide con lo que da la base;
  - una copia vieja que muestra un asiento libre no permite reservarlo;
  - dos reservas simultáneas del mismo asiento dan una sola reserva;
  - 20 reservas simultáneas de asientos distintos quedan reflejadas como máximo 5 s después;
  - con la caché apagada no queda ninguna clave `sales:cache:`;
  - con Redis detenido, la disponibilidad y las reservas responden igual que sin caché y loguean
    `cache_no_disponible`.
- [x] 5.2 Correr la suite completa de sales (`uv run pytest` en `services/sales`), y
  `uv run ruff check` y `uv run ruff format --check` desde la raíz. Verificar que todo pasa sin
  fallos.
- [x] 5.3 Desde una copia limpia y solo con Docker, correr `docker compose up --build` y comprobar
  en `/eventos/{id}` y en `GET .../availability` lo siguiente:
  - la segunda consulta suma un acierto en `/api/v1/cache/estadisticas`;
  - una reserva se ve enseguida;
  - con `SALES_CACHE_HABILITADA=false` no aparecen claves de disponibilidad (`redis-cli KEYS
    'sales:cache:disponibilidad:*'` vacío); los contadores `sales:cache:stats:*` no se escriben,
    pero los que ya existían se conservan por diseño, porque no tienen TTL;
  - con `docker compose stop redis`, la página sigue mostrando la disponibilidad.

## 6. Plazo total, corte propio y escritura ordenada (hallazgo de la prueba con Docker)

- [x] 6.1 Medir con el stack de Docker los tiempos actuales de `GET .../availability`: Redis sano,
  Redis detenido con 10 consultas simultáneas, la prueba del corte a los 10 s, Redis lento
  (`CLIENT PAUSE`) y recuperación. Guardarlos para comparar.
- [x] 6.2 `CorteDeCache` en memoria con reloj inyectable (design D11): lock solo en los cambios de
  estado, 5 fallas para abrir, 10 s abierto y una sola prueba a la vez. Verificar con tests
  unitarios la apertura, el cierre, la reapertura si falla la prueba y que, con 20 hilos al mismo
  tiempo después de los 10 s, solo uno obtiene el permiso.
- [x] 6.3 Plazo total por operación (design D9): pool de 8 hilos, semáforo que se suelta al terminar
  el hilo, pool de 8 conexiones y `CACHE_TIMEOUT_SEGUNDOS` como espera máxima, DNS incluido.
  Reemplaza a `pybreaker` en `CacheDeInventarioRedis`. Verificar con tests unitarios con un
  cliente falso que cuelga: la espera no pasa del plazo, se cuenta el error, nunca hay más de 8
  hilos ni operaciones en curso con 50 pedidos simultáneos, y con todo ocupado se sigue con la base.
- [x] 6.4 Escritura ordenada (design D10): la copia como hash `d`/`v`, script Lua que descarta una
  marca más vieja, y `escribir(inventario, leido_en)` en el puerto, `SinCache`, la caché falsa,
  `RefrescarDisponibilidad` y `ConsultarDisponibilidad`, que toman la marca antes de leer la base.
  Una clave de otro tipo cuenta como fallo y se reemplaza. Verificar con tests de integración que
  una escritura con marca vieja no pisa una nueva, en los dos escenarios nuevos de la spec.
- [x] 6.5 El aviso `cache_deshabilitada` se loguea al arrancar la app (lifespan), como pide la spec.
  Verificar con un test.
- [x] 6.6 Tests de integración con Redis de testcontainers: Redis detenido con consultas
  simultáneas, resolución lenta del nombre (`getaddrinfo` demorado), Redis vivo pero lento
  (`CLIENT PAUSE`), recuperación con una sola prueba y consultas concurrentes con Redis sano y
  contadores exactos. Verificar que cada consulta termina en el plazo más el tiempo de la base.
- [x] 6.7 Documentar en el README y en el design el problema pendiente de los locks, los límites
  de invitados y los breakers con `pybreaker`, para un change aparte; no modificarlos.
- [x] 6.8 Correr la suite completa de sales, `ruff check`, `ruff format --check` y
  `openspec validate --strict`; reconstruir sales con Docker, repetir las mediciones de 6.1 y
  comparar antes y después.

## Workflow follow-up

- Probar en local con el usuario antes de commitear (pedido explícito).
- Archivar el change con su entrada en `docs/bitacora.md` y actualizar el issue 03 de
  `.scratch/estrategia-de-cache/` a `done` cuando se mergee. Ese archivo está en `service/platform`
  y `dev`, no en `service/sales`.
