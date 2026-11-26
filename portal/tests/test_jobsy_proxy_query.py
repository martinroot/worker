"""The portal proxy must preserve query parameters used by Jobsy APIs."""
import unittest

import app


class JobsyProxyQueryTests(unittest.TestCase):
    def test_proxy_url_keeps_encoded_query_string(self):
        url = app.jobsy_proxy_url("api/template-chats", "slug=seo-site-text&limit=9")
        self.assertEqual(url, "http://127.0.0.1:8000/api/template-chats?slug=seo-site-text&limit=9")


if __name__ == "__main__":
    unittest.main()
