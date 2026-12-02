# -*- coding: utf-8 -*-
"""The owner's local feed tab must survive CDP tab cleanup."""
import unittest

import tabs_http


class LocalFeedTabTest(unittest.TestCase):
    def test_local_feed_is_allowed(self):
        self.assertTrue(tabs_http._локальная_лента("http://127.0.0.1:8701/"))
        self.assertTrue(tabs_http._локальная_лента(
            "http://127.0.0.1:8701/orders?state=all&monitor=1"))

    def test_other_local_pages_are_not_feed(self):
        self.assertFalse(tabs_http._локальная_лента("http://127.0.0.1:8701/mll"))
        self.assertFalse(tabs_http._локальная_лента(
            "https://client.work-zilla.com/freelancer"))


if __name__ == "__main__":
    unittest.main()
