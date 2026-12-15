# Tasks

## 1. Base de la rama

- [x] 1.1 Confirmar que el PR #244 (límite de login configurable) está en `dev`, sincronizar `service/platform` con `dev` y rebasar esta rama, para que el compose tenga `LOGIN_INTENTOS_POR_IP`.

## 2. Servicio simulador: configuración y dominio (sin Locust)

- [x] 2.1 Crear `services/simulador/` como miembro del workspace:
  - `pyproject.toml` con `locust` (versión fijada) y `ticketera-eventos-ar` del workspace;
  - el paquete `simulador`;
  - `tests/unit/`.

  Después, `uv lock` y verificar que `uv sync` instala sin errores.
- [x] 2.2 `simulador/config.py`:
  - lee las URLs obligatorias y los `SIM_*` opcionales con sus valores por defecto;
  - rechaza los valores inválidos con el nombre de la variable;
  - genera `SIM_CORRIDA` si falta.

  Tests: falta una URL, valores por defecto, valores inválidos, corrida fija y corrida generada.
- [x] 2.3 `simulador/busqueda.py`:
  - arma los términos (artistas, lugares y ciudades) con el `Lector` del dataset;
  - elige un texto con un `random.Random`, con la proporción configurada de textos sin resultados.

  Tests: los términos vienen del dataset, y en 1.000 elecciones con semilla la proporción es cercana a la
  configurada.
- [x] 2.4 `simulador/umbrales.py` con `evaluar(...)`. Tests:
  - cumple;
  - falla por p95;
  - falla por errores;
  - falla por los dos, con los motivos y los valores medidos;
  - corrida sin requests.

## 3. Servicio simulador: escenarios

- [x] 3.1 `simulador/escenarios.py`: el protocolo de cliente HTTP y las tareas del visitante (portada,
  página siguiente, búsqueda, detalle). Tests con un cliente falso:
  - las URLs y los nombres de las métricas son los esperados;
  - el detalle usa un id del listado;
  - un listado vacío no es falla y no pide detalle;
  - un 5xx o un timeout se marca como falla y no lanza la excepción.
- [x] 3.2 Tareas del cliente nuevo (registro, login, mis entradas con token, un nuevo login ante un 401).
  Tests:
  - orden registro → login → pedido con `Authorization`;
  - formato del email con la corrida y emails distintos entre usuarios;
  - un 409 o 5xx en el registro marca falla y detiene al usuario;
  - un 401 hace un login y un reintento, y solo cuenta falla si el reintento falla.
- [x] 3.3 `simulador/locustfile.py`:
  - las clases `Visitante` y `ClienteNuevo`, con `weight` desde `SIM_PESO_VISITANTE`/`SIM_PESO_CLIENTE`;
  - el adaptador de `HttpUser.client` con `catch_response` y `name`;
  - el timeout;
  - el listener `quitting` que usa `evaluar` y fija `process_exit_code`.

  Test: el locustfile se importa con las variables mínimas y las clases tienen los pesos configurados.

## 4. Contenedor y compose (platform)

- [x] 4.1 `services/simulador/Dockerfile`, con base `python:3.12-slim`, uv y
  `uv sync --locked --package simulador --no-dev`.
- [x] 4.2 `entrypoint.sh`:
  - exige `SIM_ENTORNO=simulador` y, si falta, termina con un mensaje que explica el entorno separado;
  - fija `SIM_CORRIDA`;
  - en modo sin interfaz agrega `--csv`/`--html` en `/resultados/<corrida>`.
- [x] 4.3 El servicio `simulador` en `docker-compose.yml`:
  - perfil `simulador`;
  - puerto `127.0.0.1:${SIMULADOR_PORT:-8089}:8089`;
  - URLs internas, `SIM_ENTORNO`, `SIM_*` y `LOCUST_*`;
  - bind mount `./resultados-simulador:/resultados`;
  - `depends_on` de identity, catalog y sales sanos;
  - `restart: "no"`.

  Además, sumar `resultados-simulador/` a `.gitignore`.
- [x] 4.4 `simulador.env.example` en la raíz:
  - `SIM_ENTORNO`;
  - `COMPOSE_PROJECT_NAME=ticketera-sim`;
  - los puertos corridos;
  - `LOGIN_INTENTOS_POR_IP=100000`;
  - `DEMO_DATA=false`;
  - los `LOCUST_*`/`SIM_*` comentados.

  Verificar si `COMPOSE_PROJECT_NAME` del archivo de entorno le gana a `name: ticketera`. Si no le gana,
  documentar `-p` como obligatorio y quitar la variable. Sumar `SIMULADOR_PORT` a `.env.example`.

## 5. Documentación

- [x] 5.1 `services/simulador/README.md`:
  - qué genera;
  - los escenarios y sus pesos;
  - las variables;
  - el flujo del entorno separado con la carga de eventos;
  - los modos con y sin interfaz;
  - los umbrales y el código de salida;
  - dónde quedan los resultados;
  - el reset;
  - lo que queda para la fase 2.
- [x] 5.2 README raíz:
  - un paso nuevo del simulador, con el flujo resumido y el enlace al README del servicio;
  - una fila en la tabla de puertos (`simulador`, 8089, solo con el perfil).

## 6. Verificación

- [x] 6.1 `ruff check`, `ruff format --check`, tests unitarios del simulador y
  `openspec validate --specs --strict`.
- [x] 6.2 Desde una copia limpia (worktree), con Docker y el proyecto `ticketera-sim`:
  1. `docker compose up --build --wait` sin el perfil levanta el sistema y no crea el simulador;
  2. cargar 200 eventos con `cargar-eventos`;
  3. una corrida sin interfaz de 60 s con 50 usuarios termina con código 0;
  4. deja los CSV/HTML con el id de corrida;
  5. identity tiene usuarios `sim-<corrida>-*`;
  6. ningún 429 de login;
  7. una corrida con `SIM_MAX_ERRORES=0` y sales detenido termina con código distinto de cero y nombra el
     umbral;
  8. la interfaz web responde solo en `127.0.0.1:18089`;
  9. el simulador sin `SIM_ENTORNO` no arranca;
  10. `down -v` borra el entorno sin tocar los volúmenes `ticketera_*`.
- [x] 6.3 Dar de baja el proyecto de verificación y quitar el worktree.
