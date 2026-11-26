"""ID, сопоставленный по хвосту, должен trở thành规范ным для валидатора.

17.11, вторая половина того же баг: match_batch_results уже сопоставлял
«Insolvo-937991» → «937991», но сам item оставался с id «Insolvo-937991»,
и validate_pass2_item падал с «Pass 2 id mismatch» — снова без записи в БД.
"""
import unittest

import mll_models


class CanonicalIdTests(unittest.TestCase):
    def test_mapped_item_gets_the_canonical_expected_id(self):
        pairs = [{"id": "Insolvo-937991", "score": 50, "verdict": "reject"}]
        mapped = mll_models.match_batch_results(["937991"], pairs)
        self.assertEqual(mapped["937991"]["id"], "937991")

    def test_mapped_item_passes_pass2_validation(self):
        pairs = [{"id": "Insolvo:938003", "score": 80, "verdict": "ready",
                  "reply_draft": "Здравствуйте! Готов сделать сайт магазина одежды по вашему ТЗ.",
                  "customer_risk_score": None,
                  "customer_risk_confidence": "unknown",
                  "customer_risk_reasons": ["insufficient_public_data"]}]
        mapped = mll_models.match_batch_results(["938003"], pairs)
        validated = mll_models.validate_pass2_item(mapped["938003"], "938003")
        self.assertEqual(validated.get("id"), "938003")

    def test_exact_match_is_left_untouched(self):
        pairs = [{"id": "FR-1", "score": 10, "verdict": "reject"}]
        mapped = mll_models.match_batch_results(["FR-1"], pairs)
        self.assertIs(mapped["FR-1"], pairs[0])

    def test_input_list_is_not_mutated(self):
        pairs = [{"id": "Insolvo-1", "score": 10, "verdict": "reject"}]
        mll_models.match_batch_results(["1"], pairs)
        self.assertEqual(pairs[0]["id"], "Insolvo-1")


if __name__ == "__main__":
    unittest.main()