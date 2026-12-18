"""Destinos de los eventos del agente: archivo local (siempre) y Supabase (opcional)."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)


class JsonlSink:
    """Graba todo a disco. Es el respaldo si se cae internet y la data para analizar después."""

    def __init__(self, root: str | Path, session_id: str):
        self.dir = Path(root) / str(session_id)
        self.dir.mkdir(parents=True, exist_ok=True)

    def _append(self, name: str, rows: list[dict]) -> None:
        if not rows:
            return
        with open(self.dir / f"{name}.jsonl", "a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    def publish(self, session_id: str, events: dict) -> None:
        self._append("laps", events["laps"])
        self._append("stops", events["stops"])
        if events.get("team"):
            self._append("team", [events["team"]])


class SupabaseSink:
    """Publica en Supabase. Si falla la red, encola y reintenta en el siguiente ciclo.

    Usa SUPABASE_URL y SUPABASE_SERVICE_KEY (solo en la PC del agente; nunca en el repo).
    """

    def __init__(self, url: str | None = None, key: str | None = None, max_queue: int = 20000):
        from supabase import create_client  # import perezoso: opcional

        url = url or os.environ["SUPABASE_URL"]
        key = key or os.environ["SUPABASE_SERVICE_KEY"]
        self.client = create_client(url, key)
        self.queue: dict[str, list[dict]] = {"laps": [], "stops": []}
        self.max_queue = max_queue

    def publish(self, session_id: str, events: dict) -> None:
        for name in ("laps", "stops"):
            self.queue[name].extend({**r, "session_id": session_id} for r in events[name])
            self.queue[name] = self.queue[name][-self.max_queue:]
        try:
            for name in ("laps", "stops"):
                if self.queue[name]:
                    self.client.table(name).upsert(self.queue[name], on_conflict=_CONFLICT[name]).execute()
                    self.queue[name] = []
            if events.get("team"):
                self.client.table("team_state").upsert({**events["team"], "session_id": session_id}).execute()
        except Exception as exc:  # red caída, timeout, etc.
            log.warning("Supabase no disponible, encolado (%s): %s", {k: len(v) for k, v in self.queue.items()}, exc)


_CONFLICT = {"laps": "session_id,car_idx,lap", "stops": "session_id,car_idx,t_in"}
