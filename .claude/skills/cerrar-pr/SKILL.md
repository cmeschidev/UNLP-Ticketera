---
name: cerrar-pr
description: Cierra un pull request de tiketeAR, ya sea mergeándolo o cerrándolo sin mergear. Verifica estado, recorrido de ramas, checks, conflictos y revisiones, mergea con merge commit fijado al commit verificado e informa qué ramas quedan por sincronizar. Usar cuando el usuario pida mergear, integrar, cerrar o descartar un PR, o diga "mergeá el PR" o "cerrá el PR". No abre PRs ni escribe commits.
allowed-tools: Bash(git:*), Bash(gh:*)
metadata:
  author: tiketeAR
  version: "1.0"
---

Las instrucciones de este skill viven en `.agents/skills/cerrar-pr/SKILL.md`, la fuente única compartida con otros clientes (Codex, Cursor, `npx skills`). Este archivo es solo el puntero para que Claude Code lo descubra.

Leé `.agents/skills/cerrar-pr/SKILL.md` completo y seguí sus instrucciones. Las rutas relativas que mencione (otros `.md`, `scripts/`) son respecto de `.agents/skills/cerrar-pr/`.
