import asyncio
import unittest
from unittest.mock import patch

import app


class _Request:
    def __init__(self,body): self.body=body
    async def json(self): return self.body


class IngestAttachmentTests(unittest.TestCase):
    def test_http_ingest_preserves_attachment_records_for_storage(self):
        attachments=[{'name':'mockup.jpg','path':'C:/sites/joblock/files/FL-123/mockup.jpg','url':'https://fl.ru/file/123'}]
        body={'source':'fl','external_id':'FL-123','title':'Тест','description':'Полное ТЗ',
              'price':500,'url':'https://www.fl.ru/projects/123/','attachments':attachments}
        captured=[]
        with patch('ingest.ingest',side_effect=lambda card: captured.append(card) or {'ok':True}):
            result=asyncio.run(app.ingest_card(_Request(body)))
        self.assertEqual(result.body,b'{"ok":true}')
        self.assertEqual(captured[0]['attachments'],attachments)
        self.assertEqual(captured[0]['url'],body['url'])
    def test_http_ingest_preserves_freelance_source_metadata(self):
        body={'source':'freelance_ru','external_id':'FR-15628','title':'Тест','description':'Полное ТЗ',
              'price':2000,'url':'https://freelance.ru/task/view/15628','category':'ИИ и Нейросети',
              'deadline':'1 день','experience':'Не важен','replies':3,'views':55,'timezone':'Не важен',
              'tags':['Дистанционно: Да'],'requirements':['Удобное время: вечер']}
        captured=[]
        with patch('ingest.ingest',side_effect=lambda card:captured.append(card) or {'ok':True}):
            result=asyncio.run(app.ingest_card(_Request(body)))
        self.assertEqual(result.body,b'{"ok":true}')
        for key in ('category','deadline','experience','replies','views','timezone','tags','requirements'):
            self.assertEqual(captured[0][key],body[key])

    def test_fl_site_chrome_images_are_removed_but_real_order_files_remain(self):
        import ingest
        attachments=[
            {'name':'galka.png','path':'','url':'https://st.fl.ru/images/galka.png','mime_type':'image/png'},
            {'name':'thanks.png','path':'','url':'https://st.fl.ru/images/thanks.png','mime_type':'image/png'},
            {'name':'brief.pdf','path':'C:/sites/joblock/files/FL-123/brief.pdf','url':'https://st.fl.ru/uploads/123/brief.pdf','mime_type':'application/pdf'},
        ]
        self.assertEqual(ingest._sanitize_attachments('fl',attachments),[attachments[2]])

    def test_market_project_upsert_keeps_existing_attachments_when_feed_omits_them(self):
        import json
        import ingest
        existing=[{'name':'spec.pdf','path':'C:/sites/joblock/files/WZ-123/spec.pdf','url':'https://files.example/spec.pdf','mime_type':'application/pdf'}]
        class Cursor:
            def __init__(self): self.insert_args=None;self.result=None
            def execute(self,sql,args=None):
                if sql.startswith('SELECT raw_json'):
                    self.result={'raw_json':json.dumps({'attachments':existing})}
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
        connection=Connection()
        card={'source':'workzilla','external_id':'WZ-123','title':'Тест','description':'Brief','url':'https://client.work-zilla.com/freelancer/123'}
        with patch.object(ingest.E,'db',return_value=connection):
            ingest._записать_в_проекты(card,'WZ-ORDER',None)
        values=connection.cur.insert_args
        self.assertIn('📎 spec.pdf',values[3])
        self.assertEqual(json.loads(values[9])['attachments'],existing)


if __name__=='__main__': unittest.main()
