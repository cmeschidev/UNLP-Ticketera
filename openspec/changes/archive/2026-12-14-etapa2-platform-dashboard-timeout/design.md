## Context

- `FuenteHttp._get` envuelve cada pedido en `asyncio.wait_for(..., timeout)`. El pedido de estadísticas
  usa `ServiceAuth(tokens)`, que llama a `ServiceTokenProvider.get_token()` dentro de ese plazo.
- `ServiceTokenProvider` ya cuida lo importante del token:
  - lo guarda hasta poco antes de que venza;
  - serializa los pedidos con un `asyncio.Lock`, así que diez consultas simultáneas lo piden una vez;
  - recuerda una falla reciente para no reintentar enseguida;
  - lanza `ServiceTokenUnavailable` si no lo consigue.
- Medido en Docker con Redis detenido:
  - `/health/ready` de identity, unos 4,0 s;
  - estadísticas de identity, unos 3,9 s.

  La demora es la resolución DNS de un contenedor detenido, que el `socket_connect_timeout` de 0,5 s del
  cliente de Redis no cubre.
- El panel se refresca cada 30 s y la caché dura 25 s.

## Goals / Non-Goals

**Goals:**
- Que un servicio degradado que tarda unos segundos aparezca disponible con su salud real, y no por
  `timeout`.
- Que una demora al pedir el token no se descuente del plazo de los servicios.

**Non-Goals:**
- Acelerar la resolución DNS en Docker o hacer que el limitador de identity falle más rápido. Lo primero
  es propio del entorno, y lo segundo, un change de identity si hiciera falta.
- Cambiar la caché, el refresco o el contrato.

## Decisions

### 1. Timeout por servicio de 6 s

Seis segundos cubren la demora medida (unos 4 s) con margen, y el panel sigue respondiendo bien antes del
refresco de 30 s. Las consultas son paralelas, así que el peor caso del panel es de unos 6 s más el token,
no la suma de todos los servicios.

**Alternativa descartada:** dejar 3 s y documentar el `timeout`. El panel mostraría como no disponible a
un servicio que sí responde, que es justamente lo que el panel tiene que distinguir.

### 2. Token con plazo propio, antes de la consulta

`_consultar_estadisticas` primero hace `await asyncio.wait_for(tokens.get_token(), token_timeout)`:
- si vence el plazo, o salta `ServiceTokenUnavailable` o `AuthConfigError`, devuelve `SIN_TOKEN`;
- si no, consulta con `ServiceAuth`. El token ya está guardado, así que no suma demora, y el reintento
  ante un 401 sigue igual, dentro del plazo del servicio.

El `Lock` del proveedor hace que las consultas simultáneas de todos los servicios esperen el mismo pedido.
El plazo de 10 s es por consulta, no por servicio.

**Alternativa descartada:** pedir el token una vez en `ArmarPanel`. Obliga a cambiar el puerto
`FuenteDeServicios` y duplica la lógica que el proveedor ya tiene.

### 3. Configuración

`DASHBOARD_TOKEN_TIMEOUT_SEGUNDOS` se valida igual que las otras: número mayor que 0, y si no, el error
nombra la variable. El compose y `.env.example` la exponen con 10, y `DASHBOARD_TIMEOUT_SEGUNDOS` pasa
a 6.

### 4. Contratos, roles, caché y compose

- **Contratos y roles:** sin cambios. Son las mismas consultas sync a los servicios y a identity. Si
  identity falla, los indicadores dicen `sin token de servicio` y la salud de cada uno se muestra igual.
- **Caché:** la misma, de 25 s por servicio y consulta. El token lo guarda el proveedor hasta que vence.
- **Compose:** sin contenedores ni puertos nuevos. Cambia el valor de una variable y se suma otra.

## Risks / Trade-offs

- **Panel más lento con un servicio colgado:** pasa de unos 3 s a unos 6 s. Se acepta, porque la caché y el
  refresco automático lo amortiguan.
- **Token muy lento:** en el peor caso el panel tarda unos 10 s más 6 s. Solo pasa cuando no hay token
  vigente, una vez cada varios minutos.
