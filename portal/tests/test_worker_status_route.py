"""The public status API is read-only, no-store, and does not leak failures."""
import json
import unittest
from unittest.mock import patch

import app


class WorkerStatusRouteTests(unittest.TestCase):
    def test_status_route_is_registered_and_returns_redacted_payload(self):
        self.assertTrue(any(getattr(route, "path", None) == "/api/worker/status"
                            for route in app.app.routes))
        with patch("worker_status.public_status", return_value={"modules": {}, "activity": []}):
            response = app.api_worker_public_status()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("cache-control"), "no-store")
        self.assertEqual(json.loads(response.body), {"modules": {}, "activity": []})

    def test_status_failure_does_not_return_exception_text(self):
        with patch("worker_status.public_status", side_effect=RuntimeError("PRIVATE_DETAIL")):
            response = app.api_worker_public_status()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(b"PRIVATE_DETAIL", response.body)
        self.assertEqual(json.loads(response.body), {"error": "public status unavailable"})


if __name__ == "__main__":
    unittest.main()
