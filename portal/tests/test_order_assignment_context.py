"""The assignment dialog retrieves the untruncated brief only on demand."""
import unittest
from unittest.mock import patch

import orders_view


class AssignmentContextTests(unittest.TestCase):
    @patch.object(orders_view, "_кэш", return_value={"12345": {"title": "Long task", "тз": "x" * 1200, "url": "https://example.test/task"}})
    def test_returns_full_cached_brief_without_list_truncation(self, cache):
        result = orders_view.контекст_заказа("12345")
        self.assertEqual(len(result["description"]), 1200)
        self.assertEqual(result["title"], "Long task")
        self.assertEqual(result["url"], "https://example.test/task")

    def test_rejects_non_numeric_external_id(self):
        with self.assertRaises(KeyError):
            orders_view.контекст_заказа("../../registry.db")


if __name__ == "__main__":
    unittest.main()
