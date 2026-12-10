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
        "eventos/hero-respaldo.svg",
        "eventos/poster-respaldo.svg",
    ):
        assert (shared / rel).read_bytes() == (ROOT_ASSETS / rel).read_bytes()


def test_imagenes_de_los_eventos_demo_en_los_assets_de_catalog():
    """Cada ruta de la semilla existe en assets/eventos/ y figura en su README con la licencia."""
    propias = SERVICE_DIR / "assets" / "eventos"
    readme = (propias / "README.md").read_text(encoding="utf-8")
    for tipo in ("concierto", "jazz", "teatro", "electronica", "folk", "danza"):
        for sufijo in ("hero", "tile"):
            assert (propias / f"{tipo}-{sufijo}.jpg").is_file()
        assert f"`{tipo}.jpg`" in readme
    assert "CC BY-SA" not in readme.replace("No se usan fotos con licencia CC BY-SA", "")
