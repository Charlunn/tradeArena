"""Auditable training statement; external tariff lines remain unknown."""

from dataclasses import asdict


def build_statement(settlements: list, rule_version: str, status: str,
                    queries: list[dict], onsite_rows: list[dict] | None = None,
                    spot_rule_version: str | None = None) -> dict:
    spot = round(sum(item.spot_energy_yuan for item in settlements), 2)
    contracts = round(sum(item.contract_adjustment_yuan for item in settlements), 2)
    recovery = round(sum(item.recovery_charge_yuan for item in settlements), 2)
    v6 = bool(settlements) and all(item.settlement_mode == "volume_difference" for item in settlements)
    total = round(sum(item.total_yuan for item in settlements), 2)
    pending_reference_points = sum(getattr(item, "pending_reference_points", 0) for item in settlements)
    point_reconciles = all(
        len(item.point_rows) > 0 and
        abs(sum(row["meter_mwh"] for row in item.point_rows) - item.actual_load_mwh) <= 0.002 and
        abs(sum(row["spot_energy_yuan"] for row in item.point_rows) - item.spot_energy_yuan) <= 0.02 and
        abs(sum(row["contract_adjustment_yuan"] for row in item.point_rows) - item.contract_adjustment_yuan) <= 0.02 and
        abs(sum(row.get("recovery_charge_yuan", 0) for row in item.point_rows) - item.recovery_charge_yuan) <= 0.02
        for item in settlements)
    factory_reconciles = all(
        abs(row["gross_mwh"] - row["onsite_pv_mwh"] -
            row["waste_heat_mwh"] - row["grid_purchase_mwh"]) <= 0.005
        for row in onsite_rows or [])
    return {
        "kind": "training_reconciliation_statement",
        "rule_version": rule_version,
        "spot_rule_version": spot_rule_version if v6 else None,
        "settlement_mode": "volume_difference" if v6 else "price_difference_illustration",
        "status": status,
        "financial_status": "pending_reference" if pending_reference_points else "provisional",
        "pending_reference_points": pending_reference_points,
        "known_amount_only": bool(pending_reference_points),
        "queries": list(queries),
        "line_items": [
            {"code": "spot_energy", "label": "实时量差电费" if v6 else "实时电能量", "amount_yuan": spot,
             "source": "synthetic_15_minute_meter_and_price"},
            {"code": "contract_adjustment", "label": "中长期合同电费" if v6 else "中长期合同价差", "amount_yuan": contracts,
             "source": "base_contract_and_fusion_trades"},
            *([{"code": "recovery_charge", "label": "超缺额收益回收（仿真、未分摊）",
                "amount_yuan": recovery, "source": "v6_article_176"}] if v6 else []),
        ],
        "known_total_yuan": total,
        "reconciles": (abs(spot + contracts + recovery - total) <= max(0.01, len(settlements) * 0.01)
                       and point_reconciles and factory_reconciles),
        "reconciliation_checks": {"point_to_day": point_reconciles,
                                  "factory_energy_balance": factory_reconciles,
                                  "day_to_month": abs(spot + contracts + recovery - total) <= max(0.01, len(settlements) * 0.01)},
        "actual_load_mwh": round(sum(item.actual_load_mwh for item in settlements), 3),
        "factory_energy_balance": {
            "gross_mwh": round(sum(row["gross_mwh"] for row in onsite_rows or []), 3),
            "onsite_pv_mwh": round(sum(row["onsite_pv_mwh"] for row in onsite_rows or []), 3),
            "waste_heat_mwh": round(sum(row["waste_heat_mwh"] for row in onsite_rows or []), 3),
            "grid_purchase_mwh": round(sum(row["grid_purchase_mwh"] for row in onsite_rows or []), 3),
            "unserved_grid_mwh": round(sum(row["unserved_grid_mwh"] for row in onsite_rows or []), 3),
            "lost_due_curtail_mwh": round(sum(row["lost_due_curtail_mwh"] for row in onsite_rows or []), 3),
            "lost_due_grid_mwh": round(sum(row["lost_due_grid_mwh"] for row in onsite_rows or []), 3),
            "recovered_work_mwh": round(sum(row["recovered_work_mwh"] for row in onsite_rows or []), 3),
            "lost_production_energy_mwh": round(sum(row["lost_production_energy_mwh"] for row in onsite_rows or []), 3),
            "lost_output_value_yuan": round(max(0.0, sum(row["lost_output_value_yuan"] -
                                                    row["recovered_output_value_yuan"]
                                                    for row in onsite_rows or [])), 2),
            "daily_rows": onsite_rows or [],
        },
        "net_contract_mwh": round(sum(item.net_contract_mwh for item in settlements), 3),
        "over_contract_exposure_mwh": round(sum(item.over_contract_exposure_mwh for item in settlements), 3),
        "under_contract_exposure_mwh": round(sum(item.under_contract_exposure_mwh for item in settlements), 3),
        "daily_rows": [{**asdict(item), "delivery_day": item.delivery_day.isoformat()}
                       for item in settlements],
        "point_granularity_minutes": 15,
        "pending_external_items": ["输配电价与线损", "辅助服务及系统运行费", "政府性基金与附加",
                                   "超缺额收益跨主体月度分摊" if v6 else "正式超缺额收益回收",
                                   "省间交易分摊与追退补", "月度计量尾差", "节点实时出清价"],
        "official_bill": False,
    }
