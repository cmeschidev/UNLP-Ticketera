"""Los assets compartidos llegan a assets/shared/ al cargar rxconfig.py (como en cada comando de Reflex)."""

import subprocess
import sys
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parents[2]
ROOT_ASSETS = SERVICE_DIR.parents[1] / "assets"


def test_rxconfig_sincroniza_los_assets_compartidos():
    result = subprocess.run([sys.executable, "-c", "import rxconfig"], cwd=SERVICE_DIR, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr

    shared = SERVICE_DIR / "assets" / "shared"
    for rel in (
        "brand/logo.svg",
        "brand/favicon.svg",
        "styles/ticketera.css",
        "eventos/recital.svg",
        "eventos/teatro.svg",
        "eventos/concierto.svg",
        "eventos/festival.svg",
        "eventos/comedia.svg",
        "eventos/generico.svg",
    ):
        assert (shared / rel).read_bytes() == (ROOT_ASSETS / rel).read_bytes()
