import tempfile
import unittest
from dataclasses import replace
from decimal import Decimal as D
from pathlib import Path

from dirac_research.quote_contract import (
    load_pair,
    strict_json,
)
from dirac_research.quote_screen import Book, screen
from dirac_research.quote_screen_cli import run
from dirac_research.spread_costs import load_profile

ROOT = Path(__file__).resolve().parents[2]


class QuoteScreenTests(unittest.TestCase):
    def setUp(self):
        self.paths = [
            ROOT / "fixtures" / name
            for name in (
                "quote-contracts.json",
                "quote-screen-rules.json",
                "spread-costs.json",
                "quote-pairs.csv",
            )
        ]

        self.spot, self.perp = load_pair(
            self.paths[0]
        )
        self.rules = strict_json(self.paths[1])
        self.costs = load_profile(self.paths[2])

        self.time = 1704067201000
        self.sb = Book(
            self.time - 50,
            self.time - 20,
            4499900,
            4500000,
            2000,
            2000,
        )
        self.pb = Book(
            self.time - 40,
            self.time - 10,
            4520000,
            4520010,
            100,
            100,
        )

    def evaluate(self, sb=None, pb=None, rules=None):
        return screen(
            self.spot,
            self.perp,
            sb or self.sb,
            pb or self.pb,
            self.time,
            rules or self.rules,
            self.costs,
        )

    def test_bid_ask_economics_and_funding_are_explicit(self):
        row = self.evaluate()

        self.assertEqual(
            row["status"], "scenario_screen_pass"
        )
        self.assertEqual(
            row["matched_base_atoms"], 1000000
        )
        self.assertEqual(
            D(row["economics"]["gross_price_pnl"]),
            D(2),
        )
        self.assertGreater(
            D(row["economics"]["scenario_surplus_bps"]),
            D(2),
        )
        self.assertFalse(
            row["execution_authorized"]
        )

    def test_negative_assumed_funding_can_remove_edge(self):
        row = self.evaluate(
            rules={
                **self.rules,
                "assumed_funding_quote_atoms": -100,
            }
        )
        self.assertEqual(
            row["status"], "rejected"
        )

    def test_freshness_skew_and_empty_size_block_economics(self):
        for book, reason in (
            (
                replace(
                    self.pb,
                    exchange_ms=self.time - 500,
                    received_ms=self.time - 450,
                ),
                "perpetual:stale_quote",
            ),
            (
                replace(
                    self.pb,
                    exchange_ms=self.time - 200,
                    received_ms=self.time - 150,
                ),
                "pair:quote_skew",
            ),
            (
                replace(self.pb, bid_lots=0),
                "pair:insufficient_matched_size",
            ),
        ):
            row = self.evaluate(pb=book)
            self.assertIn(
                reason, row["reasons"]
            )
            self.assertIsNone(
                row["economics"]
            )

    def test_future_crossed_and_off_tick_books_rejected(self):
        for book in (
            replace(
                self.pb,
                received_ms=self.time + 1,
            ),
            replace(
                self.pb,
                bid_atoms=self.pb.ask_atoms + 10,
            ),
            replace(
                self.pb,
                bid_atoms=self.pb.bid_atoms + 1,
            ),
        ):
            with self.assertRaises(ValueError):
                self.evaluate(pb=book)

    def test_fixture_replays_and_preserves_rejections(self):
        report = run(*self.paths)

        self.assertEqual(
            report, run(*self.paths)
        )
        self.assertEqual(
            report["scenario_passes"], 1
        )
        self.assertEqual(
            report["observations"], 5
        )
        self.assertEqual(
            report["records"][1]["reasons"],
            ["scenario:below_surplus_hurdle"],
        )

    def test_direct_call_rejects_incompatible_contract(self):
        with self.assertRaises(ValueError):
            screen(
                self.spot,
                replace(self.perp, quote="USD"),
                self.sb,
                self.pb,
                self.time,
                self.rules,
                self.costs,
            )

    def test_cli_rejects_wrong_contract_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "quotes.csv"
            path.write_text(
                self.paths[3].read_text(
                    encoding="utf-8"
                ).replace(
                    "synthetic:BTCUSDT:spot",
                    "wrong:spot",
                ),
                encoding="utf-8",
            )

            with self.assertRaises(ValueError):
                run(*self.paths[:3], path)
