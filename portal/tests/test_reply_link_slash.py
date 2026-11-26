import unittest
import mll_reply


class TestReplyLinks(unittest.TestCase):
    def test_links_end_with_slash(self):
        text = ('Портфолио: https://apimedia.live/portfolio/voice/cinema '
                'https://apimedia.live/portfolio/video/ads/')
        fixed = mll_reply.normalize_reply_links(text)
        self.assertIn('/portfolio/voice/cinema/', fixed)
        self.assertNotIn('/portfolio/voice/cinema ', fixed)
        self.assertIn('/portfolio/video/ads/', fixed)


if __name__ == '__main__':
    unittest.main()
