import unittest
from unittest.mock import patch

import wz_pull


class StopLoop(BaseException):
    pass


class WzPullResponseModeTests(unittest.TestCase):
    def test_status_poller_is_paused_during_response_mode(self):
        with patch.object(wz_pull, "режим_и_фокус", return_value=("respond", "22512345")), \
             patch.object(wz_pull, "активные") as active, \
             patch.object(wz_pull.time, "sleep", side_effect=StopLoop):
            with self.assertRaises(StopLoop):
                wz_pull.цикл(600)
        active.assert_not_called()

    def test_focused_execute_mode_only_polls_the_focus_id(self):
        self.assertTrue(wz_pull.режим_разрешает_опрос("execute", "123", "123"))
        self.assertFalse(wz_pull.режим_разрешает_опрос("execute", "123", "456"))
        self.assertTrue(wz_pull.режим_разрешает_опрос("search", "", "456"))
        self.assertFalse(wz_pull.режим_разрешает_опрос("respond", "123", "123"))
        self.assertFalse(wz_pull.режим_разрешает_опрос("unknown", "", "123"))


if __name__ == "__main__":
    unittest.main()
