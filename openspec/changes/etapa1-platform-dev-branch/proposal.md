# Proposal

## Why

Hasta ahora cada `service/<servicio>` se mergeaba directo en `main`, así que el sistema completo
recién se probaba junto en la rama de entrega. El equipo decidió agregar una rama de integración
`dev`: el recorrido de un cambio pasa a ser `feature/<servicio>/<change>` → `service/<servicio>`
→ `dev` → `main`, y a `main` solo puede entrar `dev`. Así cada entrega se prueba completa en
`dev` antes de llegar a `main`, y ningún servicio llega a `main` por su cuenta.

Pertenece a la **Etapa I (Core)** de `docs/requerimientos.pdf`: es parte del flujo de trabajo que
documenta `CONTRIBUTE.md` (entregable del enunciado). No cambia requerimientos funcionales.

## What Changes

- Nueva rama `dev`, creada desde `main`, como integración de todos los microservicios.
- `CONTRIBUTE.md`: tabla de ramas con `dev`, el recorrido completo, quién entra a cada rama, la
  protección de ramas en GitHub, el workflow en la sección de CI y el cierre de etapa desde `dev`.
- `openspec/config.yaml`: las reglas del flujo de ramas que siguen los changes.
- Nuevo workflow de GitHub Actions `.github/workflows/flujo-de-ramas.yml` (check
  `origen-del-pr`): en cada PR contra `main`, `dev` o `service/*` rechaza los que no vienen de la
  rama permitida.
- Protección de ramas en GitHub para `main`, `dev` y `service/*`: PR obligatorio, check
  `origen-del-pr` obligatorio y sin force push.

## Capabilities

### New Capabilities
- `platform/branch-flow`: recorrido de ramas del repositorio y su control automático en los PR.

### Modified Capabilities
<!-- Ninguna. -->

## Impact

- Documentación del flujo, `openspec/config.yaml`, el workflow y la configuración del
  repositorio en GitHub. Sin cambios de código.
- Las `service/*` nuevas salen de `dev`; las existentes (creadas desde `main`) siguen valiendo.
- **Rollback:** revertir el commit y quitar la protección de `dev` en GitHub.
