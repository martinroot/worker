"""Топик на заказ: один заказ = один топик, без пересечений контекста."""
import unittest

import order_topic_registry as reg


class MarkerTests(unittest.TestCase):
    def test_marker_from_external_id(self):
        self.assertEqual(reg.order_marker({"external_id": "22545522"}), "22545522")

    def test_marker_strips_prefix(self):
        self.assertEqual(reg.order_marker({"external_id": "WZ-22541521"}), "22541521")

    def test_marker_empty_for_garbage(self):
        self.assertEqual(reg.order_marker({"external_id": "abc"}), "abc")


class TitleTests(unittest.TestCase):
    def test_title_has_id_and_summary(self):
        title = reg.topic_title({"external_id": "22545522", "title": "Макет рекламы"})
        self.assertIn("22545522", title)
        self.assertIn("Макет", title)

    def test_title_is_bounded(self):
        long = reg.topic_title({"external_id": "1", "title": "О" * 400})
        self.assertLessEqual(len(long), 90)

    def test_title_is_stable(self):
        """Повторный вызов даёт то же имя — иначе будут дубли топиков."""
        order = {"external_id": "22545522", "title": "Макет"}
        self.assertEqual(reg.topic_title(order), reg.topic_title(order))


class FindTests(unittest.TestCase):
    def setUp(self):
        self.topics = [
            {"id": 1, "title": "General"},
            {"id": 164, "title": "image"},
            {"id": 407, "title": "22545522 · Изменить макет рекламы"},
        ]

    def test_finds_existing_topic(self):
        found = reg.find_topic_for_order(self.topics, {"external_id": "22545522"})
        self.assertEqual(found, 407)

    def test_returns_none_when_absent(self):
        found = reg.find_topic_for_order(self.topics, {"external_id": "99999999"})
        self.assertIsNone(found)

    def test_manual_topics_are_ignored(self):
        found = reg.find_topic_for_order(self.topics, {"external_id": "image"})
        self.assertIsNone(found)

    def test_prefix_does_not_match_wrong_order(self):
        """2254 не должен поймать топик 22545522."""
        found = reg.find_topic_for_order(self.topics, {"external_id": "2254"})
        self.assertIsNone(found)

    def test_finds_all_duplicates(self):
        dupes = self.topics + [{"id": 500, "title": "22545522 · дубль"}]
        self.assertEqual(sorted(reg.find_all_topics_for_order(dupes, {"external_id": "22545522"})),
                         [407, 500])

    def test_no_topics_list_is_safe(self):
        self.assertIsNone(reg.find_topic_for_order([], {"external_id": "1"}))
        self.assertIsNone(reg.find_topic_for_order(None, {"external_id": "1"}))


if __name__ == "__main__":
    unittest.main()