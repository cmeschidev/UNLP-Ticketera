## Context

- `ticketera-estadisticas` define:
  - el contrato (`EstadoServicio`, `Numero`, `Tabla`, `Dependencia`);
  - la ruta `RUTA`;
  - los roles (`rol_lector`, `roles_de_lectura`).

  Identity ya lo usa: `etapa2-identity-estadisticas` está en `dev`.
- El dashboard ya consulta `GET /api/v1/estadisticas` de notifications con el token del cliente
  `dashboard`, que tiene `notifications:stats_reader`. Hoy recibe 404 y muestra "todavía no publica
  estadísticas".
- Notifications tiene:
  - una cola en PostgreSQL: la tabla `notificacion`, con `estado` (`pendiente`, `enviada`, `fallida`),
    `canal` (`email`, `sms`), `creada_en`, y los índices `ix_notificacion_entrega` (`estado`,
    `proximo_intento_en`) e `ix_notificacion_creada`;
  - un `/health/ready` que chequea la base (`SELECT 1`) y Redis (`PING`) en hilos, con `_db_ok` y
    `_redis_ok` dentro de `health.py`;
  - tres circuit breakers de pybreaker (`smtp`, `sms`, `identity`) con su estado en Redis bajo
    `notifications:breaker:<nombre>`, compartido entre procesos. Los crea el `Container` de forma
    perezosa: `canales[Canal.EMAIL].breaker`, `canales[Canal.SMS].breaker` y `directorio.breaker`.
    Si Redis falla al leer el estado, pybreaker devuelve `closed`.

## Goals / Non-Goals

**Goals:**
- Publicar el estado de notifications con el contrato común: la cola, los envíos recientes y si el SMTP,
  el SMS e identity están aceptando pedidos.
- Usar el mismo criterio de salud que `/health/ready`.
- Autorización estricta, igual que en identity: el rol de lectura de servicio no vale con un token de
  usuario.

**Non-Goals:**
- El mini dashboard de notifications. Queda para un change propio.
- El atraso del consumidor de los streams de Redis (`XPENDING` y lag): queda para más adelante si hace
  falta.
- Historia o series temporales.
- Caché en notifications: el dashboard ya guarda la respuesta 25 s.
- Probar activamente el SMTP (conectarse en cada pedido): el circuito ya refleja las entregas reales.

## Decisions

### 1. Endpoint

`GET /api/v1/estadisticas`, sin parámetros, con respuesta `EstadoServicio` (`response_model`).

| Código | Cuándo |
|---|---|
| 200 | estado válido. También con la base caída (salud `caido`, sin indicadores) |
| 401 | sin token o token inválido |
| 403 | usuario sin `admin` ni `notifications:admin`; servicio sin `notifications:stats_reader`; usuario que solo tiene `notifications:stats_reader` |

Ejemplo:

```json
{"servicio": "notifications", "version": "0.2.0", "salud": "degradado", "calculado_en": "2026-12-14T21:00:00Z",
 "dependencias": [{"nombre": "postgres", "tipo": "base", "estado": "ok"},
                  {"nombre": "redis", "tipo": "redis", "estado": "ok"},
                  {"nombre": "smtp", "tipo": "smtp", "estado": "caido", "detalle": "circuito abierto"},
                  {"nombre": "sms", "tipo": "otro", "estado": "ok"},
                  {"nombre": "identity", "tipo": "otro", "estado": "ok"}],
 "indicadores": [
   {"tipo": "numero", "clave": "envios_pendientes", "etiqueta": "Envíos pendientes", "valor": 4},
   {"tipo": "numero", "clave": "pendiente_mas_antiguo", "etiqueta": "Pendiente más antiguo", "valor": 12, "unidad": "min"},
   {"tipo": "numero", "clave": "enviadas_24h", "etiqueta": "Enviadas (24 h)", "valor": 5},
   {"tipo": "numero", "clave": "fallidas_24h", "etiqueta": "Fallidas (24 h)", "valor": 2},
   {"tipo": "tabla", "clave": "envios_por_canal", "etiqueta": "Envíos por canal",
    "columnas": ["canal", "pendientes", "enviadas_24h", "fallidas_24h"],
    "filas": [["email", 3, 5, 2], ["sms", 1, 0, 0]]}]}
```

`version` sale de `importlib.metadata.version("notifications")`.

### 2. Autorización

Una dependencia `lector_de_estadisticas` sobre `current_principal`, igual a la de identity:
- con un token de servicio exige `notifications:stats_reader`;
- con un token de usuario exige `admin` o `notifications:admin`.

Se repite en cada servicio en lugar de moverla a `ticketera-estadisticas`: el paquete es solo el formato
y no depende de `ticketera-auth`. Si un tercer servicio la copia igual, se evalúa moverla a
`ticketera-auth`.

### 3. Caso de uso y repositorio

- `application/estadisticas.py`: `ConsultarEstadisticas(deps)()` devuelve una vista
  `EstadisticasView(por_canal: dict[Canal, ConteoCanal], pendiente_mas_antiguo: datetime | None)` y
  calcula los totales a partir de esa vista. Lee en una unidad de trabajo sin `commit`, con el reloj de
  `deps` (las últimas 24 h son `ahora - 24 h`). La capa de aplicación no depende del contrato.
- Puerto nuevo en `NotificacionRepository`:
  - `contar_por_canal(desde: datetime) -> dict[Canal, ConteoCanal]`, con `ConteoCanal(pendientes,
    enviadas, fallidas)`. Los pendientes se cuentan todos, y los enviados y fallidos solo entre los
    creados desde `desde`;
  - `pendiente_mas_antiguo() -> datetime | None` (`min(creada_en)` de los pendientes).
- SQL:
  - un `SELECT canal, count(*) FILTER (...)` con `GROUP BY canal`, sobre
    `estado = 'pendiente' OR creada_en >= :desde`;
  - un `min(creada_en)` de los pendientes.

  Las dos consultas usan índices y no bloquean filas. No usan `FOR UPDATE`, así que no compiten con el
  worker, que toma pendientes con `SKIP LOCKED`.
- Un canal sin filas aparece en cero: la vista siempre trae `email` y `sms`.

### 4. Salud y dependencias

- `_db_ok` y `_redis_ok` pasan de `health.py` a `api/dependencias.py`, con `chequear(request)`, igual que
  en identity. `/health/ready` no cambia.
- Estado de los circuitos: una función de la presentación lee `breaker.current_state` de los tres
  breakers del contenedor:
  - `open` → `caido` con el detalle "circuito abierto";
  - `half-open` → `ok` con el detalle "circuito en prueba";
  - `closed` → `ok`.
- **Solo se leen con Redis disponible.** Si Redis no responde, los tres se informan en `ok` con el
  detalle "sin datos del circuito", sin tocar Redis. Así se evita esperar otra vez el timeout del cliente
  de Redis (unos 4 s en Docker cuando el contenedor está detenido) y que pybreaker devuelva `closed` como
  si supiera el estado.
- Orden del endpoint:
  1. `chequear` en paralelo, en hilos;
  2. si la base falla: `caido`, sin indicadores y sin leer los circuitos;
  3. si no: el caso de uso y la lectura de los circuitos en hilos. Una excepción de la base en ese
     momento también da `caido`;
  4. la salud es `degradado` si falla Redis o hay algún circuito abierto. Si no, es `ok`.

```text
dashboard ──GET /api/v1/estadisticas (token servicio)──▶ notifications
notifications: lector_de_estadisticas ─▶ [db_ok ∥ redis_ok]
   ─▶ (db ok) ConsultarEstadisticas ∥ (redis ok) estado de breakers ─▶ EstadoServicio
```

### 5. Contexto, concurrencia y compose

- **Contexto:** solo notifications. No cambia ningún agregado ni hay eventos nuevos. Es una interacción
  sync dashboard → notifications.
- **Concurrencia:** solo lee. Pedidos simultáneos no toman envíos ni cambian el estado de los breakers:
  leer `current_state` no los transiciona.
- **Compose:** sin cambios. El cliente `dashboard` ya tiene `notifications:stats_reader`.

## Risks / Trade-offs

- **El circuito no es una prueba activa:** si no hubo envíos, el circuito del SMTP sigue cerrado aunque
  el SMTP esté caído. Es aceptable: el panel ya consulta Mailpit directamente, y el pendiente más antiguo
  crece si la entrega se traba.
- **Ventana de 24 h por fecha de creación:** un envío creado hace 25 h que falló hace 1 h no cuenta en
  `fallidas_24h`. Se elige `creada_en` porque tiene índice y la tabla no guarda la fecha de la falla.
- **Ramas:** el change sale de `dev`. Antes del PR a `service/notifications` hace falta un PR de
  sincronización (`feature/notifications/...-sync-dev`), porque `service/notifications` no tiene
  `ticketera-estadisticas`.
