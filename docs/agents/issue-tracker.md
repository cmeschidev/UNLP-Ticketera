# Issue tracker: Markdown local

Las specs e issues de este repo viven como archivos Markdown en `.scratch/`, que se versiona en git:
los archivos nuevos se commitean junto con el trabajo que los origina.

## Convenciones

- Una feature por carpeta: `.scratch/<feature-slug>/`
- La spec es `.scratch/<feature-slug>/spec.md`
- Las tareas de implementación van un archivo por ticket en `.scratch/<feature-slug>/issues/<NN>-<slug>.md`, numerados desde `01`; nunca un único archivo con todos los tickets
- El estado de triage se registra con una línea `Status:` cerca del principio de cada issue
- Los comentarios y el historial se agregan al final del archivo, bajo `## Comments`

## Cuando un skill dice "publicar en el issue tracker"

Crear un archivo nuevo en `.scratch/<feature-slug>/` (y la carpeta, si no existe).

## Cuando un skill dice "traer el ticket correspondiente"

Leer el archivo de la ruta indicada. Normalmente el usuario pasa la ruta o el número de issue.

## Relación con OpenSpec

Las specs de `.scratch/` son insumo de trabajo. Los cambios del sistema se proponen e implementan como changes de OpenSpec (`/opsx:propose`), que siguen siendo la fuente de verdad del comportamiento.
