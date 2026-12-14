# Design

## Context

- **Bounded context:** identity. El único servicio externo involucrado es notificaciones, que identity
  llama para el envío directo. Ver proposal.md para el porqué.
- **Agregados:**
  - `Usuario`: alta, roles, estado y, ahora, la contraseña restablecida.
  - `SolicitudRol`: su aprobación y la asignación directa ya cierran la solicitud en la misma
    transacción que los cambios de roles.
  - Uno nuevo, el token de recuperación.
- **Eventos:**
  - salen por la outbox a `identity.usuario` e `identity.solicitud_rol`, con los nombres con punto de
    `etapa2-identity-nombres-redis`;
  - se construyen en `domain/events.py`;
  - `aplicar_cambios_de_roles` registra cada `RolAsignado`/`RolRevocado` solo si cambió una fila.
- **Limitador:** el de Redis cuenta con ventana fija (`INCR` + `EXPIRE NX`) y falla abierto con
  `LimitadorNoDisponible`.
- **Sesiones:** `SesionRepository.revocar_de_usuario` ya existe y lo usa la desactivación.
- **Token de servicio:** identity firma sus propios tokens. Los de servicio salen de
  `TokenIssuer.emitir_servicio`, el mismo emisor que usa `POST /api/v1/oauth/token`. En el compose
  existe el cliente `identity` con `notifications:send`.
- **Prior art del envío directo:** el cliente de notificaciones de sales.
  - Usa `POST /api/v1/envios` con `Idempotency-Key` y timeout de 3 s.
  - Reintenta una vez ante timeout, error de red o 5xx.
  - El destinatario va por email y el código como parámetro secreto.

## Goals / Non-Goals

**Goals:**
- Contratos de contacto y campos de eventos que el change de notificaciones pueda consumir sin
  volver a tocar identity.
- Recuperación de contraseña sin enumeración de cuentas y sin dejar tokens vivos que no llegaron.

**Non-Goals:**
- Las plantillas y las reglas de notificaciones: son de `etapa2-notifications-avisos-identity`.
- Circuit breaker hacia notificaciones (ver Risks).
- Cambio de contraseña con sesión iniciada, cambio de email y verificación de email.

## Decisions

### D1. Contratos de contacto

| Método y ruta | Rol | Respuesta | Errores |
|---|---|---|---|
| `GET /api/v1/users/{user_id}/contact` | servicio con `identity:contact_reader` | 200 `ContactoOut` | 401, 403, 404 |
| `GET /api/v1/users/contacts?role=admin` | servicio con `identity:contact_reader` | 200 `list[ContactoOut]` | 401, 403, 422 |

- `ContactoOut` = `{user_id: str, email: str, nombre: str, registro_pendiente: bool}`. Es el cuerpo que
  notificaciones ya espera; solo cambia la ruta.
- Se usa `require_service("identity:contact_reader")` de `ticketera-auth`, que da 401 al anónimo y 403
  al token de usuario o sin rol.
- `role` es un `Literal["admin"]` en la query, así que otro valor da 422 por validación.
- La ruta `/contacts` se declara antes de `/{usuario_id}` para que no la capture.
- Los admins salen de una consulta: cuentas activas con un rol en `{admin, identity:admin}`, sin
  repetidos y ordenadas por email. No se pagina: los admins son pocos.
- Casos de uso nuevos: `ConsultarContacto` y `ListarContactosAdmin`.
- **Alternativa descartada:** mantener `/api/v1/usuarios/...`. Se eligió el prefijo `users` porque es
  el que usa todo identity. El cliente de notificaciones se ajusta en el change siguiente.

### D2. Campos nuevos en los eventos

- **`origen`:**
  - `events.usuario_registrado` recibe `origen` y lo agrega a los datos.
  - `Usuario.registrar` lo recibe con `registro` por defecto, y `_AsegurarUsuario` pasa `sistema`.
- **`solicitud_id`:**
  - `events.rol_asignado` y `events.rol_revocado` reciben `solicitud_id: str | None` y solo lo
    agregan si no es `None`.
  - `Usuario.asignar_rol` recibe `solicitud_id` opcional y lo pasa a los dos cambios (el rol y el
    `customer` que se quita).
  - `AprobarSolicitud` lo pasa siempre.
  - `AsignarRol` consulta primero la solicitud pendiente de ese rol y pasa su id si existe. Hoy la
    consulta después; se invierte el orden dentro de la misma transacción.
- Los eventos siguen en versión 1: son campos aditivos.

### D3. Token de recuperación

Tabla `token_recuperacion`:

| Columna | Tipo | Notas |
|---|---|---|
| `usuario_id` | varchar(36) | PK, FK a `usuario` con `ON DELETE CASCADE` |
| `token_hash` | varchar(64) | único; SHA-256 del token, como el refresh token |
| `creado_en` | timestamptz | |
| `vence_en` | timestamptz | `creado_en` + 30 min |
| `usado_en` | timestamptz | nulo mientras no se use |

- **Un token por cuenta:** la PK es `usuario_id`, así que guardar uno nuevo es un upsert
  (`INSERT ... ON CONFLICT (usuario_id) DO UPDATE`) que reemplaza el anterior. Eso anula el link
  viejo sin más lógica.
- **El token:** se genera con `secrets.token_urlsafe(32)` y en la base queda solo su hash.
- **Anulación tras una falla:** `DELETE ... WHERE usuario_id = ? AND token_hash = ?`. Solo borra el
  token recién creado, no uno que haya creado otro pedido después.
- **Consumo atómico:**

  ```sql
  UPDATE token_recuperacion SET usado_en = now
  WHERE token_hash = ? AND usado_en IS NULL AND vence_en > now
  RETURNING usuario_id
  ```

  De dos confirmaciones concurrentes, solo una obtiene la fila.
- **Puerto:** `TokenRecuperacionRepository`, en el `UnitOfWork` (`uow.recuperaciones`).
- **Limpieza:** el relay ya limpia refresh tokens vencidos una vez por día. Se suma el borrado de
  los tokens de recuperación vencidos o usados hace más de 30 días.

### D4. Pedido del link (`SolicitarRecuperacion`)

```mermaid
sequenceDiagram
    participant P as Persona
    participant I as identity
    participant R as Redis
    participant DB as PostgreSQL
    participant N as notifications
    P->>I: POST /api/v1/auth/password-reset {email}
    I->>R: INCR ip (10/min)
    alt supera el límite por IP
        I-->>P: 429 Retry-After
    end
    I->>DB: usuario por email
    alt no existe, inactiva o email inválido
        I-->>P: 202
    end
    I->>R: SET email:60s NX + INCR email:1h (≤5)
    alt límite por email
        I-->>P: 202 (sin envío)
    end
    I->>DB: upsert token_recuperacion (commit)
    I->>N: POST /api/v1/envios (Idempotency-Key, 3 s)
    opt timeout / red / 5xx
        I->>N: reintento con la misma clave
    end
    alt falló el reintento o 4xx
        I->>DB: DELETE token si es el mismo hash
        I->>R: DEL email:60s, DECR email:1h
    end
    I-->>P: 202
```

- **Respuesta:** `202 {"detail": "Si el email corresponde a una cuenta, te mandamos un link para
  restablecer la contraseña."}`. El cuerpo es fijo y no hay otra respuesta salvo el 429.
- **Limitador:** extiende el puerto `RateLimiter` con tres métodos:
  - `registrar_pedido_recuperacion(ip) -> int | None`;
  - `reservar_envio_recuperacion(email) -> bool`;
  - `liberar_envio_recuperacion(email)`.
- **Claves:**
  - `identity:ratelimit:password-reset:ip:<ip>` (60 s, 10);
  - `identity:ratelimit:password-reset:email:<sha256>:corto` (`SET NX EX 60`);
  - `identity:ratelimit:password-reset:email:<sha256>:hora` (`INCR` + `EXPIRE NX 3600`, máximo 5).

  Si la cuenta horaria pasa de 5, se deshace el `INCR` y se libera la clave corta.
- **Concurrencia:** `SET NX` hace que, de dos pedidos simultáneos del mismo email, uno solo siga.
- **Sin Redis:** sigue sin límites y registra `rate_limit_no_aplicado`, igual que el login. Sin
  Redis, dos pedidos concurrentes pueden mandar dos mails, pero el upsert deja un solo token vigente.
- **Reflejo de tiempos:** el pedido para una cuenta inexistente no llama a notificaciones y responde
  más rápido. Se acepta: el cuerpo es el mismo y el límite por IP frena el barrido.
- **Seguridad del link:** se arma como `{identity_ui_url}/restablecer?token=<token>`, con la URL
  pública de la UI de identity de `AuthConfig`. El token nunca va a un log: el caso de uso registra
  `recuperacion_pedida` sin email ni token, y `recuperacion_envio_fallido` con el motivo.

### D5. Cliente de notificaciones (`NotificacionesHttp`)

- **Puerto:** `Notificador.enviar_recuperacion(email, nombre, link, clave) -> None`. Lanza
  `NotificacionesNoDisponibles`.
- **Pedido:**

  ```json
  {"plantilla": "recuperar-contrasena", "canal": "email", "destinatario": {"email": "..."},
   "parametros": {"nombre": "...", "link": "...", "vigencia_minutos": 30}}
  ```

  - `Idempotency-Key` es un uuid por pedido, el mismo en el reintento.
  - Va el `X-Request-ID` del contexto, con `outgoing_headers()`.
- **Destinatario por email:** identity ya lo tiene, así que notificaciones no necesita consultar el
  contacto. Es el mismo criterio que sales.
- **Token de servicio:** se firma localmente en cada llamada con `issuer.emitir_servicio("svc:identity",
  roles del cliente identity)`. No hay ida y vuelta HTTP a sí mismo ni hace falta renovar ante un
  401. Si el cliente `identity` no está configurado o no tiene `notifications:send`, el envío falla
  como no disponible y queda en el log.
- **Reintentos:** timeout de 3 s (conexión 2 s), un reintento ante timeout, error de red o 5xx. Un 4xx
  no se reintenta.
- **Dependencia:** `httpx` se declara explícita en `services/identity/pyproject.toml`; hoy llega solo
  como transitiva de Reflex.
- **Configuración:** `NOTIFICATIONS_URL`, con `http://notifications:8005` por defecto. Va en
  `IdentitySettings` y en el compose.

### D6. Restablecimiento (`RestablecerContrasena`)

En una transacción:

1. valida la política de contraseña (422 sin tocar la base);
2. consume el token con el `UPDATE ... RETURNING` (si no hay fila, 400);
3. bloquea el usuario (`por_id_bloqueado`); si está inactivo o no existe, 400 y rollback, así el token
   no queda consumido;
4. `uow.usuarios.cambiar_password(id, hash)`, que es nuevo;
5. `uow.sesiones.revocar_de_usuario`;
6. registra `ContrasenaRestablecida` en la outbox y hace commit.

- **Respuesta:** 204. El error es `400 {"detail": "El link no es válido o venció. Pedí uno nuevo."}`.
- **Cambio del agregado:** `Usuario` gana `restablecer_password(hash, ahora) -> EventoDominio`.
- **Cuentas sin contraseña propia:** a una cuenta creada por el login externo le asigna su primera
  contraseña. Hoy todas tienen una.

### D7. Páginas

- **Login:** suma el link "¿Olvidaste tu contraseña?" a `/recuperar` (conserva `next`) y el aviso
  `restablecida=1` → "Contraseña actualizada. Iniciá sesión.".
- **`/recuperar`:** es un formulario HTML nativo a `POST /api/v1/auth/password-reset/form`, como el
  login.
  - Así el limitador ve la IP real del cliente, cosa que no pasa desde un event handler de Reflex
    detrás del websocket.
  - Se verifica el origen igual que en el login.
  - Responde 303 a `/recuperar?enviado=1` o `/recuperar?error=limite`.
  - El endpoint de formulario no figura en la spec como contrato: es interno de la interfaz, igual que
    `/login/form`.
- **`/restablecer?token=...`:** usa un event handler que llama a `RestablecerContrasena` en proceso,
  como `/registro`.
  - Compara las dos contraseñas antes de llamar.
  - Si sale bien, `rx.redirect` al login con `restablecida=1`.
  - Si el token no sirve, muestra el error con un link a `/recuperar`.

### D8. Compose y demo

- **Compose:** no hay contenedores nuevos. Identity suma `NOTIFICATIONS_URL`. No se agrega
  `depends_on: notifications`: si notificaciones no está, el envío falla de forma controlada.
- **Plantilla:** `recuperar-contrasena` la siembra `etapa2-notifications-avisos-identity`. Hasta
  entonces notificaciones responde 422 (plantilla inexistente), identity anula el token y no llega
  ningún mail. Para verificar este change con Docker, la plantilla se crea por la API de plantillas
  de notificaciones (ver tasks).

## Risks / Trade-offs

- [Sin circuit breaker hacia notificaciones, un pedido con notificaciones colgado tarda hasta ~6 s]
  → El límite por IP acota la carga y el usuario ve el mismo 202. Si hace falta, se suma el breaker
  de payments en un change aparte.
- [La ruta de contacto cambia y notificaciones queda llamando a la vieja hasta el change siguiente]
  → Los envíos por evento ya fallan hoy por 404 (el endpoint no existe). El cambio no empeora nada
  y se corrige al desplegar el segundo change.
- [Diferencia de tiempos entre cuenta existente e inexistente] → Se acepta (D4); el cuerpo es
  idéntico y hay límite por IP.
- [Sin Redis no hay límites] → Mismo criterio que el login (fail-open), con advertencia en el log.
- [Un admin desactiva una cuenta con un token vigente] → La confirmación verifica que la cuenta esté
  activa y responde 400.

## Migration Plan

1. Migración de Alembic que crea `token_recuperacion`. No toca datos existentes.
2. Desplegar identity. Los consumidores actuales ignoran los campos nuevos de los eventos.
3. Desplegar `etapa2-notifications-avisos-identity` para la plantilla y la ruta nueva del contacto.

**Rollback:** revertir el código y bajar la migración, que borra la tabla. Los links enviados dejan de
servir. Los eventos ya publicados con `origen` o `solicitud_id` siguen siendo v1 válidos.
