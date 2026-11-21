# Tasks

Microservicio: `platform` (Etapa I). Branch: `feature/platform/etapa1-platform-dev-branch`, desde
`feature/platform/etapa1-platform-background`.

## 1. Documentación

- [x] 1.1 Actualizar `CONTRIBUTE.md` (tabla de ramas con `dev`, recorrido, quién entra a cada rama, protección de ramas, CI y cierre de etapa) y las reglas del flujo en `openspec/config.yaml`; verificar que `config.yaml` sigue siendo YAML válido

## 2. Control automático

- [x] 2.1 Crear `.github/workflows/flujo-de-ramas.yml` (job `origen-del-pr`, nombres de rama por `env:`, sin permisos); verificar la lógica localmente con los casos permitidos y rechazados de cada rama destino
- [x] 2.2 Crear `dev` desde `main` en origin e intentar configurar con `gh` la protección de `main`, `dev` y `service/*`; verificar la respuesta de la API (403 en repositorio privado sin Pro: el equipo decidió quedarse con el workflow y la regla documentada)

## 3. Verificación

- [x] 3.1 Ejecutar `openspec validate etapa1-platform-dev-branch --strict` y `openspec validate --specs --strict`; verificar que no hay errores

## Workflow follow-up

- Abrir el PR de `feature/platform/etapa1-platform-dev-branch` contra `service/platform`.
