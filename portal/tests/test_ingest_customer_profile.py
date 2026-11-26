import asyncio
import unittest
from unittest.mock import patch

import app


class _Request:
    def __init__(self, body):
        self.body = body

    async def json(self):
        return self.body


class IngestCustomerProfileTests(unittest.TestCase):
    def test_api_ingest_preserves_customer_profile_payload(self):
        profile = {
            "external_customer_id": "buyer-17",
            "profile_url": "https://kwork.ru/user/buyer-17",
            "rating": 4.8,
            "review_count": 12,
        }
        with patch("ingest.ingest", return_value={"ok": True}) as ingest:
            response = asyncio.run(app.ingest_card(_Request({
                "source": "kwork",
                "external_id": "KW-12345",
                "title": "Fix website",
                "description": "Brief",
                "customer_profile": profile,
                "customer_activity": "reviewing_prices",
            })))
        card = ingest.call_args.args[0]
        self.assertEqual(response.status_code, 200)
        self.assertEqual(card["customer_profile"], profile)
        self.assertEqual(card["customer_activity"], "reviewing_prices")
    def test_refresh_preserves_existing_customer_profile_when_new_feed_omits_it(self):
        import json
        import ingest
        profile={'external_customer_id':'buyer-17','profile_url':'https://kwork.ru/user/buyer-17','rating':4.8}
        class Cursor:
            def __init__(self): self.result=None;self.insert_args=None
            def execute(self,sql,args=None):
                if sql.startswith('SELECT raw_json'):
                    self.result={'raw_json':json.dumps({'customer_profile':profile})}
                elif sql.startswith('INSERT INTO market_projects'):
                    self.insert_args=args
                else: raise AssertionError(sql)
            def fetchone(self): return self.result
            def __enter__(self): return self
            def __exit__(self,*args): return False
        class Connection:
            def __init__(self): self.cur=Cursor()
            def cursor(self): return self.cur
            def commit(self): pass
            def close(self): pass
        conn=Connection()
        card={'source':'kwork','external_id':'KW-12345','title':'T','description':'Brief','url':'https://kwork.ru/projects/12345'}
        with patch.object(ingest.E,'db',return_value=conn), patch('customer_store.store_for_project') as store:
            ingest._записать_в_проекты(card,'KW-ORDER',None)
        stored=json.loads(conn.cur.insert_args[9])['customer_profile']
        self.assertEqual(stored['source_customer_id'],'buyer-17')
        self.assertEqual(stored['rating'],4.8)
        store.assert_called_once_with('kwork','KW-12345',stored)

    def test_new_customer_profile_is_linked_after_project_upsert(self):
        import json
        import ingest
        profile={'external_customer_id':'buyer-17','profile_url':'https://kwork.ru/user/buyer-17','rating':4.8}
        class Cursor:
            def __init__(self): self.result=None;self.insert_args=None
            def execute(self,sql,args=None):
                if sql.startswith('SELECT raw_json'):
                    self.result=None
                elif sql.startswith('INSERT INTO market_projects'):
                    self.insert_args=args
                else: raise AssertionError(sql)
            def fetchone(self): return self.result
            def __enter__(self): return self
            def __exit__(self,*args): return False
        class Connection:
            def __init__(self): self.cur=Cursor()
            def cursor(self): return self.cur
            def commit(self): pass
            def close(self): pass
        conn=Connection()
        card={'source':'kwork','external_id':'KW-12345','title':'T','description':'Brief','url':'https://kwork.ru/projects/12345','customer_profile':profile}
        with patch.object(ingest.E,'db',return_value=conn), patch('customer_store.store_for_project',return_value=42) as store:
            ingest._записать_в_проекты(card,'KW-ORDER',None)
        stored=json.loads(conn.cur.insert_args[9])['customer_profile']
        self.assertEqual(stored['source_customer_id'],'buyer-17')
        self.assertEqual(stored['rating'],4.8)
        store.assert_called_once_with('kwork','KW-12345',stored)


if __name__ == "__main__":
    unittest.main()
