# Design

## Context

El motivo está en `proposal.md`. Estado actual en `services/identity`:

- **Agregado `Usuario`** (`domain/usuario.py`): `revocar_rol` quita cualquier rol que la cuenta
  tenga. Solo rechaza que un admin se quite `admin` a sí mismo (`OperacionNoPermitida`, que los casos
  de uso traducen a `Conflicto` → 409). Al quitar el último de `admin` y `event_owner` devuelve
  `customer` (`etapa1-identity-roles-excluyentes`).
- **Casos de uso:** `RevocarRol` (API y `/admin/usuarios`) y `QuitarRolPorServicio` (servicios con
  roles delegados) bloquean la fila de la cuenta (`por_id_bloqueado`) y aplican los cambios con
  `aplicar_cambios_de_roles`, que registra el evento solo si cambió una fila.
- **Página:** `_acciones` marca cada rol como `quitable` según `puede_administrar_rol`; no distingue
  `customer`.
- **Migraciones:** la última es `c4e1a7d2f905_roles_excluyentes`, que quita `customer` a las cuentas
  con `admin` o `event_owner`, sin eventos.
- **Errores:** `ErrorOut` solo tiene `detail`; los 409 de identity se distinguen por el mensaje.

## Goals / Non-Goals

**Goals:**
- Que la regla viva en el agregado, para que la cumplan la API, la página y cualquier caso de uso
  futuro.
- Reparar las bases existentes sin intervención manual.

**Non-Goals:**
- Cambiar la asignación de roles o la revocación de `admin` y `event_owner`.
- Reactivar cuentas desactivadas: la migración solo repara roles.
- Agregar un campo `code` a `ErrorOut` (hoy ningún error de identity lo tiene).

## Decisions

### D1. La regla en `Usuario.revocar_rol`

Revocar `customer` cuando la cuenta lo tiene y no tiene otro rol de negocio lanza un error de dominio
nuevo, `CustomerObligatorio(OperacionNoPermitida)`, con el mensaje "`customer` solo se quita al
asignar admin o event_owner". `RevocarRol` ya traduce `OperacionNoPermitida` a 409, así que la API y
la página lo muestran sin cambios. `QuitarRolPorServicio` nunca llega acá con `customer`, porque solo
acepta roles que el servicio administra.

Se escribe como "sin otro rol de negocio" y no como "revocar `customer` siempre falla": con la regla
de roles excluyentes son equivalentes, pero la condición explícita sigue siendo correcta si alguna
base tuviera datos combinados.

*Alternativa descartada:* chequearlo en `RevocarRol`. Dejaría la regla fuera del agregado, que es el
que ya concentra la exclusión de roles.

### D2. Concurrencia

Sin mecanismo nuevo. Los dos casos de uso bloquean la cuenta antes de evaluar la regla, así que una
revocación de `customer` y una asignación de `event_owner` simultáneas se serializan: la primera que
toma el lock decide. Si la revocación va primero, responde 409; si va después, la cuenta ya no tiene
`customer` y responde 200 sin cambios. En ningún orden la cuenta queda sin rol de negocio. Se cubre
con un test de requests concurrentes, como el de asignaciones concurrentes.

### D3. Página `/admin/usuarios`

`_acciones` marca `customer` como no quitable, además de lo que ya decide
`puede_administrar_rol`. La regla del agregado sigue protegiendo un pedido armado a mano.

### D4. Migración de datos

Una revisión nueva después de `c4e1a7d2f905`:

```sql
INSERT INTO usuario_rol (usuario_id, rol)
SELECT u.id, 'customer' FROM usuario u
WHERE NOT EXISTS (
  SELECT 1 FROM usuario_rol r
  WHERE r.usuario_id = u.id AND r.rol IN ('admin', 'event_owner', 'customer')
)
```

- Incluye cuentas desactivadas: si se reactivan, vuelven a poder comprar.
- No publica eventos, como la migración anterior: corrige datos, no es una decisión de nadie.
- Idempotente: después de correr, ninguna cuenta cumple la condición.
- El downgrade no hace nada: no se guarda qué cuentas se repararon.

`usuario_rol` solo tiene `usuario_id` y `rol` (clave primaria compuesta), así que el `INSERT` no
necesita más columnas.

*Alternativa descartada:* repararlo al arrancar, como el admin inicial. Correría en cada arranque y
mezclaría datos demo con una corrección de datos.

## Risks / Trade-offs

- [Un script o un admin que dependía de revocar `customer` recibe 409] → ningún servicio lo hace; se
  documenta en OpenAPI y en el README de identity.
- [La migración le da `customer` a una cuenta que alguien dejó sin roles a propósito] → no hay forma
  de distinguir ese caso, y una cuenta sin roles no puede hacer nada; para bloquearla está la
  desactivación.

## Migration Plan

- Al arrancar, identity aplica la migración nueva, como todas. No cambia `docker-compose.yml`,
  contenedores, puertos, variables ni datos demo.
- Rollback: revertir el código restaura la revocación de `customer`. Las cuentas reparadas conservan
  `customer`, que es su estado válido.
