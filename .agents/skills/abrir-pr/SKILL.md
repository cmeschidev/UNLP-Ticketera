---
name: abrir-pr
description: Abre un pull request de tiketeAR respetando el flujo de ramas. Valida la rama base, los commits y archivos incluidos, la sincronización con la base y los conflictos, pushea la rama feature, escribe el título y la descripción con lo que de verdad se probó y verifica los checks. También actualiza la descripción de un PR abierto. Usar cuando el usuario pida abrir, crear, lanzar o generar un PR, o llevar una rama a service, dev o main. No escribe commits ni mergea.
allowed-tools: Bash(git:*), Bash(gh:*), Bash(uv:*), Bash(openspec:*)
metadata:
  author: tiketeAR
  version: "1.0"
---

Abre un pull request respetando el flujo de ramas de [CONTRIBUTE.md](../../../CONTRIBUTE.md). Para
commitear está `git-commit`, y para mergear o cerrar, `cerrar-pr`.

Abrir un PR es público: hacerlo solo si el usuario lo pidió. Pedir "commit y push" no incluye el PR.

## 1. Determinar las ramas

| Rama de origen | Base |
|---|---|
| `feature/<servicio>/<change>` | `service/<servicio>`, el mismo servicio |
| `service/<servicio>` | `dev` |
| `dev` | `main`, solo si el usuario lo pidió expresamente (ver "Cierre de etapa y tags") |

Otra combinación la rechaza el check `origen-del-pr`: no abrir el PR, explicar el recorrido y proponer
la rama correcta.

```bash
git fetch origin
git status -sb
gh pr list --head <origen> --state all --json number,state,baseRefName,url
```

- Con un PR abierto de esa rama a la misma base, no crear otro: informar el existente y, si corresponde,
  actualizar su descripción (paso 5).
- Con uno ya mergeado, verificar en el paso 2 que haya commits nuevos.

## 2. Revisar qué entra

Siempre contra las ramas remotas:

```bash
git log --oneline origin/<base>..<origen>
git diff --stat origin/<base>...<origen>
git rev-list --left-right --count origin/<base>...<origen>   # lo que falta de la base, lo propio
git merge-tree --write-tree origin/<base> <origen>           # conflictos, sin tocar el árbol
```

`<origen>` es la rama local para `feature/*` y `origin/<rama>` para `service/*` y `dev`.

Detenerse y consultar al usuario si:

- no hay commits propios;
- hay cambios sin commitear que parecen parte del change. Los archivos sin versionar a propósito no
  cuentan, pero se mencionan si hay duda;
- entran commits o archivos ajenos al change, por ejemplo de otro servicio;
- hay conflictos. En `feature/*` se resuelven mergeando la base en la rama; en `service/*`, con un PR
  `feature/<servicio>/...-sync-dev` previo. No resolverlos sin que el usuario lo pida;
- el diff contiene secretos, `.env`, datos personales o binarios inesperados;
- la rama está atrás de su base en código que el change usa o modifica. Estar atrás sin conflictos no
  impide el PR: se informa.

Leer el diff, no solo el listado: la descripción sale de ahí.

## 3. Verificar

| Control | Cómo |
|---|---|
| Lint y formato | `uv run ruff check` y `uv run ruff format --check`, desde la raíz |
| Specs, si cambió `openspec/` | `openspec validate --specs --strict`, y `openspec validate <change> --strict` si está activo |
| Change terminado | Archivado, con todas las tareas hechas y su entrada en `docs/bitacora.md`, salvo que el PR sea solo de una propuesta, una spec o documentación |
| Tests | Los del servicio afectado. Alcanza una corrida anterior **sobre el mismo código**; si no la hay, correrlos o decir que no se corrieron |

Un control que falla se informa y se consulta. Nunca se omite ni se presenta como aprobado. Por ahora la
CI no corre los tests: lo que diga la descripción es la única evidencia para quien revisa.

## 4. Push

Solo de `feature/*`, sin `--force` y con el destino explícito:

```bash
git push origin <rama>:refs/heads/<rama>
```

`service/*`, `dev` y `main` no se pushean: el PR usa lo que ya está en el remoto. Si el remoto tiene
commits que la rama local no tiene, detenerse y consultar.

## 5. Abrir

Escribir la descripción en un archivo temporal fuera del repo y pasarla con `--body-file`, porque las
comillas, los acentos y los saltos de línea se rompen en la línea de comandos:

```bash
gh pr create --base <base> --head <origen> --title "<título>" --body-file <archivo>
gh pr edit <N> --body-file <archivo>      # para actualizar uno abierto
```

**Título**
- `feature/*` con código: convencional y en español, `feat(identity): solicitudes de roles`. Con `!` si
  rompe un contrato.
- `feature/*` solo de documentación: una frase, `Spec de solicitudes de roles en identity`.
- `service/*` → `dev`: `Integrar service/<servicio> en dev: <qué suma>`.
- Sincronización: `Sincronizar service/<servicio> con dev`.

**Descripción**, en español y solo con las secciones que aporten:

```markdown
## Resumen

Qué cambia y por qué, desde el comportamiento. Una viñeta por tema, sin listar archivos.
Change de OpenSpec que archiva y specs que agrega o modifica.

## Para revisar

- Migraciones, contratos que cambian, variables nuevas, orden de despliegue.
- Decisiones discutibles, riesgos y lo que queda pendiente o depende de otro PR.

## Pruebas

- [x] Lo que se corrió, con su resultado, por ejemplo: 923 tests de identity
- [ ] Lo que no se corrió, y por qué
```

- `[x]` solo para lo que se ejecutó y pasó. Si se corrió sobre una versión anterior, decirlo.
- `service/*` → `dev`: citar los PRs que incluye y no repetir sus descripciones. Si se toman sus
  pruebas, aclarar que son de esos PRs.
- Mencionar a personas con `@` solo si el usuario lo pide. Entre comillas invertidas si es código.
- Sin datos personales, credenciales ni rutas de la máquina local.
- Si el agente tiene una línea de atribución configurada, va al final.

No asignar revisores, etiquetas ni milestones, y no abrirlo como borrador, salvo pedido.

## 6. Verificar e informar

```bash
gh pr view <N> --json number,state,url,baseRefName,headRefName,headRefOid,mergeable,changedFiles,statusCheckRollup
gh pr checks <N> --watch
```

- `mergeable: UNKNOWN`: todavía se está calculando. Volver a consultar.
- Si un check falla, leer el log (`gh run view <id> --log-failed`), informar la causa y proponer el
  arreglo.
- Verificar que `headRefOid` es el commit revisado y que `changedFiles` coincide con el diff del paso 2.

Informar en pocas líneas: link, ramas, archivos, conflictos, checks y lo que quedó sin probar. Después,
el paso siguiente del recorrido, sin ejecutarlo.

## Reglas

- No mergear, ni activar el merge automático, al terminar.
- No pushear a `service/*`, `dev` ni `main`, ni reescribir una rama ya pusheada.
- Si `gh pr create` falla, consultar `gh pr list --head <origen>` antes de reintentar: el PR puede
  haberse creado.
