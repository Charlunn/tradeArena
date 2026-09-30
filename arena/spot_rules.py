"""Versioned spot rulebook, separate from fusion trading parameters."""

import json
from datetime import date
from pathlib import Path


def load_spot_rules(path: str | Path | None = None) -> dict:
    source = Path(path) if path else Path(__file__).resolve().parent.parent / "config" / "qinghai-spot-v6.0.json"
    data = json.loads(source.read_text(encoding="utf-8"))
    if data["settlement"]["initial_mode"] != "volume_difference":
        raise ValueError("unsupported initial spot settlement mode")
    if data["settlement"]["interval_minutes"] != 15:
        raise ValueError("spot settlement requires 15-minute intervals")
    for item in ("generator_over", "generator_under", "user_over", "user_under"):
        value = data["recovery"][item]
        if not 0 <= value["k"] <= 1 or not 0 <= value["lambda"] <= 1:
            raise ValueError(f"invalid recovery parameter: {item}")
    return data


def load_spot_rules_for_date(day: date) -> dict:
    """Apply later parameter notice without rewriting the V6 source snapshot."""
    data = load_spot_rules()
    if day >= date(2026, 10, 1):
        data["version"] += "+2026-10-01-400"
        data["parameter_overlay"] = {
            "document": "青发改价格函〔2026〕400号",
            "source": "C:/Users/Lenovo/Desktop/关于调整青海电力现货市场连续结算试运行期间部分市场参数的函.pdf",
            "effective_from": "2026-10-01",
            "source_page": 1,
        }
        for item in ("generator_over", "generator_under", "user_over", "user_under"):
            data["recovery"][item] = {"k": 0.20, "lambda": 0.8}
    return data
