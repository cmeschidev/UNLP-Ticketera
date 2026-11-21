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

### 3. Sin protección de ramas de GitHub (por ahora)

El plan era un ruleset para `main`, `dev` y `service/*` (PR obligatorio, check `origen-del-pr`
obligatorio, sin force push ni borrado). Al configurarlo con `gh`, la API respondió 403 ("Upgrade
to GitHub Pro or make this repository public") tanto para rulesets como para la protección
clásica: el repositorio es privado y la cuenta es gratuita. El equipo evaluó activar GitHub Pro
(Student Developer Pack) o hacer público el repositorio, y decidió quedarse con el workflow: marca
como fallido todo PR que no respete el recorrido, y la regla queda documentada en
`CONTRIBUTE.md`. Los pasos para activar la protección quedan escritos para cuando haya Pro o el
repositorio sea público.

Además, para que el check sea obligatorio sin bloquear todos los PR, el workflow tiene que estar
en las ramas destino (`dev` y cada `service/*`); hoy solo está en este change.

### 4. `service/*` nuevas desde `dev`

Las ramas de servicio nuevas salen de `dev`, que tiene la infraestructura compartida integrada.
Las existentes (`service/identity`, `catalog`, `sales`, `payments`, creadas desde `main`) no hace
falta recrearlas: `dev` y `main` parten del mismo commit.

## Risks / Trade-offs

- [Sin protección, alguien puede mergear un PR con el check fallido o pushear directo a `main`]
  → el check rojo queda visible en el PR y la regla está documentada; se activa la protección si
  el repositorio pasa a Pro o a público.

## Migration Plan

Crear `dev` desde `main` y pushear el workflow. Rollback: revertir el commit.

## Open Questions

Ninguna.
