import unittest
from decimal import Decimal

import tile_estimate as T


class TileEstimateTests(unittest.TestCase):
    def test_floor_grid_and_waste(self):
        result = T.calculate("Пол 4×3 м, плитка 60×60 см")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["surface_m2"], Decimal("12"))
        self.assertEqual((result["columns"], result["rows"]), (7, 5))
        self.assertEqual(result["tile_count"], 35)
        self.assertEqual(result["needed_with_waste"], 39)

    def test_units_in_mm_and_reversed_order(self):
        result = T.calculate("Плитка 600×300 мм; поверхность 2,4×1,8 м")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["surface_m2"], Decimal("4.32"))
        self.assertEqual((result["columns"], result["rows"]), (4, 6))

    def test_context_labels_disambiguate(self):
        result = T.calculate("Раскладка плитки на пол 4×3 м под плитку 60×60 см")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["surface_m2"], Decimal("12"))

    def test_multiple_surfaces_and_material_price(self):
        result = T.calculate("Пол 4×3 м, стены 2,5×2,4 м, плитка 60×60 см, цена 2 500 ₽/м²")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["surface_count"], 2)
        self.assertEqual(result["surface_m2"], Decimal("18.0"))
        self.assertEqual(result["material_total"], Decimal("54900"))
        self.assertIn("54 900", result["report"])

    def test_photo_only_asks_for_scale(self):
        result = T.calculate("Прикрепил фото ванной, хочу понять расход плитки")
        self.assertFalse(result["ok"])
        self.assertIn("Расчёт по изображению не выполняется", result["question"])

    def test_one_pair_requires_clarification(self):
        result = T.calculate("Пол 4×3 м")
        self.assertFalse(result["ok"])
        self.assertTrue(result["missing"])

    def test_tile_dimensions_in_millimetres_are_not_scaled_as_metres(self):
        result = T.calculate("Поверхность 1×1 м, плитка 300×300 мм")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["tile_count"], 16)


if __name__ == "__main__":
    unittest.main()
