# platform/monorepo-workspace Specification

## Purpose

Define la estructura del monorepo de la Ticketera y cómo se instalan, ejecutan y prueban, desde una única raíz, todos sus microservicios y paquetes compartidos.

## Requirements

### Requirement: Estructura del monorepo
El repositorio SHALL organizar los microservicios en `services/<service-name>/` y el código compartido en `packages/<package-name>/`, y cada uno de ellos SHALL ser un proyecto independiente con sus propias dependencias declaradas.

#### Scenario: Carpetas base presentes
- **GIVEN** un clon nuevo del repositorio
- **WHEN** se inspecciona la raíz
- **THEN** existen las carpetas `services/` y `packages/` y un `README.md` que describe su convención

### Requirement: Instalación unificada desde la raíz
El repositorio SHALL permitir instalar todas las dependencias de todos los servicios y paquetes con un único comando ejecutado en la raíz, usando un único archivo de lock versionado.

#### Scenario: Instalación en un clon nuevo
- **GIVEN** una máquina con uv instalado y un clon nuevo del repositorio
- **WHEN** se ejecuta `uv sync --all-packages` en la raíz
- **THEN** se crea un único entorno con todos los miembros del workspace instalados, sin errores

#### Scenario: Lock reproducible
- **GIVEN** el archivo de lock versionado en el repositorio
- **WHEN** se ejecuta `uv sync --locked --all-packages`
- **THEN** la instalación usa exactamente las versiones del lock y falla si el lock está desactualizado

### Requirement: Nuevos miembros detectados automáticamente
Todo proyecto creado dentro de `services/` o `packages/` SHALL formar parte del workspace sin modificar la configuración de la raíz.

#### Scenario: Alta de un paquete nuevo
- **GIVEN** un nuevo proyecto con su `pyproject.toml` en `packages/nuevo-paquete/`
- **WHEN** se ejecuta `uv sync --all-packages` en la raíz
- **THEN** el paquete queda instalado y es importable desde cualquier otro miembro que lo declare como dependencia

### Requirement: Paquetes compartidos consumibles por los servicios
Un servicio SHALL poder declarar un paquete de `packages/` como dependencia y usar su versión local del repositorio, sin publicarlo en un índice externo.

#### Scenario: Servicio que usa un paquete compartido
- **GIVEN** un servicio que declara `ticketera-logging` como dependencia
- **WHEN** se ejecuta `uv sync --all-packages` y luego se importa `ticketera_logging` desde el servicio
- **THEN** se importa el código local de `packages/ticketera-logging/`

### Requirement: Ejecución de tests por miembro
Cada servicio y paquete SHALL poder ejecutar sus tests de forma aislada con `uv run pytest` desde su propia carpeta.

#### Scenario: Tests de un paquete
- **GIVEN** el paquete `packages/ticketera-logging/` con su carpeta `tests/`
- **WHEN** se ejecuta `uv run pytest` dentro de esa carpeta
- **THEN** se ejecutan solo los tests de ese paquete y el comando termina con código 0 si todos pasan

### Requirement: Archivos locales excluidos del control de versiones
El repositorio SHALL excluir del control de versiones los entornos virtuales, los archivos de logs, los archivos `.env` con secretos y los artefactos generados por Reflex, y SHALL versionar un `.env.example` que documente todas las variables configurables sin valores secretos reales.

#### Scenario: Archivos generados no aparecen como cambios
- **GIVEN** un entorno donde se ejecutaron servicios que generaron `logs/`, `.venv/` y `.env`
- **WHEN** se ejecuta `git status`
- **THEN** ninguno de esos archivos aparece como archivo sin seguimiento

#### Scenario: Variables documentadas
- **GIVEN** el archivo `.env.example` de la raíz
- **WHEN** se lo copia a `.env` sin modificarlo
- **THEN** contiene todas las variables configurables de la base de datos, Redis, los puertos y el logging, cada una con su valor por defecto, y el sistema se comporta igual que sin `.env`
