"""Inferencia de estrategia de otros autos y decisiones de pelea.

Solo usa lo que el SDK de iRacing expone para TODOS los autos (vueltas,
tiempos de paso por meta, pit road, piloto al volante). La gasolina de los
rivales no se ve: se infiere de cuántas vueltas hacen entre paradas.

Formatos de entrada (dicts, para no depender de pandas):
  lap:  {"car_idx", "lap", "t_cross", "lap_time", "driver", "pit_lap"}
  stop: {"car_idx", "lap", "t_in", "t_out", "driver_before", "driver_after"}
"""
from __future__ import annotations

from dataclasses import dataclass, field
from statistics import median


@dataclass
class StopInfo:
    lap: int
    duration_s: float
    swap: bool
    likely_tires: bool


@dataclass
class CarProfile:
    car_idx: int
    laps_done: int
    last_stop_lap: int | None
    laps_since_stop: int
    typical_stint_laps: float | None
    laps_to_stop: float | None          # estimado; None si no hay historia
    pace_s: float | None                # mediana de vueltas limpias recientes
    driver: str | None
    driver_pace: dict[str, float] = field(default_factory=dict)
    stops: list[StopInfo] = field(default_factory=list)
    typical_stop_s: float | None = None


def _clean(laps: list[dict], outlier_pct: float = 1.07) -> list[dict]:
    """Quita vueltas de pits, la primera vuelta y outliers (tráfico, incidentes)."""
    base = [l for l in laps if not l.get("pit_lap") and l["lap"] > 1 and l.get("lap_time", 0) > 0]
    if not base:
        return []
    m = median(l["lap_time"] for l in base)
    return [l for l in base if l["lap_time"] <= m * outlier_pct]


def car_profile(
    car_idx: int,
    laps: list[dict],
    stops: list[dict],
    recent_n: int = 8,
    tire_stop_threshold_s: float | None = None,
) -> CarProfile:
    my_laps = sorted((l for l in laps if l["car_idx"] == car_idx), key=lambda l: l["lap"])
    my_stops = sorted((s for s in stops if s["car_idx"] == car_idx), key=lambda s: s["lap"])
    laps_done = my_laps[-1]["lap"] if my_laps else 0

    stop_infos: list[StopInfo] = []
    durations = [s["t_out"] - s["t_in"] for s in my_stops if s.get("t_out") is not None]
    thr = tire_stop_threshold_s
    if thr is None and durations:
        thr = median(durations) * 1.15   # paradas claramente más largas que la típica
    for s in my_stops:
        if s.get("t_out") is None:
            continue
        dur = s["t_out"] - s["t_in"]
        stop_infos.append(
            StopInfo(
                lap=s["lap"],
                duration_s=round(dur, 1),
                swap=bool(s.get("driver_before")) and s.get("driver_before") != s.get("driver_after"),
                likely_tires=thr is not None and dur > thr,
            )
        )

    # largos de stint completos: entre paradas consecutivas (el primero desde la largada)
    stint_lengths: list[int] = []
    prev = 0
    for s in stop_infos:
        if s.lap - prev >= 3:          # ignora paradas de emergencia muy seguidas
            stint_lengths.append(s.lap - prev)
        prev = s.lap
    typical = float(median(stint_lengths)) if stint_lengths else None

    last_stop = stop_infos[-1].lap if stop_infos else None
    since = laps_done - (last_stop or 0)
    to_stop = max(0.0, typical - since) if typical is not None else None

    clean = _clean(my_laps)
    recent = clean[-recent_n:]
    pace = median(l["lap_time"] for l in recent) if recent else None
    by_driver: dict[str, list[float]] = {}
    for l in clean:
        if l.get("driver"):
            by_driver.setdefault(l["driver"], []).append(l["lap_time"])
    driver_pace = {d: round(median(v), 3) for d, v in by_driver.items()}

    return CarProfile(
        car_idx=car_idx,
        laps_done=laps_done,
        last_stop_lap=last_stop,
        laps_since_stop=since,
        typical_stint_laps=typical,
        laps_to_stop=to_stop,
        pace_s=round(pace, 3) if pace else None,
        driver=my_laps[-1].get("driver") if my_laps else None,
        driver_pace=driver_pace,
        stops=stop_infos,
        typical_stop_s=round(median(durations), 1) if durations else None,
    )


def gap_s(us: int, them: int, laps: list[dict]) -> float | None:
    """Gap en pista. > 0 = el rival va adelante.

    Compara los pasos por meta de la última vuelta que ambos completaron y
    suma vueltas de diferencia (aprox. con el último tiempo de vuelta).
    """
    t_us = {l["lap"]: l["t_cross"] for l in laps if l["car_idx"] == us}
    t_them = {l["lap"]: l["t_cross"] for l in laps if l["car_idx"] == them}
    common = set(t_us) & set(t_them)
    if not common:
        return None
    n = max(common)
    return round(t_us[n] - t_them[n], 3)


@dataclass
class Verdict:
    action: str          # ATACAR | NO_PELEAR | CONSERVAR | DEFENDER | NO_DEFENDER | PELEAR_SI_LIMPIO
    reason: str
    projected_gap_s: float      # > 0 = rival adelante después del ciclo de paradas
    horizon_laps: int


def battle_verdict(
    gap: float,
    our_pace: float,
    their_pace: float,
    our_laps_to_stop: float,
    their_laps_to_stop: float,
    our_stop_s: float,
    their_stop_s: float,
    fight_cost_s_per_lap: float = 0.4,
    margin_s: float = 1.5,
) -> Verdict:
    """¿Vale la pena pelear?

    gap > 0: el rival va adelante por `gap` segundos. gap < 0: viene atrás.
    Proyecta el gap hasta que ambos hayan hecho su próxima parada.
    """
    horizon = int(max(our_laps_to_stop, their_laps_to_stop)) + 1
    first = int(min(our_laps_to_stop, their_laps_to_stop))
    gain = their_pace - our_pace                     # s/vuelta que ganamos (>0 = somos más rápidos)
    pit_delta = our_stop_s - their_stop_s

    # Sin pelear: mientras el de adelante siga en pista, el de atrás no puede bajar de ~0.5 s.
    # El ritmo solo "cuenta" libre después de la primera parada del par.
    if gap >= 0:
        g1 = max(0.5, gap - gain * first)
    else:
        g1 = gap - gain * first   # rival atrás: asumimos que pasa si es más rápido (conservador)
    projected = g1 - gain * (horizon - first) + pit_delta
    if_pass = gap - gain * horizon + pit_delta     # si lo pasas en pista (rival adelante)

    if gap >= 0:   # rival adelante
        if projected <= -margin_s:
            return Verdict("NO_PELEAR", "El ciclo de paradas te lo deja adelante: no arriesgues ni gastes llantas.", round(projected, 1), horizon)
        if gain > 0:
            laps_to_catch = max(0.0, gap - 0.5) / gain
            if laps_to_catch < their_laps_to_stop and if_pass + fight_cost_s_per_lap * 3 <= -margin_s:
                return Verdict("ATACAR", f"Lo alcanzas en ~{laps_to_catch:.0f} v, antes de su parada, y pasarlo cambia el resultado del ciclo.", round(if_pass, 1), horizon)
            return Verdict("PELEAR_SI_LIMPIO", "Ritmo a favor pero justo: pasa solo si es limpio.", round(projected, 1), horizon)
        return Verdict("CONSERVAR", "Es igual o más rápido y el ciclo no te ayuda: maneja tu ritmo.", round(projected, 1), horizon)

    # rival atrás
    if projected < -margin_s:
        return Verdict("DEFENDER", "Tras las paradas sigues delante: defiende sin riesgos innecesarios.", round(projected, 1), horizon)
    return Verdict("NO_DEFENDER", "Te pasa con el ciclo de paradas o por ritmo: no pierdas tiempo defendiendo, prioriza tu ritmo.", round(projected, 1), horizon)
