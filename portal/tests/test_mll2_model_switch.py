# -*- coding: utf-8 -*-
"""Pass2 evaluation must use the fast owner-approved model."""
import unittest

import mll2


class Pass2ModelSwitchTest(unittest.TestCase):
    def test_pass2_model_is_hy4_flash(self):
        settings = mll2.настройки()
        self.assertEqual(settings["model"], "tencent/hy4-flash")
        self.assertEqual(settings["min_score"], 40)

    def test_hy4_flash_is_known_and_priced(self):
        import mll_models
        self.assertTrue(mll_models.valid_model_id("tencent/hy4-flash"))
        self.assertEqual(
            mll_models.price_per_million("tencent/hy4-flash"),
            (0.035, 0.1405),
        )


if __name__ == "__main__":
    unittest.main()
