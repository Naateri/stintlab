from stintlab.board import rivals_table
from stintlab.live.simulate import simulate


def test_simulacion_genera_vueltas_paradas_y_veredictos():
    laps, stops, team = [], [], None
    for ev in simulate(hours=2.5, n_cars=5):
        laps += ev["laps"]
        stops += ev["stops"]
        team = ev["team"]
    assert len(laps) > 300 and stops
    assert any(s["driver_before"] != s["driver_after"] for s in stops)
    assert team["fuel_per_lap"] and 2.7 < team["fuel_per_lap"] < 3.2
    rows = rivals_table(laps, stops, team_car_idx=0, window_s=10_000)
    assert rows and all("veredicto" in r for r in rows)
    assert any(r["veredicto"] != "SIN_DATOS" for r in rows)
