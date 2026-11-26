import unittest
from unittest.mock import patch

import customer_store


class _Cursor:
    def __init__(self):
        self.sql = []
        self.current = None

    def execute(self, sql, params=None):
        self.sql.append((sql, params))
        normalized = sql.lower()
        if "select id from marketplace_customers" in normalized:
            self.current = {"id": 42}
        elif "select id from market_projects" in normalized:
            self.current = {"id": 7}
        else:
            self.current = None
        return 1

    def fetchone(self):
        return self.current

    def close(self):
        pass


class _Connection:
    def __init__(self):
        self.cur = _Cursor()
        self.committed = False
        self.closed = False

    def cursor(self, *args):
        return self.cur

    def commit(self):
        self.committed = True

    def close(self):
        self.closed = True


class CustomerStoreTests(unittest.TestCase):
    def test_normalizer_keeps_only_safe_public_profile_fields(self):
        profile = {
            "external_customer_id": "buyer-17",
            "profile_url": "https://kwork.ru/user/buyer-17?session=secret",
            "public_name": "Public buyer",
            "rating": 4.8,
            "review_count": 12,
            "completed_count": 9,
            "verified": True,
            "registered_at": "2024-02-01",
            "email": "private@example.test",
            "phone": "+79990000000",
            "password": "do-not-store",
        }
        normalized = customer_store.normalize_customer_profile("kwork", profile)
        self.assertEqual(normalized["source_customer_id"], "buyer-17")
        self.assertEqual(normalized["profile_url"], "https://kwork.ru/user/buyer-17")
        self.assertEqual(normalized["review_count"], 12)
        for forbidden in ("email", "phone", "password"):
            self.assertNotIn(forbidden, normalized)

    def test_name_only_profile_is_not_used_as_customer_identity(self):
        self.assertIsNone(customer_store.normalize_customer_profile(
            "freelance_ru", {"public_name": "Same display name"}))

    def test_store_upserts_by_source_identity_and_links_project(self):
        profile = {
            "external_customer_id": "buyer-17",
            "profile_url": "https://kwork.ru/user/buyer-17",
            "rating": 4.8,
            "review_count": 12,
            "verified": True,
        }
        connection = _Connection()
        with patch.object(customer_store, "init_db"), \
             patch.object(customer_store, "_connect", return_value=connection):
            result = customer_store.store_for_project("kwork", "KW-12345", profile)
        sql = "\n".join(statement for statement, _params in connection.cur.sql).lower()
        self.assertEqual(result, 42)
        self.assertIn("on duplicate key update", sql)
        self.assertIn("market_project_customers", sql)
        self.assertTrue(connection.committed)
        self.assertTrue(connection.closed)

    def test_normalizer_keeps_public_posted_project_and_hire_rate_metrics(self):
        normalized = customer_store.normalize_customer_profile("kwork", {
            "external_customer_id": "buyer-17",
            "projects_posted": 44,
            "hire_rate_percent": 77,
        })
        self.assertEqual(normalized["projects_posted"], 44)
        self.assertEqual(normalized["hire_rate_percent"], 77)

    def test_risk_score_is_null_or_integer_one_through_ten(self):
        good = customer_store.normalize_customer_profile("kwork", {
            "external_customer_id": "buyer-17", "customer_risk_score": 10,
            "risk_confidence": "high", "risk_reasons": ["repeated_off_platform_payment"],
        })
        self.assertEqual(good["customer_risk_score"], 10)
        with self.assertRaisesRegex(ValueError, "customer_risk_score"):
            customer_store.normalize_customer_profile("kwork", {
                "external_customer_id": "buyer-17", "customer_risk_score": 11,
            })


    def test_update_project_risk_initializes_schema_before_account_update(self):
        connection = _Connection()
        connection.cur.rowcount = 1
        with (
            patch.object(customer_store, "init_db") as init_db,
            patch.object(customer_store, "_connect", return_value=connection),
        ):
            updated = customer_store.update_project_risk(7, 8, "medium", ["off_platform_payment_request"])
        self.assertTrue(updated)
        init_db.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
