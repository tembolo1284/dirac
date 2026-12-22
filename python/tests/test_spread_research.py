import json
import tempfile
import unittest
from dataclasses import replace
from decimal import Decimal as D
from pathlib import Path

from dirac_research.funding import HEADER, FundingEvent
from dirac_research.funding_marks import enrich_marks
from dirac_research.spread_costs import CostProfile
from dirac_research.spread_research import (
    funding_result,
    read_prices,
    study,
)

ROOT = Path(__file__).resolve().parents[2]
STEP = 3600000
START = 1704067200000


class SpreadResearchTests(unittest.TestCase):
    def setUp(self):
        self.spot = read_prices(
            ROOT / "fixtures/spread-spot.csv",
            "spot",
            STEP,
        )
        self.perp = read_prices(
            ROOT / "fixtures/spread-perpetual.csv",
            "perpetual",
            STEP,
        )
        self.costs = CostProfile("zero", *([D(0)] * 8))

        self.events = [
            FundingEvent(
                "BTCUSDT",
                START + offset,
                interval,
                D(rate),
                D(100),
            )
            for offset, interval, rate in (
                (STEP // 2, 3, "0"),
                (7 * STEP // 2, 3, ".001"),
                (11 * STEP // 2, 2, "0"),
            )
        ]

    def run_study(self, **changes):
        arguments = {
            "step": STEP,
            "quantity": D(1),
            "entry_bps": D(10),
            "exit_bps": D(2),
            "latency_bars": 1,
            "max_hold_bars": 99,
        }
        arguments.update(changes)
        return study(
            self.spot,
            self.perp,
            self.events,
            self.costs,
            **arguments,
        )[0]

    def test_delayed_prices_and_end_censoring(self):
        closed, censored = self.run_study()

        self.assertEqual(
            closed["entry_ms"], START + 2 * STEP
        )
        self.assertEqual(
            closed["exit_ms"], START + 5 * STEP
        )
        self.assertEqual(
            closed["net_economic_surplus"], D(".3")
        )
        self.assertEqual(
            censored["status"], "censored_end"
        )
        self.assertNotIn(
            "net_economic_surplus", censored
        )

    def test_missing_mark_prevents_complete_net(self):
        self.events[1] = replace(
            self.events[1], payment_mark=None
        )
        closed = self.run_study()[0]

        self.assertEqual(
            closed["funding_status"], "missing_marks"
        )
        self.assertIsNone(
            closed["net_economic_surplus"]
        )

    def test_boundary_funding_is_uncertain(self):
        event = replace(
            self.events[1],
            funding_time_ms=START + 2 * STEP,
        )
        result = funding_result(
            [event],
            [event.funding_time_ms],
            START + 2 * STEP,
            START + 5 * STEP,
            D(1),
        )
        self.assertEqual(
            result["funding_status"],
            "boundary_uncertain",
        )

    def test_missing_funding_event_prevents_complete_net(self):
        del self.events[1]
        self.assertEqual(
            self.run_study()[0]["funding_status"],
            "coverage_incomplete",
        )

    def test_future_prices_do_not_change_closed_trade(self):
        expected = self.run_study()[0]
        time, symbol, op, _ = self.perp[-1]
        self.perp[-1] = time, symbol, op, D(1000)
        self.assertEqual(self.run_study()[0], expected)

    def test_split_censors_existing_position(self):
        rows = self.run_study(
            split_ms=START + 4 * STEP
        )
        self.assertEqual(
            rows[0]["status"], "censored_split"
        )
        self.assertEqual(rows[1]["phase"], "test")

    def test_misaligned_markets_rejected(self):
        self.perp.pop()
        with self.assertRaises(ValueError):
            self.run_study()

    def test_no_same_bar_execution(self):
        with self.assertRaises(ValueError):
            self.run_study(latency_bars=0)

    def test_saved_payment_marks_require_matching_rate(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            funding = root / "funding.csv"
            response = root / "api.json"
            output = root / "marked.csv"

            event = replace(
                self.events[1], payment_mark=None
            )
            funding.write_text(
                ",".join(HEADER)
                + "\n"
                + ",".join(map(str, event.row()))
                + "\n",
                encoding="utf-8",
            )

            row = {
                "symbol": event.symbol,
                "fundingTime": event.funding_time_ms,
                "fundingRate": str(event.funding_rate),
                "markPrice": "100",
            }
            response.write_text(
                json.dumps([row]),
                encoding="utf-8",
            )

            self.assertEqual(
                enrich_marks(
                    funding, response, output
                )["new_payment_marks"],
                1,
            )

            row["fundingRate"] = "-.001"
            response.write_text(
                json.dumps([row]),
                encoding="utf-8",
            )

            with self.assertRaises(ValueError):
                enrich_marks(
                    funding, response, output
                )


if __name__ == "__main__":
    unittest.main()
