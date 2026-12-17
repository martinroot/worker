import unittest
from unittest.mock import patch

import mll_filter
import mll2


class OrderQualityPromptTests(unittest.TestCase):
    def test_pass1_whitelist_is_advisory_and_client_account_access_is_not_junk(self):
        prompt=mll_filter.build_batch_prompt(
            [{'external_id':'WZ-1','title':'Настроить CRM','description':'В аккаунте компании','price':6000}],
            'scam, account sale', 'web development, bots')
        self.assertIn('белый список — закрытый перечень',prompt.lower())
        self.assertIn('только если заказ явно относится',prompt.lower())
        self.assertIn('клиентскому аккаунту',prompt.lower())
        self.assertIn('необходимость доступа сама по себе не основание для junk',prompt.lower())
        self.assertIn('только если заказ явно просит',prompt.lower())

    def test_yandex_gate_keeps_only_review_cards(self):
        card = {"title": "Оставить отзыв на Яндекс.Картах", "description": "Нужно 5 отзывов"}
        self.assertFalse(mll_filter.только_яндекс_отзыв(card))
        self.assertFalse(mll_filter.только_яндекс_отзыв(
            {"title": "Скрипт на PHP", "description": "Разработка"}))
        self.assertFalse(mll_filter.только_яндекс_отзыв(
            {"title": "Отзыв на Авито", "description": "Отзывы продавцу"}))
        self.assertTrue(mll_filter.отзывная_задача(
            {"title": "Разместить отзыв на сайте", "description": "Отзовик"}))
        self.assertTrue(mll_filter.отзывная_задача(
            {"title": "Нужен отзыв на страховую компанию", "description": "СОГАЗ"}))

    def test_simple_review_surfaces_are_selected(self):
        good = [
            {"title": "Разместить отзыв на Отзовик", "description": "Готовый текст"},
            {"title": "Отзыв на сайте компании", "description": "По инструкции"},
            {"title": "Нужен отзыв на Банки.ру", "description": "Честный отзыв"},
            {"title": "Отзыв о клинике", "description": "На сайте"},
        ]
        bad = [
            {"title": "Оставить отзыв на Яндекс.Картах", "description": "Нужна авторизация"},
            {"title": "Опубликовать на Яндекс", "description": "Отзыв организации"},
            {"title": "Google карты", "description": "Разместить отзыв"},
            {"title": "Отзыв на Авито", "description": "С мужского аккаунта"},
        ]
        for card in good:
            self.assertTrue(mll_filter.отзывная_задача(card), card)
        for card in bad:
            self.assertFalse(mll_filter.отзывная_задача(card), card)

    def test_off_topic_verdict_skips_model(self):
        with patch.object(mll_filter, 'вызвать') as call:
            result = mll_filter.вердикт({"title": "Карточки Wildberries", "description": "Оформление"})
        self.assertEqual(result["вердикт"], "junk")
        call.assert_not_called()

    def test_pass2_keeps_missing_scope_access_and_materials_as_questions(self):
        prompt=mll2.build_score_prompt(
            [{'external_id':'FL-1','title':'Баннер для сайта','description':'Для главной','price':150000}],70)
        self.assertIn('не снижай score только из-за отсутствия',prompt.lower())
        self.assertIn('перенеси недостающее в questions',prompt.lower())
        self.assertIn('материалов, доступов, бюджета и деталей',prompt.lower())
        self.assertNotIn('доступы/материалы заказчика обязательны',mll2.ПРОМПТ_СИСТЕМА.lower())


if __name__=='__main__': unittest.main()
