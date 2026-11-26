import unittest
from unittest.mock import patch

import cycle


class StopLoop(BaseException):
    pass


class CycleResponseModeTests(unittest.TestCase):
    def test_search_tick_aborts_before_next_connector_when_mode_changes(self):
        with patch.object(cycle, "режим_и_фокус", side_effect=[("search", ""), ("respond", "22512345")]), \
             patch.object(cycle, "exchange_enabled", return_value=False), \
             patch.object(cycle, "poll_freelance_ru", return_value=0), \
             patch.object(cycle, "poll_profi_ru") as profi, \
             patch.object(cycle, "poll_insolvo") as insolvo, \
             patch.object(cycle.subprocess, "run", side_effect=AssertionError("network must be mocked")), \
             patch.object(cycle, "журнал"):
            cycle.тик_поиска()
        profi.assert_not_called()
        insolvo.assert_not_called()

    def test_kwork_ingest_stops_posting_after_response_mode_starts(self):
        import io
        posted = []
        states = iter([True, False])
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self): return b'{"ok":true}'
        def urlopen(request, timeout=0):
            posted.append(request)
            return Response()
        payload = [
            {"id": "1001", "title": "first", "description": "brief"},
            {"id": "1002", "title": "second", "description": "brief"},
        ]
        result = cycle.ingest_kwork_cards(payload, urlopen_fn=urlopen,
                                          continue_fn=lambda: next(states))
        self.assertEqual(result, 1)
        self.assertEqual(len(posted), 1)

    def test_missing_or_invalid_mode_file_fails_closed(self):
        from pathlib import Path
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mode.json"
            path.write_text("not-json", encoding="utf-8")
            with patch.object(cycle, "MODE", path):
                self.assertEqual(cycle.режим_и_фокус(), ("unknown", ""))

    def test_respond_mode_waits_without_running_any_search_or_execution_tick(self):
        with patch.object(cycle, "журнал"), \
             patch.object(cycle, "режим_и_фокус", return_value=("respond", "22512345")), \
             patch.object(cycle, "состояние") as state, \
             patch.object(cycle, "тик_поиска") as search, \
             patch.object(cycle, "тик_исполнения") as execute, \
             patch.object(cycle.time, "sleep", side_effect=StopLoop):
            with self.assertRaises(StopLoop):
                cycle.main()
        search.assert_not_called()
        execute.assert_not_called()
        state.assert_called_once_with("respond", фокус="22512345")

    def test_respond_switch_passes_focus_to_single_mode_writer(self):
        with patch.object(cycle, "режим_и_фокус", return_value=("search", "")), \
             patch.object(cycle, "журнал"), \
             patch.object(cycle.subprocess, "run", return_value=type("Completed", (), {
                 "returncode": 0, "stdout": "ok", "stderr": ""})()) as run:
            result = cycle.переключить("respond", "telegram:respond", focus="22512345")
        self.assertTrue(result)
        self.assertEqual(run.call_args.args[0][-3:], ["переключить", "respond", "22512345"])

    def test_unknown_mode_fails_closed_instead_of_searching(self):
        with patch.object(cycle, "журнал"), \
             patch.object(cycle, "режим_и_фокус", return_value=("typo", "")), \
             patch.object(cycle, "тик_поиска") as search, \
             patch.object(cycle.time, "sleep", side_effect=StopLoop):
            with self.assertRaises(StopLoop):
                cycle.main()
        search.assert_not_called()


if __name__ == "__main__":
    unittest.main()
