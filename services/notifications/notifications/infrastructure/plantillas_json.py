"""Variables y variantes de una plantilla ↔ JSON (columnas JSONB de la tabla `plantilla`).

```json
variables: [{"nombre": "link", "requerida": true, "secreta": true, "descripcion": "..."}]
variantes: {"email": {"asunto": "...", "html": "...", "texto": "..."}, "sms": {"texto": "..."}}
```
"""

from typing import Any

from notifications.domain.plantillas import Plantilla, Variable, VarianteEmail, VarianteSms


def variables_a_json(variables: tuple[Variable, ...]) -> list[dict[str, Any]]:
    return [
        {"nombre": v.nombre, "requerida": v.requerida, "secreta": v.secreta, "descripcion": v.descripcion}
        for v in variables
    ]


def variables_de_json(datos: list[dict[str, Any]] | None) -> tuple[Variable, ...]:
    return tuple(
        Variable(
            nombre=d["nombre"],
            requerida=bool(d.get("requerida", True)),
            secreta=bool(d.get("secreta", False)),
            descripcion=d.get("descripcion") or "",
        )
        for d in datos or []
    )


def variantes_a_json(p: Plantilla) -> dict[str, Any]:
    variantes: dict[str, Any] = {}
    if p.email is not None:
        variantes["email"] = {"asunto": p.email.asunto, "html": p.email.html, "texto": p.email.texto}
    if p.sms is not None:
        variantes["sms"] = {"texto": p.sms.texto}
    return variantes


def variantes_de_json(datos: dict[str, Any] | None) -> tuple[VarianteEmail | None, VarianteSms | None]:
    datos = datos or {}
    email = datos.get("email")
    sms = datos.get("sms")
    return (
        VarianteEmail(asunto=email["asunto"], html=email["html"], texto=email["texto"]) if email else None,
        VarianteSms(texto=sms["texto"]) if sms else None,
    )
