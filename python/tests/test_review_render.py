import unittest

from dirac_research.review_render import render
from dirac_research.review_summary import summarize


class ReviewRenderTests(unittest.TestCase):
    def test_missing_net_is_visible_and_output_is_deterministic(self):
        report = {
            "symbol": "BTCUSDT",
            "status": "rejected",
            "scenarios": [{
                "name": "base",
                "summary": summarize([]),
                "review": {
                    "reasons": [
                        "test:net_unavailable"
                    ]
                },
            }],
        }

        text = render(report)

        self.assertEqual(text, render(report))
        self.assertIn("unavailable", text)
        self.assertIn(
            "test:net_unavailable", text
        )
        self.assertIn(
            "not portfolio return", text
        )
