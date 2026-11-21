# ticketera-assets

Lleva los assets visuales compartidos ([`assets/`](../../assets/README.md) de la raíz: logo,
favicon y estilos) a la interfaz Reflex de cada servicio.

`sync_shared_assets(service_dir)` copia `assets/` a `<service_dir>/assets/shared/`, que Reflex
sirve en `/shared/...`:

- Solo escribe los archivos cuyo contenido cambió y borra los que ya no están en el origen, así
  no dispara recargas del servidor de desarrollo.
- Escribe cada archivo de forma atómica: varios procesos pueden sincronizar a la vez.
- Busca el origen subiendo hasta el primer directorio con `uv.lock` y `assets/` (la raíz del
  workspace, también dentro de la imagen Docker), o lo toma de `TICKETERA_SHARED_ASSETS_DIR`.
- Si no lo encuentra, registra la advertencia `assets_compartidos_no_encontrados` y devuelve
  `None`, sin fallar.

## Convención para cada servicio

1. `pyproject.toml`: dependencia `ticketera-assets` del workspace.

   ```toml
   dependencies = ["ticketera-assets"]

   [tool.uv.sources]
   ticketera-assets = { workspace = true }
   ```

2. `rxconfig.py`: sincronizar antes de crear la configuración. Reflex importa este archivo en
   cada comando (`run`, `export`, `db ...`), así que los assets siempre están actualizados.

   ```python
   from pathlib import Path

   from ticketera_assets import sync_shared_assets

   sync_shared_assets(Path(__file__).parent)
   ```

3. `.gitignore` del servicio: `assets/shared/`.

4. `Dockerfile`: copiar `assets/` a la raíz de la imagen (junto a `uv.lock`) antes de
   `reflex export`.

   ```dockerfile
   COPY pyproject.toml uv.lock .python-version ./
   COPY assets/ assets/
   ```

5. Páginas: referenciar los recursos con rutas `/shared/...`, por ejemplo
   `rx.image(src="/shared/brand/logo.svg")` y
   `rx.App(stylesheets=["/shared/styles/ticketera.css"])`.
