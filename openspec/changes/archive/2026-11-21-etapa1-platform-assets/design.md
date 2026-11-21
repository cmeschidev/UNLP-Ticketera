# Design

## Context

Reflex sirve los archivos del directorio `assets/` de cada app en la raíz de su interfaz
(`assets/x.svg` → `/x.svg`) y los copia a `.web/public` en cada compilación (`reflex run` y
`reflex export`). Cada microservicio es una app Reflex independiente con su propio `assets/`, y
en Docker se construye desde la raíz del repositorio (identity copia `packages/` y `services/`).
No existe hoy un lugar para recursos comunes.

## Goals / Non-Goals

**Goals:**
- Un único origen para logo, favicon y estilos comunes.
- Que lleguen a cada interfaz sin pasos manuales, en desarrollo y en Docker.
- No provocar recargas en bucle del servidor de desarrollo.

**Non-Goals:**
- Componentes Reflex compartidos (layout, navbar): se evaluarán cuando haya más de una
  interfaz con contenido.
- Adoptar los assets en identity (se hará en un change de identity).
- CDN para los assets (producción, documentado en la Etapa III).

## Decisions

### 1. Copia a `<servicio>/assets/shared/` en lugar de symlinks

Un symlink `services/<svc>/assets/shared → ../../../assets` evitaría copiar, pero en Windows
requiere permisos o modo desarrollador, git lo guarda como texto si `core.symlinks` está
desactivado, y Docker no sigue symlinks que salen del directorio copiado. La copia funciona igual
en todos los entornos. La carpeta `shared/` se ignora en git, así que no hay duplicación
versionada.

### 2. Sincronizar desde `rxconfig.py`

Reflex importa `rxconfig.py` en cada comando y en cada proceso (incluido el reinicio del backend
en desarrollo), antes de compilar. Llamar a `sync_shared_assets(Path(__file__).parent)` ahí
garantiza que los assets estén actualizados sin un paso extra que alguien pueda olvidar. La
alternativa, un comando aparte (`ticketera-assets sync`), depende de que el desarrollador lo
corra y de agregarlo al Dockerfile; se descarta.

### 3. Escritura solo de lo que cambió, atómica

Como `rxconfig.py` se importa muchas veces, reescribir los archivos en cada import haría que el
watcher de Reflex detecte cambios y recompile en bucle. La función compara el contenido (los
assets son chicos: se comparan los bytes) y escribe solo si difiere, en un archivo temporal del
mismo directorio seguido de `os.replace`, que es atómico también en Windows. Dos procesos que
sincronizan a la vez escriben el mismo contenido, así que el último reemplazo deja un archivo
completo y correcto. Los archivos que ya no existen en el origen se borran (ignorando el error
si otro proceso ya lo hizo), y los directorios que quedan vacíos se eliminan.

### 4. Ubicación de la raíz: `uv.lock` + `assets/`, o variable de entorno

Subiendo desde el directorio del servicio, el primer directorio con `uv.lock` y `assets/` es la
raíz del workspace, tanto en el repositorio como en la imagen (el Dockerfile copia `uv.lock` y
`assets/` a `/app`). No alcanza con buscar `assets/`, porque el propio servicio tiene uno.
`TICKETERA_SHARED_ASSETS_DIR` permite indicarlo explícitamente (tests, layouts distintos).

### 5. Paquete propio `ticketera-assets`

La función no es de logging, auth ni base de datos, así que no encaja en los paquetes
existentes. Un paquete chico sin dependencias (solo la biblioteca estándar y `logging`) se puede
importar desde `rxconfig.py` sin arrastrar nada. Registra con `logging.getLogger`, que
`ticketera-logging` integra con structlog cuando el servicio ya configuró el logging.

## Risks / Trade-offs

- [Un desarrollador edita `services/<svc>/assets/shared/` en lugar del origen] → se pierde en la
  siguiente sincronización. Mitigación: el `README.md` de `assets/` lo aclara y la carpeta está
  ignorada en git, así que el cambio ni siquiera aparece en `git status`.
- [Assets grandes harían lenta la comparación por bytes] → el README limita el directorio a
  recursos livianos (SVG, CSS, imágenes optimizadas).

## Migration Plan

No hay migración: es un directorio y un paquete nuevos. Rollback: revertir el commit.

## Open Questions

Ninguna.
