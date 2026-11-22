---
name: semver
description: Versionado semántico por componente del monorepo tiketeAR (servicios y paquetes del workspace uv). Calcula la próxima versión de cada componente a partir de los commits convencionales desde su último tag, escribe pyproject.toml, CHANGELOG.md y uv.lock, prepara el commit de release por el flujo de ramas y crea los tags `<componente>-vX.Y.Z` en main. Usar cuando el usuario pida versionar, hacer una release, subir versiones, generar el changelog o crear tags de versión, o diga "semver", "bump" o "qué versión toca".
allowed-tools: Bash(python:*), Bash(git:*), Bash(uv:*), Bash(gh:*)
metadata:
  author: tiketeAR
  version: "1.0"
---

Las instrucciones de este skill viven en `.agents/skills/semver/SKILL.md`, la fuente única compartida con otros clientes (Codex, Cursor, `npx skills`). Este archivo es solo el puntero para que Claude Code lo descubra.

Leé `.agents/skills/semver/SKILL.md` completo y seguí sus instrucciones. Las rutas relativas que mencione (otros `.md`, `scripts/`) son respecto de `.agents/skills/semver/`.
