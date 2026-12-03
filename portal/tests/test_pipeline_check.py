# -*- coding: utf-8 -*-
"""Pipeline status helper must distinguish fresh/stale feed."""
import unittest

import pipeline_check


class FeedAgeTest(unittest.TestCase):
    def test_fresh_feed(self):
        self.assertEqual(pipeline_check.feed_status(45), "OK")

    def test_stale_feed(self):
        self.assertEqual(pipeline_check.feed_status(3600), "STALE")

    def test_heartbeat_status(self):
        self.assertEqual(pipeline_check.heartbeat_status(20), "OK")
        self.assertEqual(pipeline_check.heartbeat_status(300), "STALE")


if __name__ == "__main__":
    unittest.main()
