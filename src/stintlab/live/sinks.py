"""Destinos de los eventos del agente: archivo local (siempre) y Supabase (opcional)."""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)


def load_env_file(path: str | Path = ".env") -> None:
    """Carga KEY=valor de un archivo .env a os.environ (sin pisar variables ya definidas)."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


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
    """Publica en Supabase desde un hilo aparte, para que la red nunca frene la lectura de iRacing.

    - `publish` solo encola (no toca la red).
    - Un hilo sube la cola cada `flush_every_s`. Si falla la red, todo queda en cola y se reintenta.
    - `team_state` se sube como máximo una vez cada `team_interval_s`, siempre el último estado.
      Cada subida refresca `updated_at` en la base (trigger), que el tablero usa para saber si
      el agente sigue vivo.

    Usa SUPABASE_URL y SUPABASE_SERVICE_KEY (solo en la PC del agente; nunca en el repo).
    """

    def __init__(
        self,
        url: str | None = None,
        key: str | None = None,
        max_queue: int = 20000,
        team_interval_s: float = 1.0,
        flush_every_s: float = 0.5,
        client=None,
        start_thread: bool = True,
        clock=time.monotonic,
    ):
        if client is None:
            from supabase import create_client  # import perezoso: opcional

            client = create_client(url or os.environ["SUPABASE_URL"], key or os.environ["SUPABASE_SERVICE_KEY"])
        self.client = client
        self.queue: dict[str, list[dict]] = {"laps": [], "stops": []}
        self.max_queue = max_queue
        self.team_interval_s = team_interval_s
        self.flush_every_s = flush_every_s
        self.clock = clock
        self._team: dict | None = None
        self._team_sent_at: float | None = None
        self._lock = threading.Lock()
        self._flush_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        if start_thread:
            self._thread = threading.Thread(target=self._run, name="supabase-sink", daemon=True)
            self._thread.start()

    def publish(self, session_id: str, events: dict) -> None:
        with self._lock:
            for name in ("laps", "stops"):
                self.queue[name].extend({**r, "session_id": session_id} for r in events[name])
                if len(self.queue[name]) > self.max_queue:
                    log.warning("Cola de %s llena: se descartan las filas más viejas", name)
                    self.queue[name] = self.queue[name][-self.max_queue:]
            if events.get("team"):
                self._team = {**events["team"], "session_id": session_id}

    def flush(self) -> None:
        """Un intento de subir lo pendiente. Lo llama el hilo; en tests se llama a mano."""
        with self._flush_lock:
            for name in ("laps", "stops"):
                with self._lock:
                    batch = list(self.queue[name])
                if not batch:
                    continue
                try:
                    self.client.table(name).upsert(batch, on_conflict=_CONFLICT[name]).execute()
                except Exception as exc:  # red caída, timeout, etc.
                    self._warn(exc)
                    continue
                with self._lock:  # quitar solo lo enviado: mientras subía pudieron llegar filas nuevas
                    sent = {id(r) for r in batch}
                    self.queue[name] = [r for r in self.queue[name] if id(r) not in sent]

            with self._lock:
                team = self._team
            now = self.clock()
            due = self._team_sent_at is None or now - self._team_sent_at >= self.team_interval_s
            if team is not None and due:
                try:
                    self.client.table("team_state").upsert(team).execute()
                except Exception as exc:
                    self._warn(exc)
                    return
                self._team_sent_at = now
                with self._lock:
                    if self._team is team:   # si llegó uno más nuevo, queda para la próxima
                        self._team = None

    def close(self, timeout_s: float = 10.0) -> None:
        """Detiene el hilo e intenta vaciar la cola (por ejemplo al cerrar el agente con Ctrl+C)."""
        self._stop.set()
        if self._thread:
            self._thread.join(timeout_s)
        self._team_sent_at = None   # que el último estado salga sí o sí
        self.flush()

    def _run(self) -> None:
        while not self._stop.wait(self.flush_every_s):
            self.flush()

    def _warn(self, exc: Exception) -> None:
        with self._lock:
            sizes = {k: len(v) for k, v in self.queue.items()}
        log.warning("Supabase no disponible, encolado (%s): %s", sizes, exc)


_CONFLICT = {"laps": "session_id,car_idx,lap", "stops": "session_id,car_idx,t_in"}
