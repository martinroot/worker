"""Подбор шаблона по смыслу заказа — из базы каталога.

Владелец: «скилы в базу, саму сессию в базу и базу как шаблон для выполнения
заказов в каталог». Значит шаблон должен находиться по тексту заказа, иначе
каталог бесполезен: владелец не будет выбирать шаблон руками.
"""
import unittest
from unittest.mock import patch

import profile_graduation as pg
import start_order

CATALOG = [
    {"name": "video-shorts", "title": "Монтаж видео / Shorts", "kind": "video",
     "keywords": "ролик, шортс, shorts, видео, монтаж, 9:16, вертикальный, "
                 "reels, рилс, нарезка, реверс, цветокор, звук, музыка"},
    {"name": "flyer-blackfriday", "title": "Листовки", "kind": "design",
     "keywords": "листовка, флаер, Черная пятница, акция, А4, печать"},
    {"name": "insta-packaging", "title": "Упаковка Instagram", "kind": "design",
     "keywords": "упаковка, инстаграм, профиль, шапка, визуал"},
]


class MatchTests(unittest.TestCase):
    def setUp(self):
        self.p = patch.object(pg, "_catalog", return_value=CATALOG)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_video_orders(self):
        for text in ("Смонтировать 8 вертикальных роликов",
                     "Нужен шортс для ютуба",
                     "Сделать рилс из видео",
                     "Нарезать видео 9:16",
                     "Отредактировать видео с реверсом"):
            self.assertEqual(pg.match_template(text, ""), "video-shorts", text)

    def test_design_orders(self):
        self.assertEqual(pg.match_template("Создать листовку А4", ""),
                         "flyer-blackfriday")
        self.assertEqual(pg.match_template("Упаковать страницу в инстаграм", ""),
                         "insta-packaging")

    def test_no_false_positive_on_preposition(self):
        """«Нарезать» не должно ловиться предлогом «на» из другого шаблона."""
        self.assertNotEqual(pg.match_template("Сделать парсер на python", ""),
                            "video-shorts")

    def test_unknown_order_returns_empty(self):
        self.assertEqual(pg.match_template("Выгулять собаку", ""), "")

    def test_word_forms_match(self):
        """«листовка» в ключах должна находить «листовку» в заказе."""
        self.assertEqual(pg.match_template("Сделать листовку для акции", ""),
                         "flyer-blackfriday")

    def test_pick_template_uses_catalog(self):
        with patch.object(start_order, "pick_template",
                          wraps=start_order.pick_template) as m:
            got = start_order.pick_template("Смонтировать ролики", "")
        self.assertEqual(got, "video-shorts")
        self.assertTrue(m.called)


if __name__ == "__main__":
    unittest.main()