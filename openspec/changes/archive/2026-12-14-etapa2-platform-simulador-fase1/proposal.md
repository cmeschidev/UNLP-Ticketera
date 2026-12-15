# Proposal

## Why

Para el entregable del stress test hay que generar mucha actividad real y repetible contra tiketeAR, y hoy
solo se puede hacer a mano, de a una operación. La spec `.scratch/simulador-stress/spec.md` divide el
simulador en dos fases. Esta es la fase 1: cubre la navegación del catálogo y el alta de usuarios, que ya
tienen APIs públicas. Ya no la bloquea el límite de login, que desde
`etapa2-identity-limite-login-configurable` se configura.

## What Changes

- Nuevo servicio `services/simulador`, miembro del workspace de uv, con Locust y su contenedor. Los
  escenarios son código Python versionado y solo usan las APIs públicas.
- Dos tipos de usuario simulado:
  - **visitante** (anónimo): portada del catálogo (`GET /api/v1/events`), páginas siguientes, búsqueda por
    texto y detalle de un evento, que es la disponibilidad pública de sales
    (`GET /api/v1/events/{id}/availability`);
  - **cliente nuevo**: se registra en identity con un email de la corrida (`sim-<corrida>-<n>@example.com`),
    inicia sesión, navega igual que el visitante y consulta sus entradas. Si el token vence, vuelve a iniciar
    sesión.
- Los términos de búsqueda salen del dataset `ticketera-eventos-ar` (artistas, lugares y ciudades), y una
  parte son textos sin resultados.
- Identificador de corrida (`SIM_CORRIDA`, o uno generado) en todo lo que se crea.
- Al terminar, la corrida verifica dos umbrales configurables: p95 de latencia y tasa de errores. Si no se
  cumplen, el proceso termina con código distinto de cero.
- Entorno separado: el simulador es un servicio del compose bajo el perfil `simulador`. Corre en otro
  proyecto (`-p ticketera-sim`) con un archivo de entorno de ejemplo (`simulador.env.example`) que:
  - corre los puertos;
  - sube el límite de login por IP;
  - deja la interfaz web de Locust en `127.0.0.1`.
  Los eventos se cargan antes, con `cargar-eventos` en ese mismo proyecto.
- Modo con interfaz web (por defecto) y modo sin interfaz con parámetros fijos, para corridas
  reproducibles.
- Documentación: README del servicio y paso nuevo en el README raíz.
- **Fuera de esta fase**:
  - compras, pagos y competencia por butacas (fase 2);
  - comparación con y sin caché (después de la caché de catalog);
  - estado para el dashboard (espera su contrato genérico).

## Capabilities

### New Capabilities
- `platform/load-simulator`: el simulador de carga, que cubre:
  - los escenarios por APIs públicas;
  - el identificador de corrida;
  - los umbrales y el código de salida;
  - el modo sin interfaz;
  - el entorno separado en el que corre.

### Modified Capabilities
(ninguna: el perfil nuevo del compose se describe en la capacidad nueva, y `local-deployment` no cambia
su comportamiento por defecto)

## Impact

- **Etapa:** II. Cubre la parte de simulación del entregable "stress test" de `docs/requerimientos.pdf`. El
  informe con escenarios y resultados se completa con la fase 2 y la comparación de caché.
- **Código:**
  - `services/simulador/` (nuevo): `pyproject.toml`, Dockerfile, locustfile, módulo de escenarios y tests;
  - `docker-compose.yml`: servicio `simulador` con perfil y puerto `SIMULADOR_PORT`;
  - `simulador.env.example`, `.env.example`, `README.md`.
- **Dependencias:**
  - `locust` en el workspace (actualiza `uv.lock`);
  - el simulador usa `ticketera-eventos-ar` para leer los términos de búsqueda.
- **Ramas:** `feature/platform/etapa2-platform-simulador-fase1` → `service/platform`. Requiere que el PR
  #244 (límite de login configurable) llegue a `dev` y que `service/platform` se sincronice con `dev`
  antes de implementar, porque el compose necesita `LOGIN_INTENTOS_POR_IP`.
- **Servicios:** ninguno cambia. El simulador no escribe en sus bases y no corre contra el entorno de
  trabajo.
- **Rollback:**
  - revertir el commit: se van el servicio, el perfil y el archivo de entorno;
  - los datos de una corrida viven en el proyecto `ticketera-sim` y se borran con
    `docker compose -p ticketera-sim down -v`.
