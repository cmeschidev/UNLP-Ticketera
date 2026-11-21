# Design

## Context

El flujo era `feature/<servicio>/<change>` → `service/<servicio>` → `main`, documentado en
`CONTRIBUTE.md` y `openspec/config.yaml`, sin ningún control automático: la regla "no hay commits
directos a `main` ni a `service/*`" dependía de la disciplina del equipo. La CI completa
(`etapa1-platform-ci`) todavía no existe.

## Goals / Non-Goals

**Goals:**
- Una rama `dev` donde se integra y prueba el sistema completo antes de entregar.
- Que GitHub impida saltear el recorrido, no solo que esté documentado.

**Non-Goals:**
- Tests, lint y validación de specs en la CI (`etapa1-platform-ci`).
- Flujo de hotfix desde `main`: se resuelve con un change normal que recorre las ramas.

## Decisions

### 1. Workflow propio para el origen del PR

La protección de ramas de GitHub permite exigir PR, pero no restringir desde qué rama viene el
PR. Un workflow liviano (`flujo-de-ramas`, job `origen-del-pr`, sin checkout ni permisos) compara
`github.base_ref` con `github.head_ref` y falla si el origen no corresponde; al marcarlo como check
obligatorio, el PR no se puede mergear.

### 2. Nombres de rama por variables de entorno

`github.head_ref` lo elige quien abre el PR. Interpolarlo con `${{ }}` dentro de `run:` permitiría
inyectar comandos con el nombre de la rama, así que se pasa por `env:` y el script lo usa como
`"$HEAD"`.

### 3. Protección con rulesets de GitHub

Se configura un ruleset para `main`, `dev` y `service/*`: PR obligatorio (bloquea los pushes
directos), check `origen-del-pr` obligatorio y bloqueo de force push y de borrado. Se usa un
ruleset en lugar de reglas por rama porque cubre `service/*` con un solo patrón.

### 4. `service/*` nuevas desde `dev`

Las ramas de servicio nuevas salen de `dev`, que tiene la infraestructura compartida integrada.
Las existentes (`service/identity`, `catalog`, `sales`, `payments`, creadas desde `main`) no hace
falta recrearlas: `dev` y `main` parten del mismo commit.

## Risks / Trade-offs

- [En un repositorio privado de una cuenta gratuita, GitHub puede no aplicar rulesets ni
  protección de ramas] → el workflow sigue marcando el PR como fallido y la regla queda
  documentada; si la API lo rechaza, se registra en la bitácora.

## Migration Plan

Crear `dev` desde `main`, pushear el workflow y configurar la protección. Rollback: revertir el
commit y borrar el ruleset.

## Open Questions

Ninguna.
