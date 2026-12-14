#!/bin/sh
# Arranca Locust con el locustfile del simulador.
# - Exige SIM_ENTORNO=simulador, que solo define simulador.env: protege el entorno de trabajo.
# - Fija SIM_CORRIDA si no viene, para que los emails y los archivos de resultados compartan el id.
# - Sin interfaz (LOCUST_HEADLESS=true), guarda los CSV y el HTML en /resultados/<corrida>.
set -eu

if [ "${SIM_ENTORNO:-}" != "simulador" ]; then
    cat >&2 <<'MSG'
simulador: no arranca fuera de su entorno separado (falta SIM_ENTORNO=simulador).
Levantalo en su propio proyecto de compose, con su archivo de entorno:
  cp simulador.env.example simulador.env
  docker compose -p ticketera-sim --env-file simulador.env --profile simulador up --build simulador
Ver services/simulador/README.md.
MSG
    exit 3
fi

if [ -z "${SIM_CORRIDA:-}" ]; then
    SIM_CORRIDA=$(python -c 'import uuid; print(uuid.uuid4().hex[:8])')
fi
export SIM_CORRIDA

set -- locust -f /app/services/simulador/simulador/locustfile.py "$@"
case "${LOCUST_HEADLESS:-false}" in
    true | True | TRUE | 1 | yes)
        mkdir -p /resultados
        set -- "$@" --csv "/resultados/${SIM_CORRIDA}" --html "/resultados/${SIM_CORRIDA}.html"
        ;;
esac

echo "simulador: corrida ${SIM_CORRIDA}" >&2
exec "$@"
