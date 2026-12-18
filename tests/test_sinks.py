from datetime import datetime, timedelta, timezone

from stintlab.board import agent_staleness
from stintlab.live.sinks import SupabaseSink


class FakeClient:
    """Imita client.table(name).upsert(rows, on_conflict=...).execute()."""

    def __init__(self):
        self.calls: list[tuple[str, object]] = []
        self.down = False

    def table(self, name):
        client = self

        class _T:
            def upsert(self, rows, on_conflict=None):
                class _Q:
                    def execute(self_q):
                        if client.down:
                            raise ConnectionError("sin internet")
                        client.calls.append((name, rows))
                return _Q()

        return _T()


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def _ev(lap=None, team_lap=1):
    laps = [{"car_idx": 0, "lap": lap, "t_cross": float(lap)}] if lap is not None else []
    return {"laps": laps, "stops": [], "team": {"car_idx": 0, "lap": team_lap}}


def _sink(clock=None):
    return SupabaseSink(client=FakeClient(), start_thread=False, team_interval_s=1.0, clock=clock or Clock())


def test_publish_no_llama_a_la_red():
    s = _sink()
    s.client.down = True          # si publish tocara la red, explotaría o tardaría
    s.publish("S1", _ev(lap=1))
    assert s.client.calls == []
    assert len(s.queue["laps"]) == 1


def test_flush_sube_vueltas_con_session_id():
    s = _sink()
    s.publish("S1", _ev(lap=1))
    s.flush()
    laps = [rows for name, rows in s.client.calls if name == "laps"]
    assert laps == [[{"car_idx": 0, "lap": 1, "t_cross": 1.0, "session_id": "S1"}]]
    assert s.queue["laps"] == []


def test_red_caida_encola_y_reintenta_vueltas_y_estado():
    s = _sink()
    s.client.down = True
    s.publish("S1", _ev(lap=1))
    s.flush()
    s.publish("S1", _ev(lap=2, team_lap=2))
    s.flush()
    assert s.client.calls == [] and len(s.queue["laps"]) == 2
    s.client.down = False
    s.flush()
    laps = [r["lap"] for name, rows in s.client.calls if name == "laps" for r in rows]
    team = [rows for name, rows in s.client.calls if name == "team_state"]
    assert laps == [1, 2]
    assert team == [{"car_idx": 0, "lap": 2, "session_id": "S1"}]   # solo el último estado


def test_estado_del_equipo_se_sube_como_maximo_una_vez_por_intervalo():
    clock = Clock()
    s = _sink(clock)
    for i in range(8):            # 2 s de lecturas a 4 Hz
        clock.t = i * 0.25
        s.publish("S1", _ev(team_lap=i))
        s.flush()
    team = [rows["lap"] for name, rows in s.client.calls if name == "team_state"]
    assert team == [0, 4]


def test_hilo_sube_en_segundo_plano_y_close_vacia_la_cola():
    s = SupabaseSink(client=FakeClient(), team_interval_s=0.0, flush_every_s=0.01)
    s.publish("S1", _ev(lap=1))
    s.close()
    assert any(name == "laps" for name, _ in s.client.calls)
    assert any(name == "team_state" for name, _ in s.client.calls)


def test_agent_staleness():
    now = datetime(2027, 1, 30, 12, 0, 0, tzinfo=timezone.utc)
    iso = lambda s: (now - timedelta(seconds=s)).isoformat()
    assert agent_staleness(iso(5), now) == (5.0, "ok")
    assert agent_staleness(iso(30), now) == (30.0, "lento")
    assert agent_staleness(iso(120), now) == (120.0, "caido")
    assert agent_staleness(None, now) == (None, "desconocido")
    # Supabase devuelve timestamptz como "2027-01-30T11:59:55.123456+00:00"
    assert agent_staleness("2027-01-30T11:59:55.5+00:00", now)[1] == "ok"


def test_load_env_file_no_pisa_variables_existentes(tmp_path, monkeypatch):
    from stintlab.live.sinks import load_env_file

    f = tmp_path / ".env"
    f.write_text('# comentario\nSTL_A=uno\nSTL_B="dos"\n\nSTL_C=tres\n', encoding="utf-8")
    monkeypatch.setenv("STL_C", "ya-estaba")
    monkeypatch.delenv("STL_A", raising=False)
    monkeypatch.delenv("STL_B", raising=False)
    load_env_file(f)
    import os
    assert (os.environ["STL_A"], os.environ["STL_B"], os.environ["STL_C"]) == ("uno", "dos", "ya-estaba")
