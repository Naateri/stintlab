"""Tablero de StintLab.

    streamlit run app/dashboard.py                    # estratega (completo)
    abrir con ?compact=1 en la URL                    # ventana chica para el piloto

Fuente de datos:
  - Supabase: SUPABASE_URL + SUPABASE_ANON_KEY (solo lectura) en .streamlit/secrets.toml o env.
  - Local:    elige una carpeta de recordings/ (útil para probar con sesiones grabadas).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pandas as pd
import streamlit as st

from stintlab.board import agent_staleness, driven_by_driver, rivals_table
from stintlab.core import RaceState, plan_race, plan_table
from stintlab.io import load_scenario

st.set_page_config(page_title="StintLab", layout="wide")
compact = st.query_params.get("compact") == "1"

COLORS = {
    "ATACAR": "🟢", "NO_PELEAR": "🔵", "CONSERVAR": "🟡", "PELEAR_SI_LIMPIO": "🟠",
    "DEFENDER": "🟢", "NO_DEFENDER": "🔴", "SIN_DATOS": "⚪",
}


def _secret(name: str) -> str | None:
    try:
        return st.secrets.get(name) or os.environ.get(name)
    except Exception:
        return os.environ.get(name)


@st.cache_resource
def _client():
    from supabase import create_client
    return create_client(_secret("SUPABASE_URL"), _secret("SUPABASE_ANON_KEY"))


def _fetch_all(table: str, session_id: str) -> list[dict]:
    rows, start, size = [], 0, 1000
    while True:
        res = _client().table(table).select("*").eq("session_id", session_id).range(start, start + size - 1).execute()
        rows += res.data
        if len(res.data) < size:
            return rows
        start += size


def load_supabase(session_id: str):
    team = _client().table("team_state").select("*").eq("session_id", session_id).execute().data
    return _fetch_all("laps", session_id), _fetch_all("stops", session_id), (team[0] if team else None)


def load_local(folder: Path):
    def read(name):
        f = folder / f"{name}.jsonl"
        return [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []
    team = read("team")
    return read("laps"), read("stops"), (team[-1] if team else None)


# ---------- fuente ----------
with st.sidebar:
    st.header("StintLab")
    source = st.radio("Fuente", ["Supabase", "Grabación local"], index=0 if _secret("SUPABASE_URL") else 1)
    if source == "Supabase":
        session_id = st.text_input("Session ID (SubSessionID)", value=st.query_params.get("session", ""))
    else:
        root = Path(st.text_input("Carpeta recordings", value="recordings"))
        sessions = sorted(p.name for p in root.glob("*") if p.is_dir()) if root.exists() else []
        session_id = st.selectbox("Sesión", sessions) if sessions else None
    auto = st.toggle("Auto-refrescar", value=not os.environ.get("STINTLAB_NO_REFRESH"))
    refresh = st.slider("Refrescar cada (s)", 3, 30, 5)
    scenario_path = st.text_input("Escenario (plan)", value="examples/daytona_gtp_example.json")

if not session_id:
    st.info("Elige una sesión para empezar.")
    st.stop()

laps, stops, team = load_supabase(session_id) if source == "Supabase" else load_local(root / session_id)
if not team:
    st.warning("Todavía no hay estado del equipo. ¿Está corriendo el agente?")
    st.stop()

age_s, agent_status = agent_staleness(team.get("updated_at")) if source == "Supabase" else (None, "desconocido")
if agent_status == "caido":
    st.error(f"⚠️ El agente no manda datos hace {age_s / 60:.1f} min. Revisar la PC con iRacing o activar el respaldo.")
elif agent_status == "lento":
    st.warning(f"El agente no manda datos hace {age_s:.0f} s (¿internet lento?).")

rivals = rivals_table(laps, stops, team["car_idx"])
time_left_h = (team.get("time_remain") or 0) / 3600

def _tick():
    if auto:
        time.sleep(refresh)
        st.rerun()
    st.stop()


# ---------- modo compacto (piloto) ----------
if compact:
    c1, c2, c3 = st.columns(3)
    c1.metric("Vueltas de gasolina", team.get("laps_of_fuel") or "—")
    c2.metric("Consumo/v", team.get("fuel_per_lap") or "—")
    c3.metric("Restan", f"{time_left_h:.1f} h")
    for r in rivals[:2]:
        lado = "adelante" if r["gap_s"] > 0 else "atrás"
        st.markdown(f"### {COLORS.get(r['veredicto'], '')} {r['veredicto'].replace('_', ' ')} · {r["equipo"]} {abs(r['gap_s']):.1f}s {lado}")
    _tick()

# ---------- modo estratega ----------
st.subheader(f"Auto del equipo · piloto: {team.get('driver')} · vuelta {team.get('lap')}")
c = st.columns(5)
c[0].metric("Gasolina (l)", f"{team.get('fuel_l') or 0:.1f}")
c[1].metric("Consumo/v (medido)", team.get("fuel_per_lap") or "—")
c[2].metric("Vueltas de gasolina", team.get("laps_of_fuel") or "—")
c[3].metric("En pits", "Sí" if team.get("on_pit") else "No")
c[4].metric("Tiempo restante", f"{time_left_h:.2f} h")

st.markdown("#### Rivales cercanos (misma clase)")
if rivals:
    df = pd.DataFrame(rivals)
    df.insert(0, "", df["veredicto"].map(COLORS))
    st.dataframe(df, hide_index=True, width="stretch")
else:
    st.caption("Sin rivales en ventana o sin datos todavía.")

st.markdown("#### Re-plan desde el estado actual")
try:
    car, drivers, rules, pit = load_scenario(scenario_path)
    if team.get("fuel_per_lap"):
        car = type(car)(**{**car.__dict__, "fuel_per_lap_l": team["fuel_per_lap"]})
    state = RaceState(
        elapsed_s=rules.duration_s - (team.get("time_remain") or rules.duration_s),
        fuel_l=team.get("fuel_l"),
        laps_done=team.get("lap") or 0,
        current_driver=team.get("driver"),
        in_pit_now=bool(team.get("on_pit")),
        driven_s=driven_by_driver(laps, team["car_idx"]),
    )
    plan = plan_race(car, drivers, rules, pit, state)
    st.dataframe(pd.DataFrame(plan_table(plan)), hide_index=True, width="stretch")
    for w in plan.warnings:
        st.warning(w)
except FileNotFoundError:
    st.caption("No encontré el escenario; el re-plan necesita uno.")

_tick()
