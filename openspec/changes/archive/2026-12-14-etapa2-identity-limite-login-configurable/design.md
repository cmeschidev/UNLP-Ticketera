# Design

## Context

- `RedisRateLimiter` (`identity/infrastructure/ratelimit.py`) ya recibe `ip_limit`,
  `ip_window_seconds`, `email_limit` y `email_window_seconds` como parámetros, con defaults 30, 60, 5 y
  900. El `Container` lo crea sin pasarlos (`RedisRateLimiter(self.redis)`), así que en la práctica
  quedan fijos.
- `IdentitySettings` lee todo de variables de entorno con `_int`, que ya rechaza valores no enteros,
  cero y negativos con un `SettingsError` que nombra la variable.
- Claves en Redis según ADR-0004: `identity:ratelimit:login:ip:<ip>` e
  `identity:ratelimit:login:email:<sha256>`. Usan ventana fija con `INCR` + `EXPIRE NX`, y si Redis
  falla el login sigue sin límite (fail-open).

## Goals / Non-Goals

**Goals:**
- Poder subir (o bajar) el límite de login por configuración, sin tocar código, para el entorno del
  stress test.

**Non-Goals:**
- Configurar los límites de `oauth/token` y de la recuperación de contraseña: el simulador no los
  carga.
- Apagar el límite, o eximir IPs o clientes: sería una puerta trasera contra la fuerza bruta.
- Cambiar el algoritmo (ventana fija) o las claves de Redis.

## Decisions

### D1. Cuatro variables con los valores actuales por defecto

`LOGIN_INTENTOS_POR_IP`, `LOGIN_VENTANA_IP_SEGUNDOS`, `LOGIN_FALLOS_POR_EMAIL` y
`LOGIN_VENTANA_EMAIL_SEGUNDOS`, en español como las de sales (`INVITADO_RESERVAS_POR_IP`) y con la
unidad en el nombre. Se agregan a `IdentitySettings`, se leen con `_int` y el `Container` se las pasa a
`RedisRateLimiter`. No hace falta tocar el limitador.

*Alternativa descartada:* configurar solo el límite por IP. El stress test hoy no carga los fallos por
email, pero las cuatro piezas son del mismo requisito y quedan coherentes por el mismo costo.

*Alternativa descartada:* un interruptor `LOGIN_LIMITE_HABILITADO=false`. Para una carga grande alcanza
con un valor alto, que sigue protegiendo; un interruptor se puede quedar apagado por error.

### D2. Valores inválidos impiden arrancar

Un `0`, un negativo o un texto dan `SettingsError` al cargar la configuración, como el resto de las
variables de identity. Así el `0` no se puede usar para apagar el límite, y un error de tipeo no deja
un límite raro en silencio.

### D3. Dónde se suben los valores

El compose deja los valores actuales (`${LOGIN_INTENTOS_POR_IP:-30}`, etc.). El entorno del simulador,
que es otro proyecto de compose, define los suyos en su `.env` o con `--env-file`. El repositorio no
trae un valor de stress test por defecto.

### Concurrencia

`INCR` es atómico en Redis: con muchos logins simultáneos desde una IP, exactamente `LIMITE` pasan y el
resto recibe 429, sin locks extra. No cambia con este change, pero se agrega un test que lo comprueba
con el límite configurado.

### Contratos, roles y docker-compose

- No cambia ningún endpoint, evento ni rol. `POST /api/v1/auth/login` y `/login/form` siguen
  respondiendo 429 con `Retry-After` (el formulario, con su redirección de error actual).
- Compose: el servicio `identity` suma las cuatro variables en `environment`, con defaults. No hay
  contenedores, puertos ni healthchecks nuevos.

## Risks / Trade-offs

- **Un valor alto en un entorno expuesto facilita la fuerza bruta.** → No se puede apagar (D2), el
  compose deja los valores actuales (D3) y el README de identity lo advierte. El límite por email
  sigue protegiendo cada cuenta aunque se suba el de IP.
- **Una ventana larga con un límite bajo bloquea a gente legítima detrás de la misma IP (NAT).** → Es el
  mismo riesgo de hoy; los valores por defecto no cambian.

## Migration Plan

- **Despliegue:** sin pasos. Sin las variables, todo funciona igual que antes.
- **Rollback:** revertir el commit. Las claves de Redis son las mismas y vencen solas.
