# platform/shared-assets Specification

## Purpose

Define el directorio de recursos visuales comunes a todas las interfaces de la Ticketera (logo,
favicon y estilos) y cómo llega a cada microservicio, para que todas las interfaces se vean como
un único sistema sin copiar archivos a mano.

## Requirements

### Requirement: Directorio de assets compartido
El monorepo SHALL tener un directorio `assets/` en la raíz con los recursos visuales comunes a
todas las interfaces: el logo (`brand/logo.svg`), el favicon (`brand/favicon.svg`) y una hoja de
estilos con las variables de la identidad visual (`styles/ticketera.css`). El directorio MUST NOT
contener recursos propios de un solo servicio, que van en el `assets/` de ese servicio.

#### Scenario: Recursos comunes disponibles
- **GIVEN** un clon del repositorio
- **WHEN** se lista `assets/`
- **THEN** existen `brand/logo.svg`, `brand/favicon.svg`, `styles/ticketera.css` y un
  `README.md` con las reglas de uso

### Requirement: Sincronización a cada servicio
`ticketera_assets.sync_shared_assets(service_dir)` SHALL copiar el contenido de `assets/` de la
raíz a `<service_dir>/assets/shared/`, conservando la estructura de carpetas. La raíz se busca
subiendo desde `service_dir` hasta el primer directorio que contiene `uv.lock` y `assets/`, o se
toma de la variable `TICKETERA_SHARED_ASSETS_DIR` si está definida.

#### Scenario: Primera sincronización
- **GIVEN** un servicio sin `assets/shared/`
- **WHEN** se llama a `sync_shared_assets` con su directorio
- **THEN** `assets/shared/` contiene los mismos archivos, con el mismo contenido y las mismas
  rutas relativas que `assets/` de la raíz

#### Scenario: Directorio indicado por variable de entorno
- **GIVEN** `TICKETERA_SHARED_ASSETS_DIR` apunta a un directorio con recursos
- **WHEN** se llama a `sync_shared_assets`
- **THEN** se copian los recursos de ese directorio, sin buscar la raíz

### Requirement: Sincronización idempotente
La sincronización SHALL escribir solo los archivos cuyo contenido cambió y SHALL borrar de
`assets/shared/` los archivos que ya no existen en el origen. Si nada cambió, MUST NOT escribir
ningún archivo, para no disparar recargas del servidor de desarrollo de Reflex.

#### Scenario: Sin cambios
- **GIVEN** un servicio ya sincronizado
- **WHEN** se vuelve a llamar a `sync_shared_assets`
- **THEN** ningún archivo de `assets/shared/` se reescribe (su fecha de modificación no cambia)

#### Scenario: Archivo modificado en el origen
- **GIVEN** un servicio ya sincronizado
- **WHEN** cambia el contenido de `assets/styles/ticketera.css` y se vuelve a sincronizar
- **THEN** solo se reescribe la copia de ese archivo, con el contenido nuevo

#### Scenario: Archivo borrado en el origen
- **GIVEN** un servicio ya sincronizado
- **WHEN** se borra un archivo de `assets/` de la raíz y se vuelve a sincronizar
- **THEN** su copia desaparece de `assets/shared/`

#### Scenario: Sincronizaciones simultáneas
- **GIVEN** dos procesos de Reflex del mismo servicio que arrancan a la vez
- **WHEN** ambos sincronizan al mismo tiempo
- **THEN** ninguno falla y cada archivo de `assets/shared/` queda completo (se escribe en un
  archivo temporal y se reemplaza de forma atómica)

### Requirement: Origen inexistente
Si no se encuentra el directorio de assets compartido, `sync_shared_assets` SHALL registrar una
advertencia y no modificar `assets/shared/`, sin lanzar una excepción, para que un comando de
Reflex no falle por la falta de recursos visuales.

#### Scenario: Servicio fuera del monorepo
- **GIVEN** un directorio de servicio sin `uv.lock` ni `assets/` en ningún directorio superior
  y sin `TICKETERA_SHARED_ASSETS_DIR`
- **WHEN** se llama a `sync_shared_assets`
- **THEN** devuelve `None`, se registra la advertencia `assets_compartidos_no_encontrados` y
  `assets/shared/` no cambia

### Requirement: Uso desde los servicios
Cada microservicio con interfaz Reflex SHALL llamar a `sync_shared_assets` desde su
`rxconfig.py`, ignorar `assets/shared/` en git y copiar `assets/` de la raíz en su imagen Docker
antes de compilar el frontend. Las páginas MUST referenciar los recursos compartidos con rutas
`/shared/...`.

#### Scenario: Recursos en la imagen
- **GIVEN** un servicio que sigue la convención
- **WHEN** se construye su imagen y se abre su interfaz
- **THEN** `/shared/brand/logo.svg` y `/shared/styles/ticketera.css` responden con el contenido
  de `assets/` de la raíz

### Requirement: Marca tiketeAR y tema oscuro
Los assets compartidos SHALL tener la identidad visual de tiketeAR: el logo vectorizado del
original con fondo transparente (`brand/logo.svg`), un favicon propio (`brand/favicon.svg`) y una
hoja de estilos de tema oscuro (`styles/ticketera.css`) con los colores del logo como variables
`--tk-*`. Las interfaces que usan los assets compartidos SHALL usar el tema oscuro de Radix
(`appearance="dark"`) y mostrar la marca "tiketeAR" en sus títulos y en su encabezado.

#### Scenario: Logo sobre fondo oscuro
- **WHEN** se dibuja `brand/logo.svg` sobre un fondo oscuro
- **THEN** no aparece un recuadro blanco alrededor: el fondo del logo es transparente

#### Scenario: Paleta oscura
- **WHEN** una página incluye `styles/ticketera.css`
- **THEN** declara `color-scheme: dark` y las variables `--tk-color-fondo`,
  `--tk-color-superficie`, `--tk-color-texto` y `--tk-color-primario` con los colores del tema
  oscuro

#### Scenario: Marca en una interfaz
- **GIVEN** una interfaz que usa los assets compartidos
- **WHEN** se abre cualquiera de sus páginas
- **THEN** el título de la pestaña dice "tiketeAR", el encabezado muestra el logo y la página usa
  el tema oscuro

### Requirement: Fondo común de las páginas
Los assets compartidos SHALL incluir `brand/fondo.svg`, el boleto ilustrado del logo (sin las
letras de la marca) con fondo transparente, y la clase `tk-pagina` de `styles/ticketera.css`
SHALL usarlo como fondo repetido de las páginas, cubierto por una capa del color de fondo del
tema para que el contenido se lea sin esfuerzo. La ruta del fondo en el CSS MUST ser absoluta
(`/shared/brand/fondo.svg`), porque Reflex incorpora la hoja de estilos a sus estilos globales.

#### Scenario: Fondo en una interfaz
- **GIVEN** una interfaz que usa los assets compartidos y la clase `tk-pagina`
- **WHEN** se abre una de sus páginas
- **THEN** detrás del contenido se ve el boleto ilustrado repetido y atenuado, y
  `/shared/brand/fondo.svg` responde con el mismo contenido que `assets/brand/fondo.svg`

#### Scenario: Fondo transparente
- **WHEN** se dibuja `brand/fondo.svg` sobre un color
- **THEN** solo se ve el boleto: el resto del recuadro es transparente
