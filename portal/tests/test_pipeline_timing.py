"""TDD: ускорение конвейера — задержки ≤10с между итерациями."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pipeline_timing as pt


class TestPipelineTiming(unittest.TestCase):
    def test_01_limits(self):
        t = pt.TIMING
        self.assertLessEqual(t['parser_ms'], 10_000)
        self.assertLessEqual(t['details_s'], 10)
        self.assertLessEqual(t['mll1_s'], 10)
        self.assertLessEqual(t['mll2_s'], 10)

    def test_02_full_pipeline_under_one_minute(self):
        self.assertLessEqual(pt.worst_case_seconds(), 60)

    def test_03_parser_step_is_env_overridable(self):
        v = pt.parser_step_ms(env={'PARSER_STEP_MS': '5000'})
        self.assertEqual(v, 5000)

    def test_04_parser_step_clamped(self):
        v = pt.parser_step_ms(env={'PARSER_STEP_MS': '999999'})
        self.assertEqual(v, 10_000)


if __name__ == '__main__':
    unittest.main()
