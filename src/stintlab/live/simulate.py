"""Simulador de sesión para probar el tablero sin iRacing (corre en Mac).

    python -m stintlab.live.simulate --hours 3 --out recordings

Genera autos con ritmo, consumo y stints distintos, pasa snapshots sintéticos
por el mismo Tracker que usa el agente y graba como si fuera una sesión real.
"""
from __future__ import annotations

import argparse
import random

from .sinks import JsonlSink
from .tracker import Tracker


def simulate(hours: float = 3.0, n_cars: int = 6, seed: int = 7, dt: float = 1.0):
    rng = random.Random(seed)
    cars = []
    for i in range(n_cars):
        cars.append({
            "pace": 96.5 + i * 0.25 + rng.uniform(-0.1, 0.1),
            "stint_laps": rng.choice([26, 27, 28, 29]),
            "stop_s": rng.choice([55, 60, 68]),
            "dist": rng.uniform(0, 0.05),          # fracción de vuelta en pista
            "lap": 0, "laps_in_stint": 0, "pit_left": 0.0,
            "fuel": 88.0, "fpl": 2.95 + rng.uniform(-0.1, 0.1),
            "drivers": [f"Piloto {i}A", f"Piloto {i}B"], "drv": 0,
        })
    drivers = {i: {"name": c["drivers"][0], "team": f"Equipo {i}", "car_class": "GTP", "number": str(10 + i)}
               for i, c in enumerate(cars)}
    tracker = Tracker(team_car_idx=0)
    last_lap_time = [0.0] * n_cars
    lap_start = [0.0] * n_cars
    t, total = 0.0, hours * 3600
    while t < total:
        t += dt
        for i, c in enumerate(cars):
            if c["pit_left"] > 0:
                c["pit_left"] -= dt
                if c["pit_left"] <= 0:
                    c["fuel"] = 88.0
                    c["drv"] = 1 - c["drv"]
                    drivers[i]["name"] = c["drivers"][c["drv"]]
                continue
            c["dist"] += dt / (c["pace"] + rng.gauss(0, 0.15))
            if c["dist"] >= 1:
                c["dist"] -= 1
                c["lap"] += 1
                c["laps_in_stint"] += 1
                c["fuel"] -= c["fpl"]
                last_lap_time[i] = t - lap_start[i]
                lap_start[i] = t
                if c["laps_in_stint"] >= c["stint_laps"]:
                    c["laps_in_stint"] = 0
                    c["pit_left"] = c["stop_s"]
        snap = {
            "SessionTime": t,
            "SessionTimeRemain": total - t,
            "FuelLevel": cars[0]["fuel"],
            "CarIdxLapCompleted": [c["lap"] for c in cars],
            "CarIdxOnPitRoad": [c["pit_left"] > 0 for c in cars],
            "CarIdxLastLapTime": last_lap_time,
            "CarIdxPosition": [0] * n_cars,
            "CarIdxClassPosition": [0] * n_cars,
            "drivers": {k: dict(v) for k, v in drivers.items()},
        }
        yield tracker.update(snap)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--hours", type=float, default=3.0)
    p.add_argument("--cars", type=int, default=6)
    p.add_argument("--out", default="recordings")
    a = p.parse_args()
    sink = JsonlSink(a.out, "simulada")
    for i, ev in enumerate(simulate(a.hours, a.cars)):
        if ev["laps"] or ev["stops"] or i % 30 == 0:
            sink.publish("simulada", ev)
    print(f"Listo: {a.out}/simulada")


if __name__ == "__main__":
    main()
