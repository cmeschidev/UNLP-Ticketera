---
name: abrir-pr
description: Abre un pull request de tiketeAR respetando el flujo de ramas. Valida la rama base, los commits y archivos incluidos, la sincronización con la base y los conflictos, pushea la rama feature, escribe el título y la descripción con lo que de verdad se probó y verifica los checks. También actualiza la descripción de un PR abierto. Usar cuando el usuario pida abrir, crear, lanzar o generar un PR, o llevar una rama a service, dev o main. No escribe commits ni mergea.
allowed-tools: Bash(git:*), Bash(gh:*), Bash(uv:*), Bash(openspec:*)
metadata:
  author: tiketeAR
  version: "1.0"
---

Las instrucciones de este skill viven en `.agents/skills/abrir-pr/SKILL.md`, la fuente única compartida con otros clientes (Codex, Cursor, `npx skills`). Este archivo es solo el puntero para que Claude Code lo descubra.

Leé `.agents/skills/abrir-pr/SKILL.md` completo y seguí sus instrucciones. Las rutas relativas que mencione (otros `.md`, `scripts/`) son respecto de `.agents/skills/abrir-pr/`.
