"""Planificador de stints.

Simula la carrera stint por stint. Sirve para el plan previo (t=0) y para
re-planificar en vivo desde el estado real (`RaceState`).

Reglas de elección de piloto (simples y explicables a propósito):
1. Solo pilotos disponibles durante todo el stint y que no rompan el máximo continuo.
2. Si un piloto tiene "urgencia" (déficit de min_share / tiempo disponible que le
   queda) sobre un umbral, maneja el más urgente. plan_race prueba varios umbrales
   y se queda con el plan que cumple el mínimo con más vueltas.
3. Si no, maneja el más rápido; si empata, sigue el mismo piloto (ahorra el cambio).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .models import CarSpec, Driver, PitModel, Plan, RaceRules, Stint


@dataclass
class RaceState:
    """Estado desde el que se planifica. Todo en 0 = largada."""

    elapsed_s: float = 0.0
    fuel_l: float | None = None          # None = tanque lleno
    laps_done: int = 0
    current_driver: str | None = None
    continuous_s: float = 0.0            # tiempo continuo del piloto actual
    tire_age_stints: int = 0
    driven_s: dict[str, float] = field(default_factory=dict)
    in_pit_now: bool = True              # True = el próximo stint empieza con parada (o largada)


def _laps_to_finish(remaining_s: float, lap_s: float) -> int:
    # La carrera termina en la primera pasada por meta después de que el reloj llega a 0.
    if remaining_s <= 0:
        return 0
    return math.ceil(remaining_s / lap_s)


def _available_left(d: Driver, t_s: float, end_s: float) -> float:
    total = 0.0
    for a, b in d.available:
        lo, hi = max(a * 3600, t_s), min(b * 3600, end_s)
        total += max(0.0, hi - lo)
    return total


def plan_race(
    car: CarSpec,
    drivers: list[Driver],
    rules: RaceRules,
    pit: PitModel,
    state: RaceState | None = None,
    max_stints: int = 500,
) -> Plan:
    """Prueba varios umbrales de urgencia y se queda con el plan que cumple el
    mínimo de manejo con más vueltas (o, si ninguno cumple, el de más vueltas)."""
    best: Plan | None = None
    for thr in (0.5, 0.35, 0.25, 0.15, 0.1, 0.05, 0.0):
        p = _plan_once(car, drivers, rules, pit, state, max_stints, thr)
        ok = not any("mínimo de manejo" in w for w in p.warnings)
        key = (ok, p.total_laps)
        if best is None or key > best_key:
            best, best_key = p, key
    return best


def _plan_once(
    car: CarSpec,
    drivers: list[Driver],
    rules: RaceRules,
    pit: PitModel,
    state: RaceState | None,
    max_stints: int,
    urgency_threshold: float,
) -> Plan:
    if not drivers:
        raise ValueError("Se necesita al menos un piloto")
    st = state or RaceState()
    plan = Plan()

    t = st.elapsed_s
    fuel = car.tank_l if st.fuel_l is None else st.fuel_l
    laps_done = st.laps_done
    last = st.current_driver
    continuous = st.continuous_s
    tire_age = st.tire_age_stints
    driven = dict(st.driven_s)
    first = True
    by_name = {d.name: d for d in drivers}

    for idx in range(max_stints):
        remaining = rules.duration_s - t
        if remaining <= 0:
            break
        night = rules.is_night(t)

        # --- elegir piloto ---
        def stint_len_s(d: Driver) -> tuple[int, float, float]:
            lap = d.lap_s(car.base_lap_s, night)
            fpl = car.fuel_per_lap_l * d.fuel_factor
            laps_fuel = max(1, math.floor(car.tank_l / fpl - car.reserve_laps))
            laps = min(laps_fuel, _laps_to_finish(remaining, lap))
            return laps, lap, fpl

        candidates: list[Driver] = []
        for d in drivers:
            laps, lap, _ = stint_len_s(d)
            dur = laps * lap
            if not d.is_available(t / 3600, (t + dur) / 3600):
                continue
            if rules.max_continuous_s is not None:
                cont = (continuous if d.name == last else 0.0) + dur
                if cont > rules.max_continuous_s + 1e-6:
                    continue
            candidates.append(d)

        if not candidates:
            fallback = by_name.get(last) or drivers[0]
            plan.warnings.append(
                f"Stint {idx + 1} (h {t / 3600:.1f}): ningún piloto cumple disponibilidad/máximo continuo; "
                f"se asigna {fallback.name}."
            )
            candidates = [fallback]

        target = rules.min_share * rules.duration_s
        deficits = {d.name: max(0.0, target - driven.get(d.name, 0.0)) for d in drivers}
        total_def = sum(deficits.values())
        # urgencia = déficit / tiempo disponible que le queda a ese piloto
        urgency = {
            d.name: deficits[d.name] / max(_available_left(d, t, rules.duration_s), 1.0) for d in candidates
        }
        urgent = [d for d in candidates if deficits[d.name] > 0 and urgency[d.name] >= urgency_threshold]
        if target > 0 and (urgent or total_def >= 0.9 * remaining):
            pool = urgent or candidates
            chosen = max(pool, key=lambda d: (urgency[d.name], -d.lap_s(car.base_lap_s, night)))
        else:
            chosen = min(
                candidates,
                key=lambda d: (round(d.lap_s(car.base_lap_s, night), 3), d.name != last),
            )

        if first and not st.in_pit_now and st.current_driver in by_name:
            chosen = by_name[st.current_driver]     # el stint en curso es de quien maneja ahora
        laps, lap, fpl = stint_len_s(chosen)
        if first and not st.in_pit_now:
            laps = max(1, min(laps, math.floor(fuel / fpl - car.reserve_laps)))
        swap = last is not None and chosen.name != last
        new_tires = tire_age >= car.tire_stints

        # gasolina: solo lo necesario para el stint (+reserva), tope = tanque
        need = min(car.tank_l, (laps + car.reserve_laps) * fpl)
        if first and not st.in_pit_now:
            load, pit_s = 0.0, 0.0          # ya está en pista: el stint actual sigue
        elif first and st.elapsed_s == 0 and st.fuel_l is None:
            load, pit_s = 0.0, 0.0          # largada con tanque lleno
        else:
            load = max(0.0, need - fuel)
            pit_s = pit.stop_time(load, new_tires, swap)
            if new_tires:
                tire_age = 0
            # si la parada nos come tiempo, recalculamos vueltas restantes y la carga
            laps = min(laps, max(1, _laps_to_finish(rules.duration_s - t - pit_s, lap)))
            need = min(car.tank_l, (laps + car.reserve_laps) * fpl)
            load = max(0.0, need - fuel)
            pit_s = pit.stop_time(load, new_tires, swap)
        fuel = fuel + load

        start = t + pit_s
        end = start + laps * lap
        plan.stints.append(Stint(idx + 1, chosen.name, start, end, laps, round(load, 2), new_tires and pit_s > 0, round(pit_s, 1)))

        fuel -= laps * fpl
        if fuel < -1e-6:
            plan.warnings.append(f"Stint {idx + 1}: gasolina negativa ({fuel:.2f} l). Revisa consumo/tanque.")
        laps_done += laps
        driven[chosen.name] = driven.get(chosen.name, 0.0) + laps * lap
        continuous = (continuous if chosen.name == last else 0.0) + laps * lap
        last = chosen.name
        tire_age += 1
        t = end
        first = False

    plan.total_laps = laps_done
    if rules.min_share > 0:
        for d in drivers:
            if driven.get(d.name, 0.0) < rules.min_share * rules.duration_s - 1:
                plan.warnings.append(f"{d.name} no llega al mínimo de manejo ({rules.min_share:.0%}).")
    return plan


def plan_table(plan: Plan) -> list[dict]:
    """Plan como filas simples (para pandas / Streamlit / CSV)."""
    return [
        {
            "stint": s.index,
            "piloto": s.driver,
            "inicio_h": round(s.start_s / 3600, 2),
            "fin_h": round(s.end_s / 3600, 2),
            "vueltas": s.laps,
            "carga_l": s.fuel_l,
            "llantas": s.new_tires,
            "parada_s": s.pit_s,
        }
        for s in plan.stints
    ]
