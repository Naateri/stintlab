"""Convierte lecturas del SDK (snapshots) en eventos: vueltas y paradas.

Es lógica pura: no importa pyirsdk, así se puede testear en Mac.
Un snapshot es un dict con:
  SessionTime, SessionTimeRemain, PlayerCarIdx (o team_car_idx), FuelLevel,
  CarIdxLapCompleted, CarIdxOnPitRoad, CarIdxLastLapTime,
  CarIdxPosition, CarIdxClassPosition   (listas indexadas por car_idx)
  drivers: {car_idx: {"name", "team", "car_class", "number"}}
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class _CarState:
    lap_completed: int = -1
    on_pit: bool = False
    pit_this_lap: bool = False
    open_stop: dict | None = None


@dataclass
class Tracker:
    team_car_idx: int
    cars: dict[int, _CarState] = field(default_factory=dict)
    last_fuel_at_line: float | None = None
    fuel_per_lap_samples: list[float] = field(default_factory=list)

    def update(self, snap: dict) -> dict:
        """Procesa un snapshot. Devuelve {"laps": [...], "stops": [...], "team": {...}}."""
        t = float(snap["SessionTime"])
        drivers = snap.get("drivers", {})
        laps_out: list[dict] = []
        stops_out: list[dict] = []

        for car_idx, info in drivers.items():
            car_idx = int(car_idx)
            lc = snap["CarIdxLapCompleted"][car_idx]
            on_pit = bool(snap["CarIdxOnPitRoad"][car_idx])
            if lc is None or lc < 0:
                continue
            cs = self.cars.setdefault(car_idx, _CarState(lap_completed=lc, on_pit=on_pit))
            name = info.get("name")

            # entrada / salida de pit road
            if on_pit and not cs.on_pit:
                cs.open_stop = {"car_idx": car_idx, "lap": lc, "t_in": t, "driver_before": name}
                cs.pit_this_lap = True
            elif not on_pit and cs.on_pit and cs.open_stop:
                stop = {**cs.open_stop, "t_out": t, "driver_after": name}
                stops_out.append(stop)
                cs.open_stop = None
            if on_pit:
                cs.pit_this_lap = True
            cs.on_pit = on_pit

            # vuelta completada
            if lc > cs.lap_completed:
                lap_row = {
                    "car_idx": car_idx,
                    "lap": lc,
                    "t_cross": t,
                    "lap_time": float(snap["CarIdxLastLapTime"][car_idx] or 0.0),
                    "driver": name,
                    "team": info.get("team"),
                    "car_class": info.get("car_class"),
                    "position": snap.get("CarIdxPosition", [None] * (car_idx + 1))[car_idx],
                    "class_position": snap.get("CarIdxClassPosition", [None] * (car_idx + 1))[car_idx],
                    "pit_lap": cs.pit_this_lap,
                }
                laps_out.append(lap_row)
                if car_idx == self.team_car_idx:
                    self._fuel_sample(snap.get("FuelLevel"), cs.pit_this_lap)
                cs.pit_this_lap = on_pit
                cs.lap_completed = lc

        team = self.team_state(snap)
        return {"laps": laps_out, "stops": stops_out, "team": team}

    def _fuel_sample(self, fuel: float | None, pit_lap: bool) -> None:
        if fuel is None:
            return
        if self.last_fuel_at_line is not None and not pit_lap:
            used = self.last_fuel_at_line - fuel
            if 0 < used < 50:   # descarta lecturas absurdas
                self.fuel_per_lap_samples.append(round(used, 3))
        self.last_fuel_at_line = fuel

    def fuel_per_lap(self, last_n: int = 5) -> float | None:
        s = self.fuel_per_lap_samples[-last_n:]
        return round(sum(s) / len(s), 3) if s else None

    def team_state(self, snap: dict) -> dict:
        fpl = self.fuel_per_lap()
        fuel = snap.get("FuelLevel")
        laps_left = round(fuel / fpl, 1) if fuel is not None and fpl else None
        idx = self.team_car_idx
        return {
            "session_time": snap["SessionTime"],
            "time_remain": snap.get("SessionTimeRemain"),
            "car_idx": idx,
            "lap": snap["CarIdxLapCompleted"][idx],
            "on_pit": bool(snap["CarIdxOnPitRoad"][idx]),
            "driver": snap.get("drivers", {}).get(idx, {}).get("name"),
            "fuel_l": fuel,
            "fuel_per_lap": fpl,
            "laps_of_fuel": laps_left,
        }
