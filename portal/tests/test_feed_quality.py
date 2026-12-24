# -*- coding: utf-8 -*-
"""Fast-feed quality gate: keep junk in DB, do not publish it to Telegram."""
import unittest

import feed_quality


class FeedQualityTest(unittest.TestCase):
    def test_adequate_cards_pass(self):
        good = [
            {"title": "Написать текст отзыва", "description": "Нужен честный отзыв о сервисе"},
            {"title": "Сделать картинки для поста", "description": "Нужны изображения по референсу"},
            {"title": "Опубликовать на Яндекс", "description": "Отзыв на сайте компании"},
        ]
        for card in good:
            ok, _ = feed_quality.оценка(card, good=[], bad=[])
            self.assertTrue(ok, card)

    def test_junk_cards_are_rejected_with_reason(self):
        bad = [
            ({"title": "Принять звонок", "description": "Нужен звонок по задаче"}, "телефон_звонок"),
            ({"title": "Новичкам для рейтинга", "description": "Подниму рейтинг"}, "накрутка_рейтинг"),
            ({"title": "Оформить карту", "description": "Дебетовая карта по ссылке"}, "карты_платежи"),
            ({"title": "Видео отзыв", "description": "Снять видео с лицом в кадре"}, "физ_видео"),
            ({"title": "Простое задание", "description": "Легко"}, "мусорная_формулировка"),
        ]
        for card, reason in bad:
            ok, got = feed_quality.оценка(card, good=[], bad=[])
            self.assertFalse(ok, card)
            self.assertEqual(got, reason)

    def test_apps_and_marketplaces_are_rejected(self):
        for title in (
            "Установить по qr-коду 4 приложений",
            "В Google Play для Кеша VPN",
            "Комментарии на Авито",
            "WB_Крем от черных точек",
        ):
            ok, reason = feed_quality.оценка({"title": title, "description": ""}, good=[], bad=[])
            self.assertFalse(ok, (title, reason))

    def test_new_bad_patterns_are_rejected(self):
        for title in (
            "Сделать карту альфабанка",
            "Задание для всех, выполняется за несколько часов — заказать карту",
            "Оставить обратную связь: проложите маршрут по ссылке",
            "Поактивничать на Яндекс картах",
            "Подписаться на Яндекс Плюс по промокоду бесплатно на 45 дней",
            "Сделать выкуп 6 товаров на озон",
        ):
            ok, reason = feed_quality.оценка({"title": title, "description": title}, good=[], bad=[])
            self.assertFalse(ok, (title, reason))

    def test_yandex_accounts_and_map_reviews_are_removed(self):
        for title in (
            "Войти в аккаунт Яндекс и оставить отзыв",
            "Отзыв на Яндекс Картах",
            "Оставить отзыв в Google Maps",
            "Отзыв на 2ГИС",
            "Подписаться на Яндекс Плюс",
        ):
            ok, reason = feed_quality.оценка({"title": title, "description": title},
                                             good=[], bad=[])
            self.assertFalse(ok, (title, reason))
