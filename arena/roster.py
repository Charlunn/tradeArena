"""Deterministic synthetic Qinghai participant registry, separate from rules.

An entity stands in for one market registration for training. Names and sizes
are invented; only the public aggregate registration count anchors the scale.
"""

from collections import Counter
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
from functools import lru_cache
import json
from pathlib import Path

from .production import profiles


@dataclass(frozen=True)
class Participant:
    id: str
    name: str
    kind: str
    archetype: str
    side: str
    zone: str
    size: str
    size_weight: float
    base_price: float
    profile_id: str | None = None
    retailer_id: str | None = None
    client_ids: tuple[str, ...] = ()
    group_id: str | None = None
    claimable: bool = True


@lru_cache(maxsize=1)
def roster_config() -> dict:
    path = Path(__file__).resolve().parent.parent / "config" / "market_roster.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _rank(value: str) -> int:
    return int.from_bytes(sha256(value.encode()).digest()[:8], "big")


def _size(index: int, count: int) -> tuple[str, float]:
    if index < max(1, round(count * .02)):
        return "大型", 5.0
    if index < max(2, round(count * .10)):
        return "中大型", 2.2
    if index < max(3, round(count * .35)):
        return "中型", .8
    return "小型", .18


def make_roster(snapshot: list[dict] | None = None) -> tuple[Participant, ...]:
    if snapshot is not None:
        result = tuple(Participant(**{**row, "client_ids": tuple(row.get("client_ids", ()))})
                       for row in snapshot)
        if len({row.id for row in result}) != len(result):
            raise ValueError("duplicate participant ID in saved roster")
        return result

    config = roster_config()
    profile_catalog = profiles()
    entities: list[Participant] = []
    for row in config["generation"]:
        for index in range(row["count"]):
            size, weight = _size(index, row["count"])
            entities.append(Participant(
                f"gen_{row['type']}_{index + 1:03}",
                f"{row['name']} {index + 1:03}（仿真）", "generator", row["type"],
                "sell", row["zone"], size, weight, row["base_price"],
                group_id=f"发电集团 {index % 24 + 1:02}"))

    retailers: list[Participant] = []
    for row in config["retail"]:
        for index in range(row["count"]):
            size, weight = _size(index, row["count"])
            retailers.append(Participant(
                f"{row['type']}_{index + 1:03}",
                f"{row['name']} {index + 1:03}（仿真）", row["type"], row["type"],
                "both" if row["type"] == "vpp" else "buy", "central",
                size, weight, row["base_price"]))

    users: list[Participant] = []
    for row in config["industry"]:
        profile = profile_catalog[row["profile"]]
        for index in range(row["count"]):
            size, weight = _size(index, row["count"])
            users.append(Participant(
                f"load_{row['profile']}_{index + 1:03}",
                f"{profile['name']} {index + 1:03}（仿真）", "industrial",
                row["profile"], "buy", profile["zone"], size, weight,
                round(.14 + .015 * (1 - profile["fixed_share"]), 4),
                profile_id=row["profile"]))

    # Retail customers remain physical factories. Their wholesale position is
    # carried by exactly one retailer/VPP, so load is never counted twice.
    ranked = sorted(range(len(users)), key=lambda i: _rank(users[i].id))
    flexible = [i for i in ranked if profile_catalog[users[i].profile_id]["max_realtime_curtail_fraction"] >= .2]
    used: set[int] = set()
    portfolios: dict[str, list[str]] = {retailer.id: [] for retailer in retailers}
    for retailer in retailers:
        if retailer.kind == "vpp":
            target = 2
        else:
            number = int(retailer.id.rsplit("_", 1)[1])
            target = 5 if number <= 20 else 3 if number <= 50 else 1
        pool = flexible if retailer.kind == "vpp" else ranked
        for slot in range(target):
            available = [index for index in pool if index not in used]
            if not available:
                break
            # Large retailers combine an anchor load with smaller customers;
            # small retailers mainly aggregate small accounts.
            if retailer.size in {"大型", "中大型"} and slot == 0:
                index = max(available, key=lambda i: (users[i].size_weight, -_rank(users[i].id)))
            elif retailer.size == "小型":
                index = min(available, key=lambda i: (users[i].size_weight, _rank(users[i].id)))
            else:
                taken_sectors = {users_by_id.archetype for users_by_id in users
                                 if users_by_id.id in portfolios[retailer.id]}
                index = min(available, key=lambda i: (users[i].archetype in taken_sectors,
                                                      _rank(retailer.id + users[i].id)))
            used.add(index)
            portfolios[retailer.id].append(users[index].id)
            users[index] = replace(users[index], kind="retail_customer", side="none",
                                   retailer_id=retailer.id, claimable=False)
        if len(portfolios[retailer.id]) != target:
            raise ValueError("not enough synthetic retail customers")
    retailers = [replace(row, client_ids=tuple(portfolios[row.id])) for row in retailers]
    result = tuple(entities + users + retailers)
    expected = sum(row["count"] for category in ("generation", "industry", "retail")
                   for row in config[category])
    if len(result) != expected or len({row.id for row in result}) != len(result):
        raise ValueError("roster size or IDs do not match the configured market")
    return result


def roster_snapshot(roster: tuple[Participant, ...]) -> list[dict]:
    return [asdict(row) for row in roster]


def roster_summary(roster: tuple[Participant, ...]) -> dict:
    counts = Counter(row.kind for row in roster)
    sectors = Counter(row.archetype for row in roster if row.kind in {"industrial", "retail_customer"})
    return {"total": len(roster), "reference_registered_2024_06":
            roster_config()["reference_registered_entities_2024_06"],
            "counts": dict(counts), "industry_sectors": dict(sectors),
            "synthetic": True}
