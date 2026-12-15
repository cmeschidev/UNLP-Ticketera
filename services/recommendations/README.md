# recommendations — Recomendaciones

Microservicio N = 6 de tiketeAR: interfaz Reflex en `http://localhost:3006` y API en
`http://localhost:8006` (Swagger en `/docs`).

Es el dueño de las **preferencias** de cada usuario (provincia, ciudad y tipos de evento), del
**registro de visualizaciones** y del **motor de recomendaciones**: un híbrido determinista (sin
ML) que combina entradas vendidas, historial de compras, preferencias explícitas y actividad
reciente. Consume catalog y sales solo por sus APIs, con el token de servicio `recommendations`
(roles `catalog:reader` y `sales:recommendations_reader`). Todavía no tiene caché propia ni
interfaz de dashboard (incrementos siguientes).

## Contratos

| Contrato | Dirección | Tipo | Si falla |
|---|---|---|---|
| `GET`/`PUT /api/v1/preferencias` | usuario → recommendations | sync, token de usuario (identity) | 401 sin token, 403 con token de servicio, 422 por campo |
| `POST /api/v1/vistas` | usuario → recommendations | sync, token de usuario (identity) | deduplica por (usuario, evento, minuto); 422 sin `evento_id` |
| `GET /api/v1/recommendations` | cliente → recommendations | sync; sesión opcional (anónimo = cold start) | catalog caído ⇒ 503 (o fallback ≤ 300 s); parciales explícitos en `avisos` |
| `GET /api/v1/cache/estadisticas` | admin o servicio → recommendations | sync, formato ADR-0003 | solo `admin`/`recommendations:admin` o rol `recommendations:stats_reader` (401/403) |
| `GET /api/v1/events` | recommendations → catalog | sync, token de servicio (`catalog:reader`) | una pasada paginada por pedido; sin lectura de la base de catalog |
| `GET /api/v1/usuarios/{id}/historial`, `GET /api/v1/estadisticas/eventos` | recommendations → sales | sync, token de servicio (`sales:recommendations_reader`) | si fallan, el motor degrada y avisa |
| JWKS de identity | identity → recommendations | sync, caché en memoria | 503 hasta que identity responda |

La identidad sale **siempre del access token** (`current_user`): ningún endpoint acepta un
`usuario_id` en el cuerpo ni en la URL, así nadie puede leer ni pisar lo de otro.

### Preferencias

```http
PUT /api/v1/preferencias
Authorization: Bearer <access token>

{"provincia": "Buenos Aires", "ciudad": "La Plata", "tipos": ["jazz", "folk"]}
```

- `GET` sin preferencias guardadas devuelve `{usuario_id, provincia: null, ciudad: null, tipos: []}`.
- `PUT` es un upsert completo: la zona vacía o en `null` la quita; `tipos` debe ser la lista
  vigente de catalog (`concierto`, `jazz`, `teatro`, `electronica`, `folk`, `danza`) con
  duplicados recortados. Se guarda como array JSONB (`tipos`).
- Errores 422 con la forma de FastAPI (`detail[].loc`, `loc` empieza con `body`).

### Visualizaciones

```http
POST /api/v1/vistas
Authorization: Bearer <access token>

{"evento_id": "900001"}
```

- Responde 200 con `{evento_id, vista_en}`. La deduplicación es por **(usuario, evento, minuto)**:
  repetir dentro del mismo minuto no crea otra fila (es la PK de la tabla `vista`).
- **Ventana de actividad:** el motor consume las vistas de las **últimas 24 horas**
  (`VistaRepository.recientes`, índice `(usuario_id, vista_en)`) para «porque viste» y como
  señal de tipo en «recomendados para vos».
- **Retención:** las vistas de más de 30 días (`RECOMMENDATIONS_RETENCION_VISTAS_DIAS`) se purgan
  al registrar una vista nueva, con un `DELETE` indexado por `vista_en`. No hay tarea aparte:
  si el servicio deja de recibir vistas, las filas viejas quedan hasta la próxima, que es el
  comportamiento buscado (el dato solo sirve para la ventana de 24 h).

## Motor de recomendaciones

```http
GET /api/v1/recommendations?limite=5&provincia=Buenos%20Aires&ciudad=La%20Plata&evento_id=900001
```

Tres estrategias, cada una con `puntaje` normalizado [0,1] y `motivos` (máx. 3) derivados de
las señales que efectivamente aportaron:

| Estrategia (`clave`) | Señales y pesos |
|---|---|
| `populares_en_tu_zona` | popularidad (entradas vendidas) **0,70** · localidad **0,20** · proximidad temporal **0,10**. Con zona elegida filtra a esa zona (fallback global si no queda nada). |
| `recomendados_para_vos` | historial-tipo 0,25 · historial-zona 0,15 · preferencias-tipo 0,15 · popularidad 0,15 · historial-organizador 0,10 · preferencias-zona 0,10 · vistas-tipo 0,10 |
| `porque_viste` | similitud con el evento de contexto (o lo visto en 24 h): tipo 0,40 · localidad 0,25 · lugar 0,20 · organizador 0,15 (manda la mejor semilla) |

Reglas:

- **Normalización:** cada señal vale [0,1]; la ausente (sin historial, sales caído, sin zona,
  sin tipo) se excluye y el resto se renormaliza. Los pesos viven en `domain/motor.py` (`Pesos`).
- **Zona explícita manda:** `provincia`/`ciudad` de la consulta reemplazan a las guardadas y
  acotan la pasada de candidatos en catalog.
- **Exclusiones:** pasados, venta aún no abierta o ya cerrada y ya comprados no aparecen. La
  venta **cierra 1 hora antes del inicio** (misma regla que sales): un evento de hoy que
  empieza en menos de 1 h ya no se ofrece. El contexto se excluye de «porque viste».
  Desempate determinista: puntaje desc, inicio, nombre, id.
- **Afinidad histórica sin N+1:** el historial se pide antes que los candidatos y la ventana
  de la pasada llega hasta la compra más antigua (máx. `RECOMMENDATIONS_VENTANA_PERFIL_MAX_DIAS`
  = 365), así una compra de hace 120 días puntúa sin una consulta por evento comprado.
- **Tope de candidatos:** `RECOMMENDATIONS_MAXIMO_CANDIDATOS` (500) cuenta solo eventos
  futuros; los pasados del perfil no lo consumen. Queda el sesgo inherente al orden de
  catalog (por fecha de inicio ascendente): los eventos lejanos más allá del tope no entran.
- **Decaimiento de vistas:** dentro de las 24 h, cada visualización pesa `0,5^(edad/12h)`;
  aplica a la señal de tipo en «recomendados» y como peso de semilla en «porque viste».
- **Cold start:** anónimo (o token de servicio, tratado como anónimo) responde con populares y
  recomendados por popularidad/proximidad; «porque viste» queda vacía sin contexto ni vistas.
- **Comparaciones para puntuar:** sin mayúsculas ni tildes (la API de catalog filtra sin
  tildes; el motor es apenas más permisivo al puntuar).
- **Avisos de parcialidad** (`avisos`): `sales_no_disponible` (sin historial ni popularidad),
  `catalogo_parcial` (faltó una página), `candidatos_de_cache` (últimos conocidos ante caída
  de catalog) y `populares_fallback_global` (sin eventos en la zona: populares respondió con
  la lista global).

### Evaluación offline

`uv run python services/recommendations/evaluacion_offline.py` corre el motor puro contra el
dataset generado (1.500 eventos, 300 personas sintéticas, compras/vistas simuladas con semilla
desde sus gustos declarados y vistas con timestamp; el género se mapea al tipo de catalog con
la correspondencia que ya usa el dataset, `generos.csv` → `tipo_catalog`, incluidos `fiesta/*`
y `cultura/*`; ver el docstring del script para los supuestos). Corrida de esta entrega:
**P@5 0,185 con historial+vistas+preferencias vs 0,115 solo con preferencias declaradas**
(+61 % relativo; Hit@5 0,390 vs 0,287); 61 % de los top-1 en la provincia de la persona;
«porque viste» top-1 con mismo lugar u organizador 71 %. Limitaciones: las compras simuladas
derivan de los mismos gustos que definen lo «relevante» (es una medida relativa entre
configuraciones, no precisión absoluta) y los vendidos son pseudoaleatorios con semilla (el
dataset no trae ventas).

## Servicios que consume

El cliente de servicio `recommendations` está aprovisionado en identity
(`SERVICE_CLIENT_RECOMMENDATIONS_SECRET`/`_ROLES` en el compose) con `catalog:reader` (para
`GET /api/v1/events`) y `sales:recommendations_reader` (para el historial y las estadísticas
de sales). La obtención de candidatos está abstraída en `ProveedorDeCandidatos` (una pasada
paginada por pedido, reutilizada por las tres estrategias y por el perfil).

## Caché (ADR-0003)

Redis compartido del compose, prefijo `recommendations:cache:`, TTL inicial de 60 s
(`RECOMMENDATIONS_CACHE_TTL_SEGUNDOS`):

| Dato | Clave | TTL | Se actualiza |
|---|---|---|---|
| Candidatos (pasada por zona/filtros) | `recommendations:cache:candidatos:<desde>:<maximo>:<desde_futuro>:<provincia>:<ciudad>` + `:ultimo` | 60 s (último conocido: hasta 300 s) | al vencer; nunca ante preferencias/vistas (es compartido) |
| Vendidos por evento | `recommendations:cache:ventas` | 60 s | al vencer (el historial personal no se cachea) |
| Resultados por estrategia | `recommendations:cache:resultado:<usuario\|anon>:<zona\|tipos_hash>:<contexto>:<estrategia>:<limite>` | 60 s | al guardar preferencias o registrar una vista nueva se borra `resultado:<usuario>:*` |

- **Nunca se cachea una respuesta degradada o parcial** (`avisos` no vacío): se recalcula en
  el pedido siguiente. Las claves de resultados de un usuario no sirven a otro.
- **Si Redis falla**, se lee de la fuente y se sigue. Cada operación tiene un plazo total de
  `RECOMMENDATIONS_CACHE_TIMEOUT_SEGUNDOS` (0,5 s), resolución del nombre de Redis incluida, y corre en
  un pool propio de 8 hilos. Un corte en memoria deja de consultarlo 10 s después de 5 fallos seguidos y
  luego prueba con una sola operación. Las escrituras no se esperan, y la lectura cuenta su acierto o
  fallo en el mismo viaje. Con Redis detenido o colgado, la respuesta tarda menos de 2 s (change
  `etapa2-recommendations-cache-sin-redis`). Apagada con `RECOMMENDATIONS_CACHE_HABILITADA=false`, no
  lee ni escribe.
- **Fallback de candidatos:** si catalog cae y el último barrido tiene ≤
  `RECOMMENDATIONS_FALLBACK_CANDIDATOS_MAX_SEGUNDOS` (300), se sirve ese barrido avisando
  `candidatos_de_cache`; la ventana de venta se revalida contra la hora actual al puntuar.
  Vencido el plazo, 503.
- **Estadísticas**: `GET /api/v1/cache/estadisticas` (solo `admin`, `recommendations:admin` o
  rol de servicio `recommendations:stats_reader`) con el formato común del ADR-0003
  (`datos.candidatos|resultados|ventas` con aciertos/fallos/tasa). Las claves
  `recommendations:cache:stats:<dato>:aciertos|fallos` espejan los contadores en Redis; se
  incrementan con la lectura misma, nunca aparte.

## Persistencia

Schema propio `recommendations` (usuario de base `recommendations`, aprovisionado por
`db-init` vía `SERVICES`): tablas `preferencia` (PK `usuario_id`, `tipos` JSONB), `vista`
(PK compuesta usuario/evento/minuto) y `log_entry`. Migraciones Alembic con el patrón de
Reflex (`reflex db migrate`), igual que notifications.

## Configuración

| Variable | Default (compose) | Uso |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://recommendations:…@db:5432/ticketera` | base propia |
| `RECOMMENDATIONS_RETENCION_VISTAS_DIAS` | `30` | retención de vistas |
| `RECOMMENDATIONS_CATALOG_URL` / `RECOMMENDATIONS_SALES_URL` / `RECOMMENDATIONS_IDENTITY_URL` | URLs internas (`http://catalog:8002`, `http://sales:8003`, `http://identity:8001`) | clientes del motor |
| `RECOMMENDATIONS_MAXIMO_CANDIDATOS` | `500` | tope de candidatos traídos de catalog por pedido |
| `RECOMMENDATIONS_VENTANA_PERFIL_DIAS` | `90` | ventana hacia atrás para resolver compras/vistas del perfil |
| `RECOMMENDATIONS_VENTANA_PERFIL_MAX_DIAS` | `365` | tope de esa ventana cuando el historial es más viejo |
| `REDIS_URL` | `redis://redis:6379/0` | caché compartida (ADR-0003) |
| `RECOMMENDATIONS_CACHE_HABILITADA` | `true` | interruptor de caché del servicio |
| `RECOMMENDATIONS_CACHE_TTL_SEGUNDOS` | `60` | TTL de candidatos, vendidos y resultados |
| `RECOMMENDATIONS_CACHE_TIMEOUT_SEGUNDOS` | `0.5` | timeout por operación de caché (conexión: 0,2 s) |
| `RECOMMENDATIONS_FALLBACK_CANDIDATOS_MAX_SEGUNDOS` | `300` | antigüedad máxima del fallback de candidatos |
| `SERVICE_CLIENT_ID` / `SERVICE_CLIENT_SECRET` | `recommendations` / secreto de desarrollo | token de servicio |
| `AUTH_JWKS_URL`, `AUTH_ISSUER`, … | ver `.env.example` | validación de tokens (ticketera-auth) |

La estrategia de recomendación y sus alternativas están en `docs/adr/0005-estrategia-de-recomendacion-hibrida-de-eventos.md`.
La landing pública de catalog (`/events`) muestra estos resultados en su columna lateral de
recomendaciones, eligiendo zona sin sesión y preferencias con sesión; ver el README de catalog.
