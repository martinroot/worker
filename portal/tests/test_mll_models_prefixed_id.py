"""Матчер ID модели не должен принимать выдуманный префикс биржи.

17.11: Pass 2 встал на паре Insolvo. Модель вернула id как «Insolvo:938003»,
а в базе external_id = «938003». Матчер ξζэ#EXT suffix после «-», двоеточие не
разбирал и падал с «missing ids» на КАЖДОМ прогоне — очередь white не
двигалась, тред крутился в цикле ошибок.

Правило: если модель приписала префикс биржи через «:», сопоставляем по
уникальному хвосту, но НИКОГДА не выдумываем ID, которого не было в запросе.
"""
import unittest

import mll_models


class SourcePrefixedIdTests(unittest.TestCase):
    def test_prefixed_id_maps_to_bare_expected_id(self):
        pairs = [{"id": "Insolvo:938003", "score": 80}]
        mapped = mll_models.match_batch_results(["938003"], pairs)
        self.assertIn("938003", mapped)

    def test_case_insensitive_prefix(self):
        mapped = mll_models.match_batch_results(["938003"], [{"id": "insolvo:938003"}])
        self.assertIn("938003", mapped)

    def test_dash_prefixed_id_still_maps(self):
        mapped = mll_models.match_batch_results(["FR-15628"], [{"id": "FR-15628"}])
        self.assertIn("FR-15628", mapped)

    def test_bare_id_still_maps(self):
        mapped = mll_models.match_batch_results(["938003"], [{"id": "938003"}])
        self.assertIn("938003", mapped)

    def test_unknown_id_is_still_rejected(self):
        with self.assertRaises(ValueError):
            mll_models.match_batch_results(["938003"], [{"id": "KZ-777"}])

    def test_ambiguous_tail_is_rejected_not_guessed(self):
        # Два ожидаемых ID с одинаковым хвостом — префикс не должен решать.
        with self.assertRaises(ValueError):
            mll_models.match_batch_results(
                ["938003", "1938003"], [{"id": "Insolvo:938003"}])

    def test_parse_batch_array_accepts_prefixed_ids(self):
        text = '[{"id":"Insolvo:938003","v":"ok"}]'
        pairs = mll_models.parse_batch_array(text, ["938003"])
        self.assertEqual(pairs[0]["id"], "Insolvo:938003")


if __name__ == "__main__":
    unittest.main()