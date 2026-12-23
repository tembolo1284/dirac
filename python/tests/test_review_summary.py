import unittest
from decimal import Decimal as D

from dirac_research.review_summary import (
    COMPONENTS,
    summarize,
)


def closed(
    phase="train",
    net="1",
    funding="complete",
):
    return {
        **{key: D(0) for key in COMPONENTS},
        "phase": phase,
        "status": "closed",
        "funding_status": funding,
        "net_economic_surplus": (
            D(net) if net is not None else None
        ),
        "spot_entry_notional": D(100),
    }


class ReviewSummaryTests(unittest.TestCase):
    def test_closed_bps_and_censoring_are_separate(self):
        summary = summarize([
            closed(),
            {
                "phase": "train",
                "status": "censored_split",
            },
        ])

        self.assertEqual(
            summary["train"]["closed_net_bps"],
            "100.00",
        )
        self.assertEqual(
            summary["train"]["censored_fraction"],
            "0.5",
        )
        self.assertIsNone(
            summary["test"]["closed_net"]
        )

    def test_incomplete_trade_blocks_total(self):
        summary = summarize([
            closed(),
            closed(
                net=None,
                funding="missing_marks",
            ),
        ])["train"]

        self.assertIsNone(summary["closed_net"])
        self.assertEqual(
            summary["fully_priced_closed"], 1
        )

    def test_negative_funding_result_is_retained(self):
        self.assertEqual(
            summarize([
                closed(net="-2")
            ])["train"]["closed_net"],
            "-2",
        )
