"""Modelos de datos del motor de estrategia. Python puro, sin dependencias."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class PitModel:
    """Tiempos de una parada en segundos.

    `lane_loss_s` es el tiempo perdido por entrar y salir del pit lane
    (comparado con una vuelta normal), sin contar trabajo en la caja.
    """

    lane_loss_s: float = 30.0
    fuel_rate_l_per_s: float = 2.5        # litros por segundo al repostar
    tires_s: float = 25.0                 # cambio de 4 llantas
    driver_swap_s: float = 25.0           # cambio de piloto
    work_in_parallel: bool = True         # si gasolina/llantas/cambio ocurren en paralelo

    def stop_time(self, fuel_l: float, tires: bool, swap: bool) -> float:
        parts = [fuel_l / self.fuel_rate_l_per_s if fuel_l > 0 else 0.0]
        if tires:
            parts.append(self.tires_s)
        if swap:
            parts.append(self.driver_swap_s)
        work = max(parts) if self.work_in_parallel else sum(parts)
        return self.lane_loss_s + work


@dataclass(frozen=True)
class CarSpec:
    tank_l: float                 # capacidad usable del tanque (o energía, misma lógica)
    fuel_per_lap_l: float         # consumo base por vuelta
    base_lap_s: float             # vuelta base de referencia (piloto con pace_delta 0)
    tire_stints: int = 2          # stints que aguanta un juego de llantas
    reserve_laps: float = 0.5     # margen de seguridad en vueltas de gasolina


@dataclass(frozen=True)
class Driver:
    name: str
    pace_delta_s: float = 0.0           # + = más lento que base_lap_s
    night_pace_delta_s: float | None = None
    fuel_factor: float = 1.0            # 1.05 = gasta 5% más
    # ventanas en horas desde la largada, p. ej. [(0, 6), (12, 18)]
    available: tuple[tuple[float, float], ...] = ((0.0, 1e9),)

    def is_available(self, start_h: float, end_h: float) -> bool:
        return any(a <= start_h and end_h <= b for a, b in self.available)

    def lap_s(self, base: float, night: bool) -> float:
        if night and self.night_pace_delta_s is not None:
            return base + self.night_pace_delta_s
        return base + self.pace_delta_s


@dataclass(frozen=True)
class RaceRules:
    duration_s: float = 24 * 3600
    max_continuous_s: float | None = None   # máximo manejo continuo por piloto
    min_share: float = 0.0                  # fracción mínima del tiempo total por piloto (0.15 = 15%)
    # franja nocturna en horas desde la largada (para night_pace_delta_s)
    night_window_h: tuple[float, float] | None = None

    def is_night(self, t_s: float) -> bool:
        if not self.night_window_h:
            return False
        a, b = self.night_window_h
        return a <= t_s / 3600 < b


@dataclass
class Stint:
    index: int
    driver: str
    start_s: float
    end_s: float
    laps: int
    fuel_l: float           # gasolina a cargar ANTES de este stint (0 en el primero si sale lleno)
    new_tires: bool
    pit_s: float            # tiempo de la parada previa (0 en el primero)


@dataclass
class Plan:
    stints: list[Stint] = field(default_factory=list)
    total_laps: int = 0
    warnings: list[str] = field(default_factory=list)

    def driver_time(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for s in self.stints:
            out[s.driver] = out.get(s.driver, 0.0) + (s.end_s - s.start_s)
        return out
