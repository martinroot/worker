"""Ворот 4 (постановка) требует живого Dagi: /api/health должен отвечать 200."""
import unittest
import urllib.request
from pathlib import Path


def _token() -> str:
    for line in Path(r"C:\Users\Administrator\jobsy\.env").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("DAGI_WEB_TOKEN="):
            return line.split("=", 1)[1].strip().strip('"')
    return ""


class DagiHealthTests(unittest.TestCase):
    def test_health_200(self):
        req = urllib.request.Request(
            "http://localhost:8791/api/health",
            headers={"Authorization": "Bearer " + _token()})
        body = urllib.request.urlopen(req, timeout=30).read().decode()
        self.assertIn('"healthy": true', body)


if __name__ == "__main__":
    unittest.main()
