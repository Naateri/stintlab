from stintlab.core import battle_verdict, car_profile, gap_s


def _laps(car, n, pace, stint, t0=0.0, stop_s=60.0):
    rows, stops, t = [], [], t0
    for lap in range(1, n + 1):
        lt = pace + (stop_s if lap > 1 and (lap - 1) % stint == 0 else 0)
        t += lt
        rows.append({"car_idx": car, "lap": lap, "t_cross": t, "lap_time": lt, "driver": "X", "pit_lap": lap > 1 and (lap - 1) % stint == 0})
        if lap % stint == 0:
            stops.append({"car_idx": car, "lap": lap, "t_in": t, "t_out": t + stop_s, "driver_before": "X", "driver_after": "Y"})
    return rows, stops


def test_perfil_infiere_stint_y_proxima_parada():
    laps, stops = _laps(3, 70, 96.0, 28)
    p = car_profile(3, laps, stops)
    assert p.typical_stint_laps == 28
    assert p.laps_since_stop == 14
    assert p.laps_to_stop == 14
    assert abs(p.pace_s - 96.0) < 1e-6
    assert p.stops[0].swap


def test_gap_positivo_si_rival_adelante():
    a, _ = _laps(0, 10, 97.0, 100)
    b, _ = _laps(1, 10, 96.0, 100)
    assert gap_s(0, 1, a + b) == 10.0


def test_no_pelear_si_el_ciclo_te_lo_regala():
    v = battle_verdict(gap=3.0, our_pace=96.5, their_pace=96.4, our_laps_to_stop=20, their_laps_to_stop=2,
                       our_stop_s=55, their_stop_s=68)
    assert v.action == "NO_PELEAR"


def test_atacar_si_lo_alcanzas_antes_de_su_parada():
    v = battle_verdict(gap=2.0, our_pace=96.0, their_pace=96.6, our_laps_to_stop=14, their_laps_to_stop=15,
                       our_stop_s=60, their_stop_s=60)
    assert v.action == "ATACAR"


def test_no_defender_si_te_pasa_igual():
    v = battle_verdict(gap=-2.0, our_pace=97.0, their_pace=96.0, our_laps_to_stop=10, their_laps_to_stop=12,
                       our_stop_s=60, their_stop_s=60)
    assert v.action == "NO_DEFENDER"


def test_undercut_cuenta_como_no_pelear():
    # paramos antes, salimos a aire limpio y somos más rápidos
    v = battle_verdict(gap=2.0, our_pace=96.0, their_pace=96.6, our_laps_to_stop=2, their_laps_to_stop=15,
                       our_stop_s=60, their_stop_s=60)
    assert v.action == "NO_PELEAR"
