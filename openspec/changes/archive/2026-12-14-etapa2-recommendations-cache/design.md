## Context

El motor del incremento 4 ya concentra la obtención de candidatos en `ProveedorDeCandidatos`
y consume sales por dos agregados. El ADR-0003 fija las reglas comunes de caché para
catalog/sales (TTL + versión/invalidación, breaker en memoria, timeouts, interruptor,
estadísticas con formato común) y anticipa que recommendations se sume a esa misma caché con
su propia fila. Se implementa solo en este microservicio; no se toca la caché de catalog ni
la de sales en desarrollo paralelo.

## Decisiones

- **Claves.**
  - Candidatos: `recommendations:cache:candidatos:<desde>:<maximo>:<desde_futuro>:<provincia>:<ciudad>`
    (la zona de la consulta acota la pasada en catalog; sin zona es global). Compartida entre
    usuarios. Último barrido bueno en la misma clave sufijo `:ultimo`, con marca de tiempo.
  - Ventas agregadas: `recommendations:cache:ventas` (el dict de vendidos). El historial
    personal no se cachea: cambia con cada compra y la invalidación cruzada no existe; lo
    cubre el TTL del resultado si hiciera falta (no, alcanza con no cachearlo).
  - Resultados: `recommendations:cache:resultado:<usuario|anon>:<zona>|<tipos_hash>:<contexto>:<estrategia>:<limite>`.
- **TTL 60 s** inicial en las tres, configurable (`RECOMMENDATIONS_CACHE_TTL_SEGUNDOS`).
- **Invalidación**: guardar preferencias o registrar una vista nueva borra
  `resultado:<usuario>:*` (SCAN acotado). Una vista duplicada en el mismo minuto no invalida.
  Las compras nuevas no invalidan (no hay señal desde sales): el TTL acota la obsolescencia.
- **Nunca cachear degradado**: si `avisos` no está vacío (sales caído, página faltante,
  fallback de cache o fallback geográfico), no se guarda resultado; los candidatos parciales
  tampoco se guardan como pasada completa (solo quedan como último conocido si no había).
- **Fallback ante caída de catalog**: último barrido con antigüedad ≤ 300 s
  (`RECOMMENDATIONS_FALLBACK_CANDIDATOS_MAX_SEGUNDOS`, marca guardada en el valor); al
  puntuar, la ventana de venta se revalida con la hora actual, así un evento que cerró
  durante la caída no se recomienda. La respuesta avisa `candidatos_de_cache`.
- **Breaker y estadísticas del ADR**: breaker en memoria (5 fallos ⇒ 10 s), timeouts
  0,5 s/0,2 s (`RECOMMENDATIONS_CACHE_TIMEOUT_SEGUNDOS`), contadores por dato
  (candidatos/resultados/ventas) en el proceso y espejo best-effort en Redis
  (`recommendations:cache:stats:<dato>:hit|miss`); errores de Redis en memoria.
  `GET /api/v1/cache/estadisticas` con `admin`, `recommendations:admin` o el rol de servicio
  `recommendations:stats_reader`, con el JSON común del ADR-0003.
- **Afinidad histórica sin N+1**: el historial se pide antes que los candidatos; la pasada
  arranca en la compra más antigua (≤ 365 días), así compras viejas resuelven tipo/
  organizador/zona contra el mismo mapa. Costo por pedido acotado por el tope de futuros.
- **Sesgo del tope**: `maximo_candidatos` cuenta solo eventos desde hoy; los pasados de
  perfil no lo consumen. Queda sesgo hacia fechas próximas (orden ascendente de catalog),
  documentado como limitación.

## Fuera de alcance

La interfaz, la réplica alimentada por eventos (Streams/outbox) y las señales semánticas:
quedan registradas como evoluciones en el ADR-0005.
