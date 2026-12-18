"""Carga de escenarios desde JSON y CLI mínima: `python -m stintlab.io examples/x.json`."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .core import CarSpec, Driver, PitModel, RaceRules, plan_race, plan_table


def load_scenario(path: str | Path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    car = CarSpec(**data["car"])
    pit = PitModel(**data.get("pit", {}))
    rules_d = dict(data.get("rules", {}))
    if rules_d.get("night_window_h"):
        rules_d["night_window_h"] = tuple(rules_d["night_window_h"])
    rules = RaceRules(**rules_d)
    drivers = []
    for d in data["drivers"]:
        d = dict(d)
        if "available" in d:
            d["available"] = tuple(tuple(w) for w in d["available"])
        drivers.append(Driver(**d))
    return car, drivers, rules, pit


def main(argv: list[str] | None = None) -> None:
    argv = argv or sys.argv[1:]
    if not argv:
        print("Uso: python -m stintlab.io <escenario.json>")
        raise SystemExit(1)
    car, drivers, rules, pit = load_scenario(argv[0])
    plan = plan_race(car, drivers, rules, pit)
    for row in plan_table(plan):
        print(row)
    print(f"Vueltas totales: {plan.total_laps}")
    for name, secs in plan.driver_time().items():
        print(f"  {name}: {secs / 3600:.2f} h")
    for w in plan.warnings:
        print("AVISO:", w)


if __name__ == "__main__":
    main()
