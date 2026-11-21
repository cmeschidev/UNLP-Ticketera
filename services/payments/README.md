# payments — Pagos

Microservicio N = 4 de la Ticketera: interfaz Reflex en `http://localhost:3004` y API en
`http://localhost:8004` (Swagger en `/docs`).

Responsabilidad (se implementa en los changes de dominio): el cobro de las compras de entradas (con una pasarela de pago simulada), su confirmación o rechazo hacia ventas, y las devoluciones de los reembolsos.

Por ahora es el esqueleto común de los servicios:

- `GET /health` y `GET /health/ready` (base y Redis).
- `GET /api/v1/sesion`: el usuario del access token, validado con la clave pública de identity.
- Página `/`: exige una sesión de identity (si no hay, redirige a renovarla o al login) y muestra el
  usuario y sus roles, con el logo y los estilos de [`assets/`](../../assets/README.md).
- Schema `payments` en PostgreSQL, con la tabla `log_entry` de la bitácora; las migraciones se
  aplican al arrancar el contenedor.

## Estructura

```text
payments/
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
uv run reflex run          # interfaz :3004 y API :8004 (requiere PostgreSQL y Redis)
uv run pytest -m "not integration"
uv run pytest -m integration   # PostgreSQL y Redis con testcontainers (requiere Docker)
```
