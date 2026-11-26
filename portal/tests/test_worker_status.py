"""Public Worker.Skin status is module health, not exchange/order activity."""
import json
import unittest

from worker_status import build_public_status


class PublicWorkerStatusTests(unittest.TestCase):
    def test_source_neutral_project_modules_and_current_activity(self):
        checked = "2026-11-09T16:30:00Z"
        data = build_public_status(
            ports={3001: True, 8000: True, 8701: True, 8789: False, 8791: False, 9222: False},
            template_count=3,
            generated_at=checked,
        )
        self.assertEqual(set(data["modules"]), {
            "antidetect", "sandbox", "intake", "communication", "dagi", "orchestration", "delivery"
        })
        self.assertNotIn("feeds", data)
        self.assertEqual(data["modules"]["intake"]["state"], "online")
        self.assertEqual(data["modules"]["communication"]["state"], "partial")
        self.assertEqual(data["modules"]["dagi"]["template_count"], 3)
        self.assertEqual(data["modules"]["orchestration"]["state"], "partial")
        self.assertEqual(data["checked_at"], checked)
        self.assertTrue(data["activity"])
        self.assertTrue(all(set(event) == {"at", "module", "label", "state"} for event in data["activity"]))
        self.assertTrue(all(event["at"] == checked for event in data["activity"]))

    def test_no_exchange_names_order_ids_titles_or_messages_are_public(self):
        data = build_public_status(
            ports={8000: True}, template_count=3,
            generated_at="2026-11-09T16:30:00Z",
        )
        payload = json.dumps(data, ensure_ascii=False).lower()
        for hidden in ("workzilla", "kwork", "insolvo", "fiverr", "freelance",
                       "order-secret", "private-title", "customer message"):
            self.assertNotIn(hidden, payload)

    def test_status_failure_returns_partial_when_some_prerequisites_are_up(self):
        data = build_public_status(
            ports={8000: True, 8701: False, 8791: False, 9222: False},
            generated_at="2026-11-09T16:30:00Z",
        )
        self.assertEqual(data["modules"]["communication"]["state"], "partial")
        self.assertEqual(data["modules"]["orchestration"]["state"], "partial")
        self.assertEqual(data["modules"]["delivery"]["state"], "partial")


if __name__ == "__main__":
    unittest.main()
