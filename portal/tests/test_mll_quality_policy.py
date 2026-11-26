import unittest

import mll_filter
import mll2


class OrderQualityPromptTests(unittest.TestCase):
    def test_pass1_whitelist_is_advisory_and_client_account_access_is_not_junk(self):
        prompt=mll_filter.build_batch_prompt(
            [{'external_id':'WZ-1','title':'Настроить CRM','description':'В аккаунте компании','price':6000}],
            'scam, account sale', 'web development, bots')
        self.assertIn('белый список — примеры, а не закрытый перечень',prompt.lower())
        self.assertIn('клиентскому аккаунту',prompt.lower())
        self.assertIn('необходимость доступа сама по себе не основание для junk',prompt.lower())
        self.assertIn('только если заказ явно просит',prompt.lower())

    def test_pass2_keeps_missing_scope_access_and_materials_as_questions(self):
        prompt=mll2.build_score_prompt(
            [{'external_id':'FL-1','title':'Баннер для сайта','description':'Для главной','price':150000}],70)
        self.assertIn('не снижай score только из-за отсутствия',prompt.lower())
        self.assertIn('перенеси недостающее в questions',prompt.lower())
        self.assertIn('материалов, доступов, бюджета и деталей',prompt.lower())
        self.assertNotIn('доступы/материалы заказчика обязательны',mll2.ПРОМПТ_СИСТЕМА.lower())


if __name__=='__main__': unittest.main()
