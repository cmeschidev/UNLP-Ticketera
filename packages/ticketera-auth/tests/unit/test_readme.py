"""3.1 y 3.2: el ejemplo de tests con tokens de servicio del README corre tal como está escrito."""

import re
from pathlib import Path

README = Path(__file__).resolve().parents[2] / "README.md"


def _ejemplo() -> dict:
    texto = README.read_text(encoding="utf-8")
    bloque = re.search(r"<!-- ejemplo-ejecutable[^>]*-->\n```python\n(.*?)```", texto, re.S).group(1)
    namespace: dict = {}
    exec(compile(bloque, str(README), "exec"), namespace)  # noqa: S102 - código propio del README
    return namespace


async def test_ejemplo_endpoint_de_servicios():
    await _ejemplo()["test_endpoint_de_servicios"]()


async def test_ejemplo_identity_simulado():
    await _ejemplo()["test_token_de_servicio_con_identity_simulado"]()
