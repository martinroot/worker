import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import runner


class TileRunnerTests(unittest.TestCase):
    def test_completes_with_deterministic_report_without_llm(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "out").mkdir()
            od = {
                "slug": "tile-estimate",
                "agent": "G7610",
                "title": "Смета плитки",
                "description": "Пол 4×3 м, плитка 60×60 см",
            }
            state = {"number": "TEST-1", "history": []}
            with patch.object(runner.E, "save_state") as save, \
                 patch.object(runner.E, "update_orders_status") as update, \
                 patch.object(runner.E, "get_state", return_value={"status": "done"}), \
                 patch.object(runner.E, "log_line"), \
                 patch.object(runner, "report_task") as report, \
                 patch.object(runner, "record_outcome") as outcome:
                result = runner.run_tile_estimate("TEST-1", od, state, work)
            self.assertEqual(result["status"], "done")
            saved = save.call_args.args[1]
            self.assertEqual(saved["quality"], "pass")
            self.assertIn("39 шт.", saved["final"])
            update.assert_called_once_with("TEST-1", "done")
            report.assert_called_once()
            outcome.assert_called_once()
            self.assertTrue((work / "out" / "tile-estimate.txt").exists())

    def test_missing_dimensions_requests_info_instead_of_guessing(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "out").mkdir()
            od = {"slug": "tile-estimate", "agent": "G7610", "title": "Расчёт по фото", "description": "Фото ванной"}
            state = {"number": "TEST-2", "history": []}
            with patch.object(runner.E, "save_state") as save, \
                 patch.object(runner.E, "get_state", return_value={"status": "needinfo"}), \
                 patch.object(runner.E, "update_orders_status") as update, \
                 patch.object(runner.E, "log_line"), \
                 patch.object(runner, "report_task"), \
                 patch.object(runner, "record_outcome"):
                result = runner.run_tile_estimate("TEST-2", od, state, work)
            self.assertEqual(result["status"], "needinfo")
            self.assertIn("Расчёт по изображению не выполняется", save.call_args.args[1]["clarify_question"])
            update.assert_not_called()


if __name__ == "__main__":
    unittest.main()
