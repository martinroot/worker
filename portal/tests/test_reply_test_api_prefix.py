import unittest
import reply_test_page


class TestReplyTestApiPrefix(unittest.TestCase):
    def test_fetch_uses_portal_prefix(self):
        h = reply_test_page.страница()
        self.assertIn("location.pathname.startsWith('/portal/')", h)
        self.assertIn("apiPrefix+'/api/reply-test/run'", h)
        self.assertIn("apiPrefix+'/api/reply-test/fix-prompt'", h)


if __name__ == '__main__':
    unittest.main()
