# Spec Delta

## Purpose

Define el recorrido de ramas del repositorio (`feature/<servicio>/<change>` → `service/<servicio>`
→ `dev` → `main`) y cómo se controla automáticamente en cada PR, para que ningún cambio llegue a
`main` sin pasar por la integración del sistema completo en `dev`.

## ADDED Requirements

### Requirement: Recorrido de ramas
Los cambios SHALL entrar al repositorio solo por PR y siguiendo el recorrido
`feature/<servicio>/<change>` → `service/<servicio>` → `dev` → `main`. A `main` MUST entrar solo
`dev`; a `dev`, solo ramas `service/*`; y a `service/<servicio>`, solo ramas
`feature/<servicio>/*`.

#### Scenario: Entrega
- **GIVEN** todos los servicios de una etapa integrados en `dev`
- **WHEN** se abre un PR de `dev` a `main`
- **THEN** el check `origen-del-pr` pasa

#### Scenario: Servicio directo a main
- **WHEN** se abre un PR de `service/catalog` (o de cualquier `feature/*`) a `main`
- **THEN** el check `origen-del-pr` falla con un mensaje que indica que a `main` solo entra `dev`

#### Scenario: Integración de un servicio
- **WHEN** se abre un PR de `service/catalog` a `dev`
- **THEN** el check pasa, y un PR de `feature/catalog/...` a `dev` falla

#### Scenario: Change de otro servicio
- **WHEN** se abre un PR de `feature/sales/...` a `service/catalog`
- **THEN** el check falla, y uno de `feature/catalog/...` a `service/catalog` pasa

### Requirement: Nombres de rama como datos
El workflow SHALL leer los nombres de las ramas del PR de variables de entorno y MUST NOT
interpolarlos en el script, para que el nombre de una rama no pueda inyectar comandos.

#### Scenario: Rama con caracteres especiales
- **GIVEN** un PR desde una rama cuyo nombre contiene `$(...)` o comillas
- **WHEN** corre el check
- **THEN** el nombre se trata como texto: el check falla por la regla de origen y no ejecuta nada
  del nombre

### Requirement: Ramas protegidas
`main`, `dev` y `service/*` SHALL estar protegidas en GitHub: no aceptan pushes directos ni
force push, y un PR solo se puede mergear si pasa el check `origen-del-pr`.

#### Scenario: Push directo
- **WHEN** alguien intenta `git push origin main` (o a `dev` o a un `service/*`) con commits
  propios
- **THEN** GitHub rechaza el push
