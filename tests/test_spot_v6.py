from datetime import date
import json
from tempfile import TemporaryDirectory
import unittest
from pathlib import Path
from unittest.mock import patch

from arena.config import load_rules_for_date
from arena.core import Market
from arena.game import GameSession
from arena import server
from arena.settlement import V6VolumeDifferenceSettlement
from arena.spot_rules import load_spot_rules_for_date
from arena.statement import build_statement


class SpotV6Tests(unittest.TestCase):
    def test_later_notice_overrides_original_v6_without_mutating_history(self):
        original = load_spot_rules_for_date(date(2026, 9, 30))
        amended = load_spot_rules_for_date(date(2026, 10, 1))
        self.assertEqual(original["recovery"]["generator_under"], {"k": .10, "lambda": .9})
        self.assertEqual(amended["recovery"]["generator_under"], {"k": .20, "lambda": .8})
        self.assertEqual(amended["recovery"]["user_over"], {"k": .20, "lambda": .8})

    def test_user_volume_difference_and_recovery_have_separate_lines(self):
        day = date(2026, 9, 3)
        market = Market(load_rules_for_date(day), date(2026, 9, 1))
        policy = V6VolumeDifferenceSettlement(load_spot_rules_for_date(day), "user")
        result = policy.settle(market, "user", day, [.3] * 96, [.2] * 96,
                               base_contract_mwh=[1] * 24, base_contract_price=.2)
        self.assertAlmostEqual(result.contract_adjustment_yuan, 4800)
        self.assertAlmostEqual(result.spot_energy_yuan, -1440)
        self.assertAlmostEqual(result.recovery_charge_yuan, 360)
        self.assertAlmostEqual(result.total_yuan, 3720)
        statement = build_statement([result], market.rules.version, "draft", [],
                                    spot_rule_version=policy.spot_rules["version"])
        self.assertTrue(statement["reconciles"])
        self.assertEqual([row["code"] for row in statement["line_items"]],
                         ["spot_energy", "contract_adjustment", "recovery_charge"])

    def test_generator_recovery_uses_opposite_spread_and_hydro_is_exempt(self):
        day = date(2026, 9, 3)
        market = Market(load_rules_for_date(day), date(2026, 9, 1))
        rules = load_spot_rules_for_date(day)
        generator = V6VolumeDifferenceSettlement(rules, "generator")
        result = generator.settle(market, "thermal", day, [.1] * 96, [-.2] * 96,
                                  base_contract_mwh=[-1] * 24, base_contract_price=.2)
        self.assertAlmostEqual(result.recovery_charge_yuan, 360)
        exempt = V6VolumeDifferenceSettlement(rules, "exempt_generator")
        hydro = exempt.settle(market, "hydro", day, [.1] * 96, [-.2] * 96,
                              base_contract_mwh=[-1] * 24, base_contract_price=.2)
        self.assertEqual(hydro.recovery_charge_yuan, 0)

    def test_saved_match_without_spot_snapshot_keeps_legacy_settlement(self):
        day = date(2026, 10, 1)
        match = GameSession(load_rules_for_date(day), day, 73, "industrial_user")
        with TemporaryDirectory() as directory, patch.object(server, "DATA", Path(directory)):
            server.save_match("legacy000001", match)
            path = Path(directory) / "legacy000001.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload.pop("spot_rules")
            path.write_text(json.dumps(payload), encoding="utf-8")
            restored = server.load_match("legacy000001")
            self.assertEqual(restored.spot_rules, {})
            self.assertNotIsInstance(restored.settlement_policy, V6VolumeDifferenceSettlement)


if __name__ == "__main__":
    unittest.main()
