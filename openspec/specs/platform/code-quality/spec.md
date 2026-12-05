# platform/code-quality Specification

## Purpose

Define cómo se mantiene el estilo y la calidad estática del código Python del monorepo: una única
configuración de lint y formato para todos los servicios y paquetes, que se corre igual en cualquier
máquina y que la CI exige en cada PR.

## Requirements

### Requirement: Configuración única de lint y formato
El repositorio SHALL definir en un único lugar, en la raíz, las reglas de lint y de formato del
código Python, y SHALL aplicarlas a todos los servicios, paquetes, tests, migraciones y scripts del
repositorio sin configuración propia por miembro.

#### Scenario: Miembro nuevo del workspace
- **GIVEN** un servicio nuevo creado en `services/<servicio>/` sin configuración de lint propia
- **WHEN** se corre el lint desde la raíz
- **THEN** sus archivos se revisan con las mismas reglas que el resto del repositorio

#### Scenario: Lint desde la carpeta de un servicio
- **WHEN** se corre el lint desde `services/payments/`
- **THEN** usa la configuración de la raíz y da el mismo resultado para esos archivos que desde la raíz

### Requirement: Versión fijada de la herramienta
La herramienta de lint y formato SHALL instalarse como dependencia de desarrollo del workspace, con
la versión fijada en el lockfile, de modo que el mismo código dé el mismo resultado en cualquier
máquina y en la CI. MUST NOT instalarse en las imágenes Docker de los servicios.

#### Scenario: Dos máquinas
- **GIVEN** dos clones del mismo commit sincronizados con el lockfile
- **WHEN** se corre el lint y la verificación de formato en ambos
- **THEN** los resultados son idénticos

#### Scenario: Imagen de un servicio
- **WHEN** se construye la imagen Docker de un servicio
- **THEN** la herramienta de lint no está instalada en ella

### Requirement: Reglas activas
El lint SHALL detectar como mínimo: errores estáticos (nombres indefinidos, imports sin usar),
imports desordenados, sintaxis anterior a Python 3.12 con reemplazo moderno, bugs probables,
simplificaciones evidentes y `except` que capturan cualquier excepción. El largo máximo de línea
SHALL ser de 120 caracteres.

#### Scenario: Import sin usar
- **GIVEN** un módulo que importa un nombre que no usa
- **WHEN** se corre el lint
- **THEN** reporta el archivo, la línea y la regla incumplida, y termina con error

#### Scenario: Except amplio
- **GIVEN** un bloque `except Exception:` sin justificación
- **WHEN** se corre el lint
- **THEN** lo reporta como error

#### Scenario: Dependencias de FastAPI
- **GIVEN** un endpoint que declara `Depends(...)`, `Query(...)` o `Header(...)` como valor por defecto
- **WHEN** se corre el lint
- **THEN** no lo reporta como llamada en un argumento por defecto

### Requirement: Excepciones justificadas
Una regla SHALL poder desactivarse solo en la línea afectada, nombrando la regla e indicando el
motivo en un comentario. Las desactivaciones genéricas, sin regla, MUST NOT usarse.

#### Scenario: Excepción puntual
- **GIVEN** un `except Exception` necesario en un relay que no debe morir, marcado con la regla y el motivo
- **WHEN** se corre el lint
- **THEN** esa línea no se reporta y el resto del archivo se sigue revisando

#### Scenario: Desactivación genérica
- **GIVEN** una línea con una desactivación sin código de regla
- **WHEN** se corre el lint
- **THEN** la desactivación se reporta como error

### Requirement: Código conforme
Todo el código Python del repositorio SHALL cumplir el lint y estar formateado según la
configuración, y la corrección de los hallazgos MUST NOT cambiar el comportamiento.

#### Scenario: Repositorio limpio
- **WHEN** se corren el lint y la verificación de formato sobre la raíz del repositorio
- **THEN** ambos terminan sin errores

#### Scenario: Comportamiento intacto
- **GIVEN** el código formateado y corregido
- **WHEN** se corren los tests de todos los servicios y paquetes
- **THEN** pasan todos, sin haber modificado las aserciones de los tests existentes

### Requirement: Corrección automática local
Los desarrolladores SHALL poder formatear el código y aplicar las correcciones automáticas del lint
con un comando cada uno, desde la raíz o desde la carpeta de un miembro.

#### Scenario: Formatear antes de commitear
- **GIVEN** un archivo con imports desordenados y formato distinto al configurado
- **WHEN** el desarrollador corre la corrección automática del lint y el formateo
- **THEN** el archivo queda conforme y la verificación posterior pasa sin errores

### Requirement: Verificación en cada PR
La CI SHALL correr el lint y la verificación de formato en cada PR contra `main`, `dev` o
`service/*`. El check SHALL fallar si hay hallazgos o archivos sin formatear, indicando cuáles, y
SHALL poder marcarse como obligatorio en la protección de ramas.

#### Scenario: PR conforme
- **WHEN** se abre un PR cuyo código cumple el lint y el formato
- **THEN** el check `lint` pasa

#### Scenario: PR con hallazgos
- **WHEN** se abre un PR con un import sin usar o un archivo sin formatear
- **THEN** el check `lint` falla y su salida nombra el archivo y el problema

#### Scenario: PR actualizado
- **GIVEN** un PR con el check `lint` fallido
- **WHEN** se pushea un commit que corrige los hallazgos
- **THEN** el check se vuelve a correr y pasa

#### Scenario: Ejecuciones concurrentes
- **GIVEN** dos pushes seguidos al mismo PR
- **WHEN** la CI recibe el segundo antes de terminar el primero
- **THEN** la ejecución anterior se cancela y el estado del check refleja el último commit

### Requirement: Permisos mínimos de la CI
El workflow de lint SHALL ejecutarse con permisos de solo lectura sobre el repositorio y MUST NOT
modificar el código del PR ni publicar commits.

#### Scenario: PR desde una rama con código mal formateado
- **WHEN** corre el check `lint`
- **THEN** solo informa los problemas; no agrega commits ni cambia archivos de la rama
