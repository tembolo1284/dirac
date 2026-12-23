import copy
import unittest

from dirac_research.review_gate import assess


class ReviewGateTests(unittest.TestCase):
    def setUp(self):
        self.policy = {
            "min_closed_per_phase": 5,
            "max_censored_fraction": "0.1",
            "min_closed_net_bps": "2",
        }
        item = {
            "closed": 5,
            "fully_priced_closed": 5,
            "censored_fraction": "0",
            "closed_net_bps": "3",
        }
        self.summary = {
            "train": copy.deepcopy(item),
            "test": copy.deepcopy(item),
        }

    def test_historical_pass_is_not_execution_permission(self):
        result = assess(
            self.summary, self.policy
        )
        self.assertEqual(
            result["status"],
            "historical_review_pass",
        )
        self.assertFalse(
            result["execution_authorized"]
        )

    def test_weak_test_phase_rejected_despite_strong_training(self):
        self.summary["test"][
            "closed_net_bps"
        ] = "-1"

        self.assertIn(
            "test:net_below_hurdle",
            assess(
                self.summary, self.policy
            )["reasons"],
        )

    def test_incomplete_and_censored_reasons_retained(self):
        self.summary["test"].update(
            fully_priced_closed=4,
            closed_net_bps=None,
            censored_fraction="0.5",
        )
        reasons = assess(
            self.summary, self.policy
        )["reasons"]

        for reason in (
            "incomplete_funding",
            "net_unavailable",
            "excess_censoring",
        ):
            self.assertIn(
                "test:" + reason, reasons
            )
