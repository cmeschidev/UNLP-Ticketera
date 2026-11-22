# sales — Ventas

Microservicio N = 3 de tiketeAR: interfaz Reflex en `http://localhost:3003` y API en
`http://localhost:8003` (Swagger en `/docs`).

Responsabilidad (se implementa en los changes de dominio): la reserva temporal de butacas (entradas numeradas) y de cupos por zona (no numeradas), la compra de entradas por los clientes sin vender dos veces la misma, las colas de venta para eventos masivos (Etapa III) y los reembolsos.

Base común de los servicios:

- `GET /health` y `GET /health/ready` (base y Redis).
- `GET /api/v1/sesion`: el usuario del access token, validado con la clave pública de identity.
- Página `/`: exige una sesión de identity (si no hay, redirige a renovarla o al login) y muestra el
  usuario y sus roles, con el logo y los estilos de [`assets/`](../../assets/README.md).
- Schema `sales` en PostgreSQL, con la tabla `log_entry` de la bitácora; las migraciones se
  aplican al arrancar el contenedor.

## Inventario y disponibilidad (Etapa I)

Modelo de datos: [`docs/sales/modelo-de-datos.md`](../../docs/sales/modelo-de-datos.md). Tablas
`estado_venta_evento`, `inventario_sector` e `inventario_asiento`, con las invariantes (sin
sobreventa, ids de catalog únicos, asiento reservado con reserva y vencimiento) garantizadas por
la base.

| Endpoint | Acceso | Qué hace |
|---|---|---|
| `PUT /api/v1/events/{event_id}/inventory` | token de servicio con el rol `sales:inventario` (cliente `catalog`) | Notificación de catalog: sales consulta la configuración vigente y la aplica. 200 (`creado`, `actualizado`, `sin_cambios`), 401, 403, 404 `EVENT_NOT_FOUND`, 409 `IMMUTABLE_CONFIGURATION`, 422, 502 `CATALOG_INVALID_CONFIGURATION` / `CATALOG_REJECTED`, 503 `CATALOG_UNAVAILABLE` |
| `GET /api/v1/events/{event_id}/availability` | pública | Disponibilidad por sector y asientos de los numerados, con `Cache-Control: no-store`. 200, 404, 422 |
| Página `/eventos/[evento_id]` | pública | La misma disponibilidad con el plano de asientos ([mockup](../../docs/mockups/sales/README.md)). Todavía no reserva |

- **Sincronización con catalog por HTTP (desvío deliberado de la Etapa I).** El patrón del
  proyecto es comunicar por eventos (Redis Streams + outbox); en la Etapa I catalog notifica por
  HTTP y sales vuelve a consultar `GET /api/v1/events/{id}/sales-configuration` y los asientos
  paginados (`/sectors/{id}/seats`) de catalog. En la Etapa III la notificación pasa a ser un
  evento y el caso de uso no cambia. El contrato de catalog es, por ahora, un supuesto documentado
  en el design del change `etapa1-sales-inventario`.
- Cada sincronización es todo o nada y se serializa por evento con un advisory lock de
  PostgreSQL, desde la consulta a catalog hasta la escritura. Las llamadas a catalog tienen
  timeout, reintentos con backoff y circuit breaker (estado en Redis, `sales:breaker:catalog`).
- La configuración comercial (sectores, capacidades, precios y asientos) es inmutable: solo se
  sincronizan el estado, el nombre, el owner y las fechas (reprogramación y cancelación).
- **Evento demo:** con `SALES_DEMO_SEED=true` (por defecto) se crea al arrancar, si no existe, el
  evento `900001` con "Platea" (numerada, 50 asientos) y "Campo" (general, 200).

| Variable | Por defecto | Uso |
|---|---|---|
| `CATALOG_API_URL` | `http://catalog:8002` | API de catalog |
| `CATALOG_TIMEOUT_SECONDS` | `5` | Timeout de cada llamada a catalog |
| `SERVICE_CLIENT_ID` / `SERVICE_CLIENT_SECRET` | `sales` / `dev-sales-secret-change-me` | Cliente de servicio de sales en identity |
| `AUTH_TOKEN_URL` | `http://identity:8001/api/v1/oauth/token` | Endpoint de tokens de servicio |
| `SALES_DEMO_SEED` | `true` | Sembrar el evento demo |
| `SALES_DEMO_OWNER_ID` | `00000000-0000-4000-8000-000000000001` | Owner del evento demo |

## Estructura

```text
sales/
├── domain/           # entidades, reglas y eventos (Python puro)
├── application/      # casos de uso
├── infrastructure/   # SQLModel, Redis y clientes de otros servicios
├── presentation/
│   ├── api/          # routers FastAPI y DTOs (/health, /api/v1/...)
│   └── pages/        # páginas y State de Reflex
├── container.py      # raíz de composición (perezosa)
└── settings.py       # variables de entorno
```

## Desarrollo

```bash
uv run reflex run          # interfaz :3003 y API :8003 (requiere PostgreSQL y Redis)
uv run pytest -m "not integration"
uv run pytest -m integration   # PostgreSQL y Redis con testcontainers (requiere Docker)
```
