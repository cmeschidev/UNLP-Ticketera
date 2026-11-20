# Bitácora de documentación

Registro de los changes archivados y de los cierres de etapa de la Ticketera. Hay una entrada
por change archivado y una por cierre de etapa, agregadas al final en orden cronológico (ver
[`CONTRIBUTE.md`](../CONTRIBUTE.md#bitácora-de-documentación)).

Formato de cada entrada:

```markdown
## AAAA-MM-DD — <change> (Etapa <N>)

**Resumen:** qué se hizo, en una o dos oraciones.

**Decisiones:**
- decisión tomada y por qué.

**Problemas:**
- problema encontrado y cómo se resolvió (o "Ninguno").
```

Para el cierre de una etapa, el título es `## AAAA-MM-DD — Cierre de la Etapa <N>` y el resumen
lista los changes incluidos y el tag `etapa-<N>`.

---

## 2026-11-04 — etapa1-platform-base (Etapa 1)

**Resumen:** se creó la base compartida del monorepo: workspace uv, `docker-compose.yml` con
PostgreSQL, Redis y `db-init`, los paquetes `ticketera-dbtools` y `ticketera-logging`, y la
documentación de uso y de contribución (`README.md`, `CONTRIBUTE.md` y esta bitácora).

**Decisiones:**
- `uv sync --all-packages` en lugar de `uv sync` en la spec `monorepo-workspace`, porque la raíz
  es virtual y hace falta esa opción para instalar todos los miembros del workspace.
- `redis` depende de `db-init` con `service_completed_successfully` hasta que exista el primer
  microservicio, que debe heredar esa dependencia. Efecto: si `db-init` falla, `redis` no arranca.
- La tarea 8.1 se dio por cerrada con una verificación parcial en la PC de desarrollo, y la
  prueba en una máquina con solo Docker queda para `etapa1-platform-ci`.

**Problemas:**
- `docker compose up --wait` devolvía error en 7 de 8 arranques aunque `db-init` terminara con 0,
  porque ningún servicio dependía de él. Se resolvió con la dependencia indicada arriba (8 de 8).
- AVG intercepta HTTPS y dentro del build `uv sync` fallaba con `UnknownIssuer`. Se resolvió en
  esa PC con excepciones para `pypi.org` y `files.pythonhosted.org`, sin cambios en el repositorio.
- La verificación de la tarea 8.1 corrió con las excepciones de AVG activas, con otro nombre de
  proyecto y otros puertos para conservar los volúmenes existentes, y con el `docker-compose.yml`
  corregido copiado sobre el clon, porque todavía no estaba commiteado.
