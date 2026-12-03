"""Plantilla: competencia por las butacas de un evento. Copiar y adaptar, no importar.

SIM_IDENTITY_API=http://localhost:8001 SIM_SALES_API=http://localhost:8003 SIM_EVENTO=<id> \
  locust -f locustfile.py --headless -u 20 -r 0.4 -t 3m --stop-timeout 15 --csv salida --html salida.html
"""

import logging
import os
import random
import time
import uuid
from collections import Counter

from locust import HttpUser, between, events, task
from locust.exception import StopUser

log = logging.getLogger("sim")

# Sin valores por defecto: una corrida nunca apunta por accidente al entorno de trabajo.
IDENTITY = os.environ["SIM_IDENTITY_API"].rstrip("/")
SALES = os.environ["SIM_SALES_API"].rstrip("/")
EVENTO = os.environ["SIM_EVENTO"]
CORRIDA = os.environ.get("SIM_CORRIDA") or uuid.uuid4().hex[:8]
P95_MS = float(os.environ.get("SIM_P95_MS", "1000"))
MAX_ERRORES = float(os.environ.get("SIM_MAX_ERRORES", "0.01"))
# Vencimiento de una reserva en sales (RESERVA_TTL_MINUTOS): antes, la butaca no se puede volver a reservar.
TTL_RESERVA_S = float(os.environ.get("SIM_TTL_RESERVA_S", "600"))

# Rechazos de negocio: son el resultado correcto cuando dos usuarios compiten.
CONFLICTOS = {"SEATS_NOT_AVAILABLE", "INSUFFICIENT_CAPACITY"}

reservas: dict[str, float] = {}  # butaca -> momento de su última reserva
dobles: list[str] = []  # butacas reservadas otra vez antes de vencer
butacas: Counter = Counter()  # (evento, butaca) -> entradas válidas emitidas
sin_verificar: list[str] = []  # usuarios cuyas entradas no se pudieron consultar


class Cliente(HttpUser):
    host = SALES
    wait_time = between(1, 3)

    def on_start(self):
        self.token = None
        # example.com es un dominio reservado: nunca se le escribe a una persona real.
        self.email = f"sim-{CORRIDA}-{uuid.uuid4().hex[:8]}@example.com"
        password = uuid.uuid4().hex
        with self.client.post(
            f"{IDENTITY}/api/v1/auth/register",
            json={"email": self.email, "nombre": f"Sim {CORRIDA}", "password": password},
            name="identity registro",
            catch_response=True,
        ) as r:
            if r.status_code != 201:
                r.failure(f"registro: {r.status_code}")
                raise StopUser()
        with self.client.post(
            f"{IDENTITY}/api/v1/auth/login",
            json={"email": self.email, "password": password},
            name="identity login",
            catch_response=True,
        ) as r:
            if r.status_code != 200:
                r.failure(f"login: {r.status_code}")  # 429: la tasa de arranque supera el límite
                raise StopUser()
            self.token = r.json()["access_token"]

    @property
    def auth(self):
        return {"Authorization": f"Bearer {self.token}"}

    @task
    def reservar(self):
        with self.client.get(
            f"/api/v1/events/{EVENTO}/availability", name="sales disponibilidad", catch_response=True
        ) as r:
            if r.status_code != 200:
                r.failure(f"disponibilidad: {r.status_code}")
                return
            libres = [
                (s["sector_evento_id"], a["asiento_evento_id"])
                for s in r.json()["sectores"]
                for a in s["asientos"] or []
                if a["estado"] == "DISPONIBLE"
            ]
        if not libres:
            return
        # Todos eligen entre las primeras: más competencia que con un sorteo entre todas.
        sector, asiento = random.choice(libres[:3])
        with self.client.post(
            "/api/v1/reservations",
            json={"evento_id": EVENTO, "items": [{"sector_evento_id": sector, "asiento_evento_id": asiento}]},
            headers={**self.auth, "Idempotency-Key": str(uuid.uuid4())},
            name="sales reservar",
            catch_response=True,
        ) as r:
            if r.status_code == 409 and r.json().get("code") in CONFLICTOS:
                r.request_meta["name"] = "sales reservar [409 esperado]"
                r.success()
            elif r.status_code != 201:
                r.failure(f"reserva: {r.status_code}")
            else:
                ahora = time.monotonic()
                if asiento in reservas and ahora - reservas[asiento] < TTL_RESERVA_S - 10:
                    dobles.append(asiento)
                reservas[asiento] = ahora

    def on_stop(self):
        if self.token is None:
            return
        with self.client.get(
            "/api/v1/tickets", headers=self.auth, name="sales mis entradas (verificación)", catch_response=True
        ) as r:
            if r.status_code != 200:
                r.failure(f"entradas: {r.status_code}")
                sin_verificar.append(self.email)
                return
            for t in r.json():
                if t["estado"] == "VALIDO" and t["asiento_evento_id"]:
                    butacas[t["evento_id"], t["asiento_evento_id"]] += 1


@events.test_start.add_listener
def empezar(environment, **_):
    reservas.clear()
    dobles.clear()
    butacas.clear()
    sin_verificar.clear()
    log.info("corrida %s", CORRIDA)


@events.quitting.add_listener
def verificar(environment, **_):
    total = environment.stats.total
    p95 = total.get_response_time_percentile(0.95) or 0
    problemas = [f"butaca {b} reservada otra vez antes de vencer" for b in sorted(set(dobles))]
    problemas += [f"butaca {b} vendida {n} veces" for b, n in butacas.items() if n > 1]
    if sin_verificar:
        problemas.append(f"{len(sin_verificar)} usuarios sin verificar")
    if not reservas:
        problemas.append("ninguna reserva: la sobreventa no quedó probada")
    if not total.num_requests:
        problemas.append("ningún request")
    if total.fail_ratio > MAX_ERRORES:
        problemas.append(f"errores {total.fail_ratio:.2%} > {MAX_ERRORES:.2%}")
    if p95 > P95_MS:
        problemas.append(f"p95 {p95:.0f} ms > {P95_MS:.0f} ms")
    for p in problemas:
        log.error("NO CUMPLE: %s", p)
    if not problemas:
        log.info("CUMPLE: %s butacas reservadas, %s entradas, p95 %.0f ms", len(reservas), sum(butacas.values()), p95)
    environment.process_exit_code = 1 if problemas else 0
