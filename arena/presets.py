"""Versioned, ready-to-run monthly training conditions."""

from datetime import date
from functools import lru_cache
import json
from pathlib import Path


@lru_cache(maxsize=1)
def _catalog() -> dict:
    path = Path(__file__).resolve().parent.parent / "config" / "monthly_presets.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if set(data["months"]) != {str(month) for month in range(1, 13)}:
        raise ValueError("monthly presets must cover January through December")
    return data


def month_preset(day: date) -> dict:
    row = dict(_catalog()["months"][str(day.month)])
    controls = {key: value for key, value in row.items()
                if key not in {"label", "note"}}
    return {"month": day.month, "label": row["label"], "note": row["note"],
            "controls": controls, "schema_version": _catalog()["schema_version"]}


def monthly_presets() -> dict[str, dict]:
    return {str(month): month_preset(date(2026, month, 1))
            for month in range(1, 13)}


def scenario_controls(day: date, overrides: dict | None = None) -> dict:
    controls = month_preset(day)["controls"]
    controls.update(overrides or {})
    return controls
