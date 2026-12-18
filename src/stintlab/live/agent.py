"""Agente en vivo. Corre en la PC Windows con iRacing (piloto o crew conectado).

    python -m stintlab.live.agent --car-number 48 --hz 4
    python -m stintlab.live.agent --car-number 48 --no-supabase   # solo graba local

Lee el SDK con pyirsdk, arma snapshots, los pasa por el Tracker y publica
vueltas, paradas y el estado del equipo.
"""
from __future__ import annotations

import argparse
import logging
import time

from .sinks import JsonlSink, SupabaseSink, load_env_file
from .tracker import Tracker

log = logging.getLogger("stintlab.agent")

CARIDX_VARS = [
    "CarIdxLapCompleted",
    "CarIdxOnPitRoad",
    "CarIdxLastLapTime",
    "CarIdxPosition",
    "CarIdxClassPosition",
]


def read_drivers(ir) -> dict[int, dict]:
    info = ir["DriverInfo"] or {}
    out = {}
    for d in info.get("Drivers", []):
        if d.get("CarIsPaceCar") or d.get("IsSpectator"):
            continue
        out[int(d["CarIdx"])] = {
            "name": d.get("UserName"),
            "team": d.get("TeamName"),
            "car_class": d.get("CarClassShortName"),
            "number": str(d.get("CarNumber")),
        }
    return out


def find_team_car(ir, drivers: dict[int, dict], car_number: str | None) -> int:
    if car_number is not None:
        for idx, d in drivers.items():
            if d["number"] == str(car_number):
                return idx
        raise SystemExit(f"No encontré el auto #{car_number} en la sesión")
    info = ir["DriverInfo"] or {}
    return int(info.get("DriverCarIdx", ir["PlayerCarIdx"]))


def build_snapshot(ir, drivers: dict[int, dict]) -> dict:
    snap = {v: list(ir[v]) for v in CARIDX_VARS}
    snap.update(
        SessionTime=ir["SessionTime"],
        SessionTimeRemain=ir["SessionTimeRemain"],
        FuelLevel=ir["FuelLevel"],
        drivers=drivers,
    )
    return snap


def run(car_number: str | None, hz: float, use_supabase: bool, out_dir: str) -> None:
    import irsdk  # pyirsdk: solo Windows con iRacing abierto

    ir = irsdk.IRSDK()
    sinks: list = []   # _loop la llena en cada sesión; aquí la cerramos al salir
    try:
        _loop(ir, car_number, hz, use_supabase, out_dir, sinks)
    finally:
        log.info("Cerrando: subiendo lo que quede en cola...")
        _close(sinks)


def _close(sinks) -> None:
    for s in sinks:
        if hasattr(s, "close"):
            s.close()


def _loop(ir, car_number, hz, use_supabase, out_dir, sinks: list) -> None:
    tracker: Tracker | None = None
    last_info_update = -1
    drivers: dict[int, dict] = {}
    session_id = None

    while True:
        if not (ir.is_initialized and ir.is_connected):
            ir.startup()
            if not ir.is_connected:
                log.info("Esperando a iRacing...")
                time.sleep(2)
                continue
        ir.freeze_var_buffer_latest()

        if ir.session_info_update != last_info_update:   # cambio de piloto, autos nuevos, etc.
            drivers = read_drivers(ir)
            last_info_update = ir.session_info_update
            sid = str((ir["WeekendInfo"] or {}).get("SubSessionID", "local"))
            if sid != session_id:
                _close(sinks)
                sinks.clear()
                session_id = sid
                tracker = Tracker(team_car_idx=find_team_car(ir, drivers, car_number))
                sinks.append(JsonlSink(out_dir, session_id))
                if use_supabase:
                    sinks.append(SupabaseSink())
                log.info("Sesión %s, auto del equipo idx=%s", session_id, tracker.team_car_idx)

        events = tracker.update(build_snapshot(ir, drivers))
        for s in sinks:
            s.publish(session_id, events)
        ir.unfreeze_var_buffer_latest()
        time.sleep(1 / hz)


def main() -> None:
    p = argparse.ArgumentParser(description="Agente en vivo de StintLab")
    p.add_argument("--car-number", default=None, help="Número del auto del equipo")
    p.add_argument("--hz", type=float, default=4.0, help="Lecturas por segundo")
    p.add_argument("--no-supabase", action="store_true", help="Solo grabar en disco")
    p.add_argument("--out", default="recordings", help="Carpeta de grabaciones locales")
    a = p.parse_args()
    load_env_file()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run(a.car_number, a.hz, not a.no_supabase, a.out)


if __name__ == "__main__":
    main()
