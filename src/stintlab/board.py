"""Lógica del tablero (sin Streamlit, testeable): tabla de rivales y veredictos."""
from __future__ import annotations

from datetime import datetime, timezone

from .core import battle_verdict, car_profile, gap_s


def rivals_table(
    laps: list[dict],
    stops: list[dict],
    team_car_idx: int,
    default_stop_s: float = 60.0,
    window_s: float = 90.0,
    same_class_only: bool = True,
) -> list[dict]:
    """Una fila por rival cercano (±window_s), con su estrategia inferida y el veredicto."""
    if not laps:
        return []
    ours = car_profile(team_car_idx, laps, stops)
    our_class = next((l.get("car_class") for l in reversed(laps) if l["car_idx"] == team_car_idx), None)
    our_stop = ours.typical_stop_s or default_stop_s

    rows = []
    for idx in sorted({l["car_idx"] for l in laps} - {team_car_idx}):
        last = next(l for l in reversed(laps) if l["car_idx"] == idx)
        if same_class_only and our_class and last.get("car_class") != our_class:
            continue
        g = gap_s(team_car_idx, idx, laps)
        if g is None or abs(g) > window_s:
            continue
        p = car_profile(idx, laps, stops)
        row = {
            "car_idx": idx,
            "equipo": last.get("team"),
            "piloto": p.driver,
            "pos_clase": last.get("class_position"),
            "gap_s": g,
            "ritmo_s": p.pace_s,
            "stint_tipico_v": p.typical_stint_laps,
            "v_desde_parada": p.laps_since_stop,
            "v_a_parada": p.laps_to_stop,
            "parada_tipica_s": p.typical_stop_s,
        }
        if None not in (ours.pace_s, p.pace_s, ours.laps_to_stop, p.laps_to_stop):
            v = battle_verdict(
                gap=g,
                our_pace=ours.pace_s,
                their_pace=p.pace_s,
                our_laps_to_stop=ours.laps_to_stop,
                their_laps_to_stop=p.laps_to_stop,
                our_stop_s=our_stop,
                their_stop_s=p.typical_stop_s or our_stop,
            )
            row.update(veredicto=v.action, motivo=v.reason, gap_proyectado_s=v.projected_gap_s)
        else:
            row.update(veredicto="SIN_DATOS", motivo="Falta al menos un stint completo de ambos.", gap_proyectado_s=None)
        rows.append(row)
    rows.sort(key=lambda r: abs(r["gap_s"]))
    return rows


def agent_staleness(
    updated_at: str | None,
    now: datetime | None = None,
    slow_s: float = 15.0,
    down_s: float = 60.0,
) -> tuple[float | None, str]:
    """Hace cuánto llegó el último estado del agente: (segundos, "ok" | "lento" | "caido" | "desconocido")."""
    if not updated_at:
        return None, "desconocido"
    t = datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    age = round(((now or datetime.now(timezone.utc)) - t).total_seconds(), 1)
    return age, "ok" if age < slow_s else "lento" if age < down_s else "caido"


def driven_by_driver(laps: list[dict], car_idx: int) -> dict[str, float]:
    """Segundos manejados por cada piloto del auto (suma de tiempos de vuelta)."""
    out: dict[str, float] = {}
    for l in laps:
        if l["car_idx"] == car_idx and l.get("driver") and l.get("lap_time"):
            out[l["driver"]] = out.get(l["driver"], 0.0) + l["lap_time"]
    return out
