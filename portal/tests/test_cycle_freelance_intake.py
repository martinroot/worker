import json
import unittest
from unittest.mock import patch

import cycle


class _Response:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return b'{"ok":true}'


class FreelanceRuCycleIntakeTests(unittest.TestCase):
    def test_workzilla_timeout_does_not_prevent_later_search_connectors(self):
        import json
        import subprocess
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        events=[]
        ok=SimpleNamespace(stdout=json.dumps({"заказы":[]}),stderr="",returncode=0)
        timed_out=subprocess.TimeoutExpired(["bun","wz-demand.ts"],180)
        with TemporaryDirectory() as directory:
            with patch("cycle.exchange_enabled",return_value=True), patch("cycle.poll_freelance_ru",side_effect=lambda:events.append("freelance") or 0), \
                 patch("cycle.poll_profi_ru",side_effect=lambda:events.append("profi") or 0), \
                 patch("cycle.subprocess.run",side_effect=[timed_out,ok,ok,ok]) as run, \
                 patch.object(cycle,"STATE",Path(directory)/"state.json"), \
                 patch.object(cycle,"JOURNAL",Path(directory)/"journal.jsonl"):
                cycle.тик_поиска()
        self.assertEqual(events,["freelance","profi"])
        self.assertEqual(run.call_count,4)

    def test_all_disabled_exchange_toggles_do_not_launch_browser_parsers(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            with patch("cycle.exchange_enabled",return_value=False):
                with patch("cycle.subprocess.run") as run:
                    with patch.object(cycle,"STATE",Path(directory)/"state.json"):
                        with patch.object(cycle,"JOURNAL",Path(directory)/"journal.jsonl"):
                            cycle.тик_поиска()
        run.assert_not_called()

    def test_exchange_toggle_controls_freelance_polling(self):
        with patch('settings_page._прочитать',return_value={'freelance_ru':False}):
            self.assertFalse(cycle.exchange_enabled('freelance_ru'))

    def test_profi_cards_post_source_qualified_payloads(self):
        sent=[]
        def fake_urlopen(request, timeout):
            sent.append(json.loads(request.data.decode("utf-8")))
            return _Response()
        cards=[{"source":"profi_ru","external_id":"PR-96051339","title":"Task",
                "description":"Full brief","price":1200,"url":"https://profi.ru/backoffice/n.php?o=96051339",
                "currency":"RUB"}]
        count=cycle.ingest_profi_cards(cards,urlopen_fn=fake_urlopen)
        self.assertEqual(count,1)
        self.assertEqual(sent[0]["source"],"profi_ru")
        self.assertEqual(sent[0]["external_id"],"PR-96051339")
        self.assertEqual(sent[0]["url"],"https://profi.ru/backoffice/n.php?o=96051339")

    def test_insolvo_poll_respects_the_exchange_toggle(self):
        with (
            patch("cycle.exchange_enabled", return_value=False),
            patch("cycle.subprocess.run") as run,
            patch("cycle.журнал"),
        ):
            self.assertEqual(cycle.poll_insolvo(), 0)
        run.assert_not_called()

    def test_insolvo_poll_posts_normalized_cards_when_enabled(self):
        from types import SimpleNamespace
        cards=[{"id":"74711","title":"Task","price":20,"description":"Full brief"}]
        result=SimpleNamespace(stdout=json.dumps({"count":1,"orders":cards}),stderr="",returncode=0)
        with (
            patch("cycle.exchange_enabled",return_value=True),
            patch("cycle.subprocess.run",return_value=result) as run,
            patch("cycle.поиск_разрешён",return_value=True),
            patch("cycle.ingest_insolvo_cards",return_value=1) as ingest,
            patch("cycle.журнал"),
        ):
            self.assertEqual(cycle.poll_insolvo(),1)
        run.assert_called_once()
        self.assertEqual(ingest.call_args.args[0], cards)
        self.assertTrue(callable(ingest.call_args.kwargs["continue_fn"]))

    def test_profi_poll_respects_the_exchange_toggle(self):
        with patch("cycle.exchange_enabled",return_value=False), patch("cycle.subprocess.run") as run, patch("cycle.журнал"):
            self.assertEqual(cycle.poll_profi_ru(),0)
        run.assert_not_called()

    def test_profi_poll_posts_cards_when_enabled(self):
        import json
        from types import SimpleNamespace
        cards=[{"source":"profi_ru","external_id":"PR-96051339"}]
        result=SimpleNamespace(stdout=json.dumps({"ok":True,"orders":cards}),stderr="")
        with patch("cycle.exchange_enabled",return_value=True), patch("cycle.поиск_разрешён",return_value=True), \
             patch("cycle.subprocess.run",return_value=result) as run, \
             patch("cycle.ingest_profi_cards",return_value=1) as ingest, patch("cycle.журнал"):
            self.assertEqual(cycle.poll_profi_ru(),1)
        run.assert_called_once()
        self.assertEqual(ingest.call_args.args[0], cards)
        self.assertTrue(callable(ingest.call_args.kwargs["continue_fn"]))

    def test_insolvo_ingest_normalizes_usd_to_rub_and_qualifies_identifier(self):
        sent=[]
        def fake_urlopen(request, timeout):
            sent.append(json.loads(request.data.decode("utf-8")))
            return _Response()
        cards=[{"id":"74711","title":"Подключить форму","description":"Полное ТЗ",
                "price":20,"url":"https://client.insolvo.com/freelancer/74711","attach":[]}]
        count=cycle.ingest_insolvo_cards(cards,urlopen_fn=fake_urlopen)
        self.assertEqual(count,1)
        self.assertEqual(sent[0]["source"],"insolvo")
        self.assertEqual(sent[0]["external_id"],"IN-74711")
        self.assertEqual(sent[0]["price"],1800)
        self.assertEqual(sent[0]["url"],"https://client.insolvo.com/freelancer/74711")

    def test_kwork_payload_reads_parser_english_orders_key_and_counts_profile_rows(self):
        sent=[]
        def fake_urlopen(request, timeout):
            sent.append(json.loads(request.data.decode('utf-8')))
            return _Response()
        profile={'external_customer_id':'buyer-17','profile_url':'https://kwork.ru/user/buyer-17',
                 'projects_posted':44,'hire_rate_percent':77}
        payload={'orders':[{'id':'12345','title':'Task','description':'Full brief','price':500,
                           'customer_profile':profile}]}
        result=cycle.ingest_kwork_payload(payload,urlopen_fn=fake_urlopen)
        self.assertEqual(result,{'feed_count':1,'profile_count':1,'ingested':1})
        self.assertEqual(sent[0]['customer_profile'],profile)

    def test_kwork_ingest_preserves_normalized_customer_profile(self):
        sent=[]
        def fake_urlopen(request, timeout):
            sent.append(json.loads(request.data.decode('utf-8')))
            return _Response()
        profile={'external_customer_id':'buyer-17','profile_url':'https://kwork.ru/user/buyer-17',
                 'projects_posted':44,'hire_rate_percent':77}
        cards=[{'id':'12345','title':'Task','description':'Full brief','price':500,
                'url':'https://kwork.ru/projects/12345','attach':[],'customer_profile':profile}]
        count=cycle.ingest_kwork_cards(cards,urlopen_fn=fake_urlopen)
        self.assertEqual(count,1)
        self.assertEqual(sent[0]['source'],'kwork')
        self.assertEqual(sent[0]['external_id'],'KW-12345')
        self.assertEqual(sent[0]['customer_profile'],profile)

    def test_freelance_cards_post_source_qualified_payloads(self):
        sent=[]
        def fake_urlopen(request, timeout):
            sent.append(json.loads(request.data.decode("utf-8")))
            return _Response()
        cards=[{"source":"freelance_ru","external_id":"FR-15628","title":"Task",
                "description":"Full brief","price":2000,"url":"https://freelance.ru/task/view/15628",
                "currency":"RUB"}]
        count=cycle.ingest_freelance_cards(cards,urlopen_fn=fake_urlopen)
        self.assertEqual(count,1)
        self.assertEqual(sent[0]["source"],"freelance_ru")
        self.assertEqual(sent[0]["external_id"],"FR-15628")
        self.assertEqual(sent[0]["url"],"https://freelance.ru/task/view/15628")
        self.assertEqual(sent[0]["price"],2000)


if __name__=='__main__':unittest.main()
