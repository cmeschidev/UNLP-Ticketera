"""Assets visuales compartidos de la Ticketera.

Uso, en el `rxconfig.py` de cada servicio:

    from pathlib import Path
    from ticketera_assets import sync_shared_assets

    sync_shared_assets(Path(__file__).parent)
"""

from ticketera_assets.sync import ENV_VAR, SHARED_DIRNAME, find_shared_assets, sync_shared_assets

__all__ = ["ENV_VAR", "SHARED_DIRNAME", "find_shared_assets", "sync_shared_assets"]
