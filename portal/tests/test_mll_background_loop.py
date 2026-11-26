import unittest

import app


class MllBackgroundLoopTests(unittest.TestCase):
    def test_ascii_console_message_is_safe_for_legacy_task_encoding(self):
        rendered=app._ascii_console_text('mll: оценено 12, junk 3')
        self.assertTrue(rendered.isascii())
        self.assertIn('12',rendered)

    def test_pass1_drain_skips_interval_sleep_while_queue_has_work(self):
        self.assertEqual(app._mll1_sleep_seconds({'оценено':30},1),0)
        self.assertEqual(app._mll1_sleep_seconds({'оценено':0},1),60)


if __name__=='__main__': unittest.main()
