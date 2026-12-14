# ticketera-estadisticas

Contrato compartido del estado y las estadísticas de cada servicio de tiketeAR. Lo lee el
[dashboard](../../services/dashboard/README.md) y lo publica cada servicio que quiera mostrar sus números.
Es solo el formato (modelos Pydantic): no tiene lógica de dominio ni dependencias de otros paquetes.

## Ruta y roles

| Qué | Valor | Helper |
|---|---|---|
| Ruta | `GET /api/v1/estadisticas` | `RUTA` |
| Token de servicio que la lee | `<servicio>:stats_reader` (el cliente `dashboard` de identity) | `rol_lector("sales")` |
| Usuarios que la leen | `admin` y `<servicio>:admin` | `roles_de_lectura("sales")` |

Un servicio que todavía no publica la ruta responde 404 y el dashboard muestra "todavía no publica
estadísticas", sin marcarlo como caído.

## El JSON

```json
{
  "servicio": "sales",
  "version": "0.3.0",
  "salud": "ok",
  "calculado_en": "2026-12-14T15:30:00Z",
  "dependencias": [
    {"nombre": "postgres", "tipo": "base", "estado": "ok"},
    {"nombre": "redis", "tipo": "redis", "estado": "ok"}
  ],
  "indicadores": [
    {"tipo": "numero", "clave": "entradas_vendidas_hoy", "etiqueta": "Entradas vendidas hoy", "valor": 42},
    {"tipo": "numero", "clave": "tasa_aprobacion", "etiqueta": "Pagos aprobados", "valor": 97.5, "unidad": "%"},
    {"tipo": "tabla", "clave": "reservas_por_estado", "etiqueta": "Reservas por estado",
     "columnas": ["estado", "cantidad"], "filas": [["activa", 3], ["vencida", 11]]}
  ]
}
```

- `salud`: `ok`, `degradado` o `caido`. `dependencias[].tipo`: `base`, `redis`, `gateway`, `smtp` u `otro`;
  `estado`: `ok` o `caido`, con un `detalle` opcional.
- `calculado_en` necesita zona horaria y se normaliza a UTC.
- Los indicadores son `numero` (`valor` puede ser `null`, con `unidad` y `nota` opcionales) o `tabla`
  (cada fila con tantas celdas como columnas). Las `clave` no se repiten.
- Los campos que no están en el contrato se rechazan (`extra="forbid"`).

## Publicarlo desde un servicio

```python
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from ticketera_auth import require_roles
from ticketera_estadisticas import RUTA, EstadoServicio, Numero, Salud, rol_lector, roles_de_lectura

router = APIRouter()
lector = require_roles(*roles_de_lectura("sales"), rol_lector("sales"), servicios=True)


@router.get(RUTA, response_model=EstadoServicio, dependencies=[Depends(lector)])
async def estadisticas() -> EstadoServicio:
    return EstadoServicio(
        servicio="sales",
        version="0.3.0",
        salud=Salud.OK,
        calculado_en=datetime.now(UTC),
        indicadores=[Numero(clave="entradas_vendidas_hoy", etiqueta="Entradas vendidas hoy", valor=42)],
    )
```

`servicios=True` deja pasar el token de servicio del dashboard además de los usuarios. Para que el
dashboard pueda leerla, el cliente `dashboard` de identity tiene que tener el rol `<servicio>:stats_reader`
(`SERVICE_CLIENT_DASHBOARD_ROLES`; el compose ya lo da para los cinco servicios).

## Tests

```bash
cd packages/ticketera-estadisticas
uv run pytest
```
