import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import tabs_http

REVIEWS=Path(r"C:\Users\Administrator\browser-automation\reviews")
sys.path.insert(0,str(REVIEWS))
try:
    import mode
finally:
    sys.path.remove(str(REVIEWS))


class ExchangeTabRetentionTests(unittest.TestCase):
    def test_profi_and_freelance_are_classified_as_feed_tabs(self):
        self.assertEqual(mode.классифицировать("https://profi.ru/backoffice/n.php"),("лента","pr"))
        self.assertEqual(mode.классифицировать("https://freelance.ru/task"),("лента","fr"))
        self.assertIn("profi.ru",tabs_http.РАЗРЕШЁННЫЕ_ДОМЕНЫ)
        self.assertIn("freelance.ru",tabs_http.РАЗРЕШЁННЫЕ_ДОМЕНЫ)

    def test_duplicate_marketplace_feed_tabs_keep_freshest_and_leave_order_detail(self):
        pages=[
            {"id":"old-wz","url":"https://client.work-zilla.com/freelancer"},
            {"id":"new-wz","url":"https://client.work-zilla.com/freelancer"},
            {"id":"old-pr","url":"https://profi.ru/backoffice/n.php"},
            {"id":"new-pr","url":"https://profi.ru/backoffice/n.php"},
            {"id":"detail","url":"https://client.work-zilla.com/freelancer/22527212"},
            {"id":"monitor","url":"http://127.0.0.1:8701/orders?monitor=1"},
        ]
        closed=[]
        with patch.object(tabs_http,"вкладки",return_value=pages):
            with patch.object(tabs_http,"закрыть",side_effect=lambda tab_id: closed.append(tab_id) or True):
                tabs_http.убрать_лишние()
        self.assertCountEqual(closed,["old-wz","old-pr"])

    def test_authenticated_exchange_tabs_remain_whitelisted_in_chat_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"keep-tabs.json"
            with patch.object(mode,"DATA",Path(directory)),patch.object(mode,"ФАЙЛ_ЖИВЫХ",path),patch.object(mode,"непрочитанные_заказы",return_value=set()):
                patterns=mode.записать_живые(mode.Р_ОБЩЕНИЕ)
        self.assertTrue(any("profi.ru/backoffice/n.php" in p for p in patterns))
        self.assertTrue(any("freelance.ru/task" in p for p in patterns))


if __name__=='__main__':unittest.main()
