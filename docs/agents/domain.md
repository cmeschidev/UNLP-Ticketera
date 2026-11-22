# Documentos de dominio

Cómo los skills de ingeniería usan la documentación de dominio de este repo al explorar el código.

## Antes de explorar, leer

- **`GLOSSARY.md`** en la raíz.
- **`docs/adr/`**: los ADRs que tocan el área en la que vas a trabajar.

Si alguno no existe, **seguir sin avisar**: no señalar que falta ni proponer crearlo de antemano. El skill `/domain-modeling` los crea recién cuando se resuelven términos o decisiones.

## Estructura (un solo contexto)

```
/
├── GLOSSARY.md
├── docs/adr/
│   └── 0001-<slug>.md
└── services/ y packages/
```

## Usar el vocabulario del glosario

Cuando nombres un concepto del dominio (en una spec, una propuesta de refactor, una hipótesis o el nombre de un test), usá el término tal como lo define `GLOSSARY.md`, sin los sinónimos que el glosario marca como a evitar. Si el concepto no está en el glosario, es una señal: o estás inventando lenguaje que el proyecto no usa, o hay un hueco real (anotalo para `/domain-modeling`).

## Señalar conflictos con ADRs

Si lo que proponés contradice un ADR existente, decilo explícitamente en lugar de pisarlo:

> _Contradice ADR-0007 (…), pero vale reabrirlo porque…_
