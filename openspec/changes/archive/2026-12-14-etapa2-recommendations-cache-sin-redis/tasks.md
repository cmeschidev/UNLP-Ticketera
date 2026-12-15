## 1. Caché

- [x] 1.1 Copiar `CorteDeCache` y `EjecutorConPlazo` de sales en `recommendations/infrastructure/cache.py` y reemplazar `BreakerEnMemoria`
- [x] 1.2 `CacheRedis.obtener` con plazo total y lectura + contador en un script de Lua; sin `INCR` aparte
- [x] 1.3 `guardar` en segundo plano con `lanzar`; `borrar_con_patron` con plazo
- [x] 1.4 `ProveedorConCache` y `VentasConCache` leen con `asyncio.to_thread`

## 2. Pruebas

- [x] 2.1 Unit: corte (abre a los 5 fallos, una sola prueba a los 10 s), plazo con un Redis que cuelga, escritura que no espera
- [x] 2.2 Unit: 10 solicitudes simultáneas al motor con un Redis colgado responden en menos de 2 s
- [x] 2.3 Integración (testcontainers): contadores en Redis con la lectura; suite y ruff del servicio
- [x] 2.4 Docker: con `redis` detenido, 10 solicitudes simultáneas a `GET /api/v1/recommendations` en menos de 2 s

## 3. Documentación

- [x] 3.1 README del servicio y entrada en `docs/bitacora.md`
