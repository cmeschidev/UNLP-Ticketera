## Context

- `ticketera-estadisticas` define el contrato (`EstadoServicio`, `Numero`, `Tabla`, `Dependencia`), la
  ruta `RUTA` y los roles (`rol_lector`, `roles_de_lectura`). Llegó a `dev` con
  `etapa2-platform-dashboard-central`.
- El dashboard ya consulta `GET /api/v1/estadisticas` de identity con el token del cliente `dashboard`,
  que tiene `identity:stats_reader`. Hoy recibe 404 y muestra "todavía no publica estadísticas".
- Identity tiene:
  - una arquitectura en capas (`domain`, `application`, `infrastructure`, `presentation`) con repositorios
    SQL síncronos y una unidad de trabajo (`SqlUnitOfWork`);
  - un `/health/ready` que chequea la base (`SELECT 1`) y Redis (`PING`) en hilos;
  - `SqlSolicitudes.contar_pendientes()`, que ya existe;
  - el outbox, con `published_at` indexado.
- `ticketera-auth`:
  - `require_roles(..., servicios=True)` acepta cualquier token que tenga alguno de los roles;
  - `Principal.is_service` distingue un token de servicio de uno de usuario.

## Goals / Non-Goals

**Goals:**
- Publicar el estado de identity con el contrato común, con conteos baratos y exactos.
- Mismo criterio de salud que `/health/ready`, sin chequear dos veces de formas distintas.
- Autorización estricta: el rol de lectura de servicio no se puede usar con un token de usuario.

**Non-Goals:**
- El mini dashboard de identity (página para `identity:admin`): change propio.
- Historia, series temporales o métricas de rendimiento (logins por minuto, latencias).
- Caché en identity: el dashboard ya guarda la respuesta 25 s.
- Cambios en el dashboard o en el compose.

## Decisions

### 1. Endpoint

`GET /api/v1/estadisticas`, sin parámetros, con respuesta `EstadoServicio` (`response_model`).

| Código | Cuándo |
|---|---|
| 200 | estado válido. También con la base caída (salud `caido`, sin indicadores) |
| 401 | sin token o token inválido |
| 403 | usuario sin `admin` ni `identity:admin`; servicio sin `identity:stats_reader`; usuario que solo tiene `identity:stats_reader` |

Ejemplo:

```json
{"servicio": "identity", "version": "0.2.0", "salud": "ok", "calculado_en": "2026-12-14T15:30:00Z",
 "dependencias": [{"nombre": "postgres", "tipo": "base", "estado": "ok"},
                  {"nombre": "redis", "tipo": "redis", "estado": "ok"}],
 "indicadores": [
   {"tipo": "numero", "clave": "usuarios_activos", "etiqueta": "Usuarios activos", "valor": 5},
   {"tipo": "numero", "clave": "usuarios_inactivos", "etiqueta": "Usuarios desactivados", "valor": 0},
   {"tipo": "tabla", "clave": "usuarios_por_rol", "etiqueta": "Usuarios activos por rol",
    "columnas": ["rol", "activos"], "filas": [["admin", 1], ["customer", 3], ["event_owner", 1]]},
   {"tipo": "numero", "clave": "solicitudes_pendientes", "etiqueta": "Solicitudes de roles pendientes", "valor": 0},
   {"tipo": "numero", "clave": "eventos_sin_publicar", "etiqueta": "Eventos del outbox sin publicar", "valor": 0}]}
```

`version` sale de `importlib.metadata.version("identity")`.

### 2. Autorización propia del endpoint

Una dependencia `lector_de_estadisticas` sobre `current_principal`:
- con un token de servicio exige `identity:stats_reader` (`rol_lector("identity")`);
- con un token de usuario exige `admin` o `identity:admin` (`roles_de_lectura("identity")`);
- si no cumple, responde 403.

**Alternativa descartada:** `require_roles(*roles_de_lectura, rol_lector, servicios=True)`. Es más corta,
pero un administrador podría asignarle `identity:stats_reader` a una cuenta de persona, y esa cuenta
podría leer las estadísticas sin ser administradora. El README de `ticketera-estadisticas` muestra la
forma corta; se actualiza para recomendar esta.

### 3. Caso de uso y repositorios

- `application/estadisticas.py`: `ConsultarEstadisticas(deps)()` devuelve una vista
  `EstadisticasView(activos, inactivos, por_rol: list[tuple[str, int]], solicitudes_pendientes,
  eventos_sin_publicar)`. Todo se lee en una sola unidad de trabajo de solo lectura, sin `commit`.
  La capa de aplicación no depende del contrato: la presentación arma el `EstadoServicio`.
- Puertos nuevos:
  - `UsuarioRepository.contar_por_estado() -> tuple[int, int]`;
  - `UsuarioRepository.contar_activos_por_rol() -> list[tuple[str, int]]`;
  - `Outbox.contar_sin_publicar() -> int`.

  `SolicitudRolRepository.contar_pendientes()` ya existe.
- SQL:
  - un `GROUP BY activo` sobre `usuario`;
  - un `JOIN usuario_rol` con `activo` verdadero, `GROUP BY rol ORDER BY rol`;
  - un `count(*)` del outbox con `published_at IS NULL`.

  Son consultas indexadas o sobre tablas chicas, sin bloqueos.

### 4. Salud y dependencias

Los chequeos `_db_ok` y `_redis_ok` de `health.py` pasan a un módulo compartido de la presentación
(`api/dependencias.py`). Así `/health/ready` y las estadísticas usan el mismo criterio. El endpoint:
1. corre los dos chequeos en paralelo, en hilos;
2. si la base falla, responde salud `caido` con las dependencias y sin indicadores, sin intentar los
   conteos;
3. si no, corre el caso de uso en un hilo. Una excepción de la base en ese momento también da `caido`;
4. la salud es `ok`, o `degradado` si Redis falla.

```text
dashboard ──GET /api/v1/estadisticas (token servicio)──▶ identity
identity: lector_de_estadisticas ─▶ [db_ok ∥ redis_ok] ─▶ ConsultarEstadisticas (si db ok) ─▶ EstadoServicio
```

### 5. Contexto, concurrencia y compose

- **Contexto:** solo identity. No hay agregados que cambien ni eventos de dominio nuevos. Es una
  interacción sync dashboard → identity: si identity falla, el dashboard ya lo muestra con su motivo.
- **Concurrencia:** solo lee. Pedidos simultáneos usan conexiones del pool y no necesitan bloqueos ni
  idempotencia.
- **Compose:** sin cambios. El cliente `dashboard` ya tiene `identity:stats_reader`, sin contenedores ni
  puertos nuevos. Los datos demo (admin, owner, cliente) alcanzan para ver la tabla por rol.

## Risks / Trade-offs

- **Conteo por pedido:** con muchas cuentas, el `GROUP BY` crece. Se mitiga con la caché de 25 s del
  dashboard y con los índices existentes. Si hiciera falta, se agrega una caché en identity en otro change.
- **Base caída con 200:** devolver 200 con salud `caido` en lugar de 503 deja que el dashboard muestre la
  versión y las dependencias aunque no haya indicadores. Lo que dice si el servicio está disponible
  sigue siendo `/health/ready`.
- **Ramas:** el change sale de `dev`, porque `service/identity` está 54 commits atrás y no tiene
  `ticketera-estadisticas`. Antes del PR a `service/identity` hace falta un PR de sincronización
  (`feature/identity/...-sync-dev`), o el diff va a incluir esos commits.
