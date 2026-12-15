## 1. Base de la caché

- [x] 1.1 `CATALOG_CACHE_HABILITADA` y `CACHE_TIMEOUT_SEGUNDOS` en `settings.py`
- [x] 1.2 `infrastructure/cache_listado.py`: `CorteDeCache`, `EjecutorConPlazo`, `CacheDeListadoRedis` (lectura con Lua, escritura en segundo plano, suba de versión, estadísticas) y la serialización del `ResultadoListado`
- [x] 1.3 Puerto `CacheDeListado` y `SinCacheDeListado`; el container arma una u otra y avisa si está apagada

## 2. Casos de uso y API

- [x] 2.1 `ListarEventos` usa la caché; la API, la landing y el polling pasan la del container
- [x] 2.2 `PublicarEvento` sube la versión después del commit; la API y la página del owner la pasan antes de avisar a sales
- [x] 2.3 `Cache-Control: public, max-age=10` en `GET /api/v1/events`
- [x] 2.4 `GET /api/v1/cache/estadisticas` con su autorización

## 3. Pruebas

- [x] 3.1 Unit: lectura repetida sale de la caché, publicar invalida, borrador nunca aparece, interruptor apagado, header, endpoint con y sin autorización
- [x] 3.2 Unit: corte y plazo con un Redis colgado; la suba de versión que falla no corta la publicación
- [x] 3.3 Integración (testcontainers): contadores, versión antes del aviso, serialización ida y vuelta
- [x] 3.4 Suite y ruff del servicio
- [x] 3.5 Docker: segunda lectura con acierto, publicar y ver el evento enseguida, con Redis detenido el listado responde

## 4. Documentación

- [x] 4.1 README del servicio, issue 02 en `done` y entrada en `docs/bitacora.md`
