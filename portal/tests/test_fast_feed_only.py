# -*- coding: utf-8 -*-
"""Fast-feed-only mode: legacy templates/scoring/detailed execution are off."""
import unittest

import fast_feed
import tg_notify


class FastFeedOnlyTest(unittest.TestCase):
    def test_legacy_pipeline_is_disabled(self):
        self.assertFalse(fast_feed.legacy_enabled())

    def test_scored_cards_are_not_published(self):
        self.assertFalse(tg_notify.послать_ready(
            {"source": "workzilla", "external_id": "1", "title": "Тест"},
            {"score": 75}))


if __name__ == "__main__":
    unittest.main()
