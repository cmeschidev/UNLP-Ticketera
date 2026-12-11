---
name: git-commit
description: 'Use this skill when the user wants to make a Git commit or split changes into more than one commit. Also use it when the user types "/commit" or asks for a conventional commit. The skill examines the diff, stages the related files, writes a Conventional Commits message, and runs git commit. Do not use it when the user wants only a commit message and no commit. Do not use it to push, open a pull request, rebase, or change the commit history.'
---

Las instrucciones de este skill viven en `.agents/skills/git-commit/SKILL.md`, la fuente única compartida con otros clientes (Codex, Cursor, `npx skills`). Este archivo es solo el puntero para que Claude Code lo descubra.

Leé `.agents/skills/git-commit/SKILL.md` completo y seguí sus instrucciones. Las rutas relativas que mencione (otros `.md`, `scripts/`) son respecto de `.agents/skills/git-commit/`.
