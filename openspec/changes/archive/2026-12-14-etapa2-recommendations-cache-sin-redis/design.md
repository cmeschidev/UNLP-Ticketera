## Context

`recommendations/infrastructure/cache.py` (de `etapa2-recommendations-cache`) envuelve Redis con
`CacheRedis`, un `BreakerEnMemoria` y dos proveedores (`ProveedorConCache`, `VentasConCache`).
Sales ya resolvió el mismo problema en `sales/infrastructure/cache_inventario.py` con
`CorteDeCache` y `EjecutorConPlazo`, medido en Docker: con Redis caído, 10 lecturas simultáneas
bajaron de 19 s a 0,57 s.

## Goals / Non-Goals

**Goals:** menos de 2 s por solicitud con Redis caído o colgado; la caché sigue igual con Redis sano.

**Non-Goals:** extraer un paquete común de caché (cada servicio conserva su copia, para que el PR
toque solo recommendations); cambiar claves, TTL o el endpoint de estadísticas.

## Decisions

- **D1. Plazo total con `EjecutorConPlazo`.** Copia del de sales: pool de 8 hilos y un semáforo que
  se suelta cuando el hilo termina, no cuando vence el plazo. Así una operación colgada en el DNS no
  hace esperar más de 0,5 s y nunca hay más de 8 operaciones vivas. Alternativa descartada: solo
  timeouts de socket, que no cubren `getaddrinfo`.
- **D2. `CorteDeCache` en lugar de `BreakerEnMemoria`.** Agrega el estado de prueba: pasados los 10 s
  una sola operación prueba Redis y el resto sigue con la fuente. Sin eso, al reabrirse todas las
  solicitudes concurrentes vuelven a esperar el plazo.
- **D3. Lectura y contador en un viaje.** Un script de Lua hace `GET` e `INCR` del contador que
  corresponda. Si Redis no responde, el fallo se cuenta solo en memoria. Se usa `EVAL` (no
  `register_script`) para que el cliente falso de los tests siga siendo simple.
- **D4. Escrituras en segundo plano.** `guardar` usa `EjecutorConPlazo.lanzar`: no espera, y sin lugar
  libre descarta la escritura (el TTL corrige). `borrar_con_patron` (invalidación) sí espera, con el
  plazo, porque corre en los casos sincrónicos y un resultado viejo no debe quedar.
- **D5. Fuera del event loop.** `ProveedorConCache` y `VentasConCache` llaman a `obtener` con
  `asyncio.to_thread`, como ya hacía el motor.

## Risks / Trade-offs

- Una escritura descartada cuesta un miss más adelante → aceptable, el TTL es de 60 s.
- Con Redis caído, las primeras solicitudes esperan un plazo por lectura (hasta 3 lecturas antes de
  que se abra el corte) → el peor caso es de unos 1,5 s, por debajo del objetivo.
