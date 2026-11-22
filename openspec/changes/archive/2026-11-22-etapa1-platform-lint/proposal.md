# Proposal

## Why

El monorepo tiene 246 archivos Python en cuatro servicios y cuatro paquetes, y nada verifica su
estilo ni detecta errores estáticos. El código ya trae comentarios `# noqa` con códigos de ruff
(`E402`, `F401`, `BLE001`), pero ruff no está instalado, configurado ni en la CI. Hoy reformatearía
90 archivos y marca 127 imports desordenados, 10 `except` demasiado amplios y otros problemas
menores. Conviene fijarlo antes de que crezcan sales y catalog en las próximas etapas: después,
cada PR mezclaría cambios de estilo con cambios de lógica.

Pertenece a la **Etapa I** de `docs/requerimientos.pdf`, en el entregable `CONTRIBUTE.md`
("flujo de trabajo: feature branches, tests y CI"). Sin cambiar comportamiento, agrega al flujo de
trabajo un control de calidad automático en cada PR.

## What Changes

- **Ruff** como linter y formateador único del monorepo. Su configuración está en el
  `pyproject.toml` raíz y se aplica a todos los servicios, paquetes, migraciones y scripts del
  repositorio.
- **Ruff como dependencia de desarrollo** del workspace, con la versión fijada en `uv.lock`:
  `uv run ruff check` y `uv run ruff format` dan el mismo resultado en cualquier máquina.
- **Reglas activas:** errores (`F`), estilo (`E`, `W`), orden de imports (`I`), sintaxis moderna
  para Python 3.12 (`UP`), bugs probables (`B`), simplificaciones (`SIM`) y `except` amplios
  (`BLE`). La línea es de 120 caracteres. Las llamadas de FastAPI en valores por defecto
  (`Depends`, `Query`, `Header`, ...) no cuentan como `B008`. Las excepciones puntuales van con
  `# noqa: <regla>` y una justificación.
- **Formateo de todo el código existente** con `ruff format`, en un commit propio de puro
  reformateo, separado de las correcciones del linter para que cada uno se pueda revisar por
  separado.
- **Corrección de todos los hallazgos del linter.** Cada `except` amplio y cada regla `B`/`SIM`
  se revisa a mano: se corrige o se justifica con `noqa`.
- **Workflow de GitHub Actions `lint`:** en cada PR contra `main`, `dev` o `service/*` corre
  `ruff check` y `ruff format --check`. Para que bloquee el merge, se agrega a los checks
  obligatorios de la protección de ramas, igual que `flujo-de-ramas`.
- **`CONTRIBUTE.md`:** cómo correr ruff antes de commitear, la extensión recomendada para VS Code y
  el check `lint` en la sección CI.

## Capabilities

### New Capabilities

- `platform/code-quality`: estilo y análisis estático del código Python del monorepo. Define una
  única configuración de lint y formato, cómo se corre localmente con una versión fijada y cómo la
  CI rechaza un PR que no la cumple. Puede crecer con otras verificaciones estáticas, como tipos.

### Modified Capabilities

(ninguna)

## Impact

- **Código:** reformateo de unos 90 archivos y correcciones menores en `services/*`, `packages/*` y
  sus tests (imports, anotaciones `X | None`, `except` específicos). No cambia el comportamiento:
  todas las suites de tests tienen que seguir pasando sin modificar sus aserciones.
- **Archivos:** `pyproject.toml` raíz (`[tool.ruff]` y dependencia de desarrollo), `uv.lock`,
  `.github/workflows/lint.yml` y `CONTRIBUTE.md`.
- **Ramas abiertas:** cualquier rama que siga abierta después del merge va a tener conflictos de
  formato. Se resuelven corriendo `uv run ruff format` sobre la rama y volviendo a mergear. Al
  momento de proponer este change no hay ramas de features abiertas. `etapa1-catalog-contrato-eventos`
  solo tiene artefactos de OpenSpec, sin código.
- **Imágenes Docker y compose:** sin cambios. Ruff no se instala en las imágenes de los servicios
  (es dependencia de desarrollo).
- **Rollback:** revertir el merge del change en `service/platform`, o en `dev` si ya llegó ahí.
  Como el reformateo y las correcciones no cambian comportamiento, revertirlos no afecta el
  funcionamiento. Si solo molesta el check en la CI, alcanza con sacarlo de los checks obligatorios
  de la protección de ramas o borrar `.github/workflows/lint.yml`, sin tocar el código.
