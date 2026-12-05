# Tasks

Microservicio: `identity` (Etapa I). Branch: `feature/identity/etapa1-identity-brand`, desde
`feature/identity/etapa1-identity-auth` con `feature/platform/etapa1-platform-brand` integrado
(trae `ticketera-assets` y la marca).

## 1. Assets compartidos

- [x] 1.1 Agregar `ticketera-assets` a `pyproject.toml`, `sync_shared_assets` a `rxconfig.py`, `assets/shared/` a `.gitignore` y `COPY assets/` al Dockerfile; escribir el test de que `rxconfig.py` sincroniza los assets; verificar con `uv run pytest tests/unit/test_assets.py` y que `uv.lock` se actualizó

## 2. Tema y marca

- [x] 2.1 Configurar `rx.App` con la hoja de estilos común, el favicon y `rx.theme(appearance="dark", accent_color="blue", gray_color="slate")`; reemplazar en `common.py` la barra de texto por el encabezado con el logo y los colores fijos por las clases comunes
- [x] 2.2 Cambiar la marca visible a "tiketeAR" (títulos de las páginas, Swagger y mockups de `docs/mockups/identity/`)
- [x] 2.3 Dejar de precompilar el bytecode en el Dockerfile (`UV_COMPILE_BYTECODE=0`)

## 3. Verificación

- [x] 3.1 Ejecutar `uv run pytest` (unit e integration) en identity; verificar que todo pasa
- [x] 3.2 Construir la imagen, levantar el sistema desde una copia limpia y verificar que `:3001` sirve el logo, el favicon y el CSS compartidos, que dice "tiketeAR" y que login, registro, mi cuenta y administrar usuarios funcionan con el tema oscuro en el navegador
- [x] 3.3 Ejecutar `openspec validate etapa1-identity-brand --strict`; verificar que no hay errores

## Workflow follow-up

- Abrir el PR de `feature/identity/etapa1-identity-brand` contra `service/identity` (después del
  de `etapa1-identity-auth`).
