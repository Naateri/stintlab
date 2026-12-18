from stintlab.core import CarSpec, Driver, PitModel, RaceRules, RaceState, plan_race

CAR = CarSpec(tank_l=88, fuel_per_lap_l=2.95, base_lap_s=96.5, tire_stints=2, reserve_laps=0.5)
PIT = PitModel()


def test_cubre_toda_la_carrera_y_termina_justo_despues_del_reloj():
    rules = RaceRules(duration_s=6 * 3600)
    plan = plan_race(CAR, [Driver("A")], rules, PIT)
    assert plan.stints[-1].end_s >= rules.duration_s
    # el último stint no debe sobrar más de una vuelta
    assert plan.stints[-1].end_s - rules.duration_s < CAR.base_lap_s


def test_ultimo_stint_carga_solo_lo_necesario():
    plan = plan_race(CAR, [Driver("A")], RaceRules(duration_s=3 * 3600), PIT)
    last = plan.stints[-1]
    assert last.fuel_l < CAR.tank_l
    assert last.fuel_l <= (last.laps + CAR.reserve_laps) * CAR.fuel_per_lap_l + 1e-6


def test_respeta_maximo_continuo_y_disponibilidad():
    rules = RaceRules(duration_s=8 * 3600, max_continuous_s=2.5 * 3600)
    drivers = [Driver("A"), Driver("B", pace_delta_s=0.5, available=((0, 4),)), Driver("C", pace_delta_s=0.8)]
    plan = plan_race(CAR, drivers, rules, PIT)
    run, prev = 0.0, None
    for s in plan.stints:
        run = (run if s.driver == prev else 0) + (s.end_s - s.start_s)
        prev = s.driver
        assert run <= rules.max_continuous_s + 1
        if s.driver == "B":
            assert s.end_s <= 4 * 3600 + 1
    assert not plan.warnings


def test_minimo_de_manejo_por_piloto():
    rules = RaceRules(duration_s=24 * 3600, max_continuous_s=4 * 3600, min_share=0.15)
    drivers = [Driver("A"), Driver("B", 0.4), Driver("C", 0.7, available=((0, 10), (16, 24))), Driver("D", 0.9, available=((4, 20),))]
    plan = plan_race(CAR, drivers, rules, PIT)
    times = plan.driver_time()
    for d in drivers:
        assert times.get(d.name, 0) >= 0.15 * rules.duration_s - 1, d.name


def test_replan_desde_estado_en_vivo():
    rules = RaceRules(duration_s=24 * 3600)
    st = RaceState(elapsed_s=20 * 3600, fuel_l=10.0, laps_done=740, current_driver="A", in_pit_now=True)
    plan = plan_race(CAR, [Driver("A"), Driver("B", 0.3)], rules, PIT, st)
    assert plan.stints[0].start_s > st.elapsed_s           # hay parada antes
    assert plan.stints[0].fuel_l > 0
    assert plan.total_laps > 740


def test_replan_en_pista_respeta_gasolina_actual():
    rules = RaceRules(duration_s=24 * 3600)
    st = RaceState(elapsed_s=10 * 3600, fuel_l=30.0, current_driver="B", in_pit_now=False)
    plan = plan_race(CAR, [Driver("A"), Driver("B", 0.3)], rules, PIT, st)
    first = plan.stints[0]
    assert first.driver == "B" and first.pit_s == 0
    assert first.laps <= 30 / CAR.fuel_per_lap_l
