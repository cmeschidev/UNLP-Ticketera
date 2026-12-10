"""La `/` de la interfaz es la raíz compartida: lleva a la entrada sin pedir sesión (platform/navigation).

La app se importa en otro proceso porque, al hacerlo, configura el logging del servicio.
"""

import os
import subprocess
import sys
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parents[2]
CODIGO = """
from identity.identity import app
from ticketera_ui import RaizState, pagina_raiz

paginas = app._unevaluated_pages
assert paginas["index"].component is pagina_raiz
assert paginas["index"].on_load is RaizState.on_load
assert paginas["login"].on_load is not None
"""


def test_la_raiz_es_la_compartida(tmp_path):
    env = {**os.environ, "LOG_FILE_PATH": str(tmp_path / "test.log"), "LOG_TO_DB": "false"}
    resultado = subprocess.run(
        [sys.executable, "-c", CODIGO], cwd=SERVICE_DIR, env=env, capture_output=True, text=True, timeout=120
    )

    assert resultado.returncode == 0, resultado.stderr
