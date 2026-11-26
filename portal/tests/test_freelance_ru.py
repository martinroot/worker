import unittest

import freelance_ru


FEED_HTML = """<!doctype html><html><body><div class="task-feed-list">
<article class="task-card">
  <div class="task-card__main">
    <div class="task-card__badges"><span class="task-badge task-badge--all">ВИДНО ВСЕМ</span></div>
    <a class="task-card__title-link" href="/task/view/15628">Тестовый заказ</a>
    <p class="task-card__desc">Краткое описание задачи</p>
    <div class="task-card__chips"><span class="task-chip task-chip--cat">ИИ и Нейросети</span></div>
    <div class="task-card__foot">
      <span class="task-card__foot-item">5 минут назад</span>
      <span class="task-card__foot-item">Не важна</span>
      <span class="task-card__foot-item"><i class="fa fa-comments"></i><strong>3</strong></span>
      <span class="task-card__foot-item"><i class="fa fa-eye"></i>55</span>
    </div>
  </div>
  <div class="task-card__side">
    <div class="task-card__budget"><span class="bold">2 000 ₽</span><span class="cost-unit">/ заказ</span></div>
    <div class="task-card__meta-rows"><span>Срок: 1 день</span></div>
  </div>
</article></div></body></html>"""

DETAIL_HTML = """<!doctype html><html><body><div id="task-page">
<section class="tcard tv-hero">
  <div class="tv-hero__top"><span class="task-badge task-badge--all">ВИДНО ВСЕМ</span><span class="time-meta">5 минут назад</span></div>
  <h1>Тестовый заказ</h1>
  Стартовая строка ТЗ<br><br>Требуется выполнить работу.<br>- Шаг один<br>- Шаг два<br>
  <div class="tv-hero__meta">
    <div class="tv-meta-item"><div class="tv-meta-item__lbl">ГОНОРАР</div><div class="tv-meta-item__val tv-meta-item__val--budget">2 000 ₽ / заказ</div></div>
    <div class="tv-meta-item"><div class="tv-meta-item__lbl">СРОК</div><div class="tv-meta-item__val">1 день</div></div>
    <div class="tv-meta-item"><div class="tv-meta-item__lbl">ОПЫТ</div><div class="tv-meta-item__val">Не важен</div></div>
  </div>
</section>
<section class="tcard tv-detail"><div class="tv-detail__block"><h2>Требуемые навыки</h2><div class="task-card__chips"><span>ИИ и Нейросети</span></div></div></section>
<div class="cust"><div class="cust__name">Заказчик Тестов</div></div>
<a href="/auth/login?return_url=%2Ftask%2Fview%2F15628">Войти и откликнуться</a>
</div></body></html>"""


class FreelanceRuParserTests(unittest.TestCase):
    def test_feed_cards_are_normalized_from_actual_task_card_structure(self):
        cards = freelance_ru.parse_feed_html(FEED_HTML)
        self.assertEqual(len(cards), 1)
        card = cards[0]
        self.assertEqual(card["id"], "15628")
        self.assertEqual(card["title"], "Тестовый заказ")
        self.assertEqual(card["description"], "Краткое описание задачи")
        self.assertEqual(card["category"], "ИИ и Нейросети")
        self.assertEqual(card["price"], 2000)
        self.assertEqual(card["deadline"], "Срок: 1 день")
        self.assertEqual(card["experience"], "Не важна")
        self.assertEqual(card["replies"], 3)
        self.assertEqual(card["url"], "https://freelance.ru/task/view/15628")

    def test_detail_page_returns_full_brief_and_labelled_fields(self):
        detail = freelance_ru.parse_detail_html(DETAIL_HTML)
        self.assertIn("Стартовая строка ТЗ", detail["description"])
        self.assertIn("Шаг один", detail["description"])
        self.assertNotIn("ГОНОРАР", detail["description"])
        self.assertEqual(detail["price"], 2000)
        self.assertEqual(detail["deadline"], "1 день")
        self.assertEqual(detail["experience"], "Не важен")
        self.assertEqual(detail["client"], "Заказчик Тестов")
        self.assertIn("ИИ и Нейросети", detail["skills"])

    def test_profi_ru_project_url_uses_backoffice_order_id(self):
        import bids
        self.assertEqual(bids._project_url("profi_ru", "PR-96051339"),
                         "https://profi.ru/backoffice/n.php?o=96051339")

    def test_bid_queue_uses_freelance_task_url(self):
        import bids
        self.assertEqual(bids._project_url("freelance_ru", "FR-15628"),
                         "https://freelance.ru/task/view/15628")

    def test_detail_pages_are_cached_between_feed_ticks(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        calls=[]
        def fake_fetch(url):
            calls.append(url)
            return FEED_HTML if url==freelance_ru.FEED_URL else DETAIL_HTML
        with TemporaryDirectory() as directory:
            cache=Path(directory)/"freelance.json"
            first=freelance_ru.collect_current_open(fetcher=fake_fetch,cache_path=cache)
            second=freelance_ru.collect_current_open(fetcher=fake_fetch,cache_path=cache)
        detail_url="https://freelance.ru/task/view/15628"
        self.assertEqual(calls.count(detail_url),1)
        self.assertIn("Стартовая строка ТЗ",first["orders"][0]["description"])
        self.assertIn("Стартовая строка ТЗ",second["orders"][0]["description"])

    def test_price_range_uses_lowest_budget_and_negotiated_price_is_unknown(self):
        self.assertEqual(freelance_ru.parse_price("от 2 000 до 5 000 ₽ / заказ"), 2000)
        self.assertIsNone(freelance_ru.parse_price("Обсуждается индивидуально"))

    def test_ingest_contract_uses_source_qualified_freelance_id(self):
        payload = freelance_ru.to_ingest_payload({
            "id": "15628", "title": "Тестовый заказ", "description": "Полное ТЗ",
            "url": "https://freelance.ru/task/view/15628", "price": 2000,
            "client": "Заказчик Тестов", "category": "ИИ и Нейросети", "deadline": "1 день",
        })
        self.assertEqual(payload["source"], "freelance_ru")
        self.assertEqual(payload["external_id"], "FR-15628")
        self.assertEqual(payload["url"], "https://freelance.ru/task/view/15628")
        self.assertEqual(payload["price"], 2000)
        self.assertEqual(payload["currency"], "RUB")


if __name__ == "__main__":
    unittest.main()
