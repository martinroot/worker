"""TDD: неопределённый результат отклика диагностируем, а не теряем."""
import unittest

import workzilla_response_contract as c


class TestUncertainDiagnostics(unittest.TestCase):
    def test_send_catch_keeps_accept_and_submitted_flag(self):
        out = c.classify_send_exception()
        self.assertEqual(out['status'], 'uncertain')
        self.assertTrue(out['submitted'])
        self.assertEqual(out['accept'], None)
        self.assertEqual(out['reason'], 'send_attempt_exception')

    def test_accept_zero_without_readback_is_not_proven(self):
        self.assertFalse(c.is_accepted(0, False))
        self.assertTrue(c.is_accepted(0, True))

    def test_uncertain_result_has_diagnostic_reason(self):
        out = c.uncertain(0, False, 'readback_failed')
        self.assertEqual(out['status'], 'uncertain')
        self.assertEqual(out['reason'], 'readback_failed')
        self.assertEqual(out['accept'], 0)


if __name__ == '__main__':
    unittest.main()
