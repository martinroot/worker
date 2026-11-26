import hashlib
import hmac
import json
import unittest

import hermes_order_intake


class HermesOrderIntakeTests(unittest.TestCase):
    def test_payload_preserves_the_full_brief_and_order_metadata(self):
        description='ПОЛНОЕ ТЗ:' + ('текст ' * 800)
        order={
            'source':'workzilla','external_id':'WZ-22529999','title':'Сверстать лендинг',
            'price':12500,'currency':'RUB','project_url':'https://workzilla.ru/task/1',
            'description':description,'raw_json':json.dumps({'attachments':[{'name':'brief.pdf','path':'C:/files/brief.pdf'}]},ensure_ascii=False),
        }
        payload=hermes_order_intake.build_order_payload(order,{'score':87,'risks':['Нет макета']},'delivery-1')
        self.assertEqual(payload['description'],description)
        self.assertEqual(payload['order_id'],'WZ-22529999')
        self.assertEqual(payload['attachments'][0]['name'],'brief.pdf')
        self.assertEqual(payload['delivery_id'],'delivery-1')

    def test_payload_exposes_plan_as_readable_steps_not_only_nested_json(self):
        order={'source':'workzilla','external_id':'WZ-22530623','title':'Обработать фото квартиры','price':100,
               'description':'Исходное ТЗ без усечения','raw_json':'{}'}
        evaluation={'score':80,'plan':['Получить исходное фото','Обработать свет и цвет','Передать готовый файл']}
        payload=hermes_order_intake.build_order_payload(order,evaluation,'delivery-plan')
        self.assertEqual(payload['plan'],evaluation['plan'])
        self.assertEqual(payload['plan_text'],'1. Получить исходное фото\n2. Обработать свет и цвет\n3. Передать готовый файл')
        prompt=hermes_order_intake.PROMPT_TEMPLATE.format(**payload)
        self.assertIn('План JobLock для выполнения заказа:',prompt)
        self.assertIn('2. Обработать свет и цвет',prompt)

    def test_persist_order_context_in_profile_inbox_without_signed_attachment_urls(self):
        import tempfile
        from pathlib import Path
        payload={'order_id':'WZ-1','source':'workzilla','title':'Квартира','description':'Полный текст',
                 'plan':['Шаг 1','Шаг 2'],'plan_text':'1. Шаг 1\n2. Шаг 2',
                 'attachments':[{'name':'source.jpg','path':'C:/profile/cache/source.jpg','url':'https://files.test/a?token=do-not-store','mime_type':'image/jpeg','size':123}]}
        with tempfile.TemporaryDirectory() as tmp:
            path=hermes_order_intake.persist_order_context(tmp,payload)
            saved=json.loads(Path(path).read_text(encoding='utf-8'))
            stored_text=Path(path).read_text(encoding='utf-8')
        self.assertEqual(saved['order_id'],'WZ-1')
        self.assertEqual(saved['description'],'Полный текст')
        self.assertEqual(saved['plan'],['Шаг 1','Шаг 2'])
        self.assertEqual(saved['attachments'][0]['path'],'C:/profile/cache/source.jpg')
        self.assertNotIn('url',saved['attachments'][0])
        self.assertNotIn('do-not-store',stored_text)

    def test_profile_order_skill_is_installed_in_profile_home(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            path=hermes_order_intake.ensure_profile_skill(tmp)
            content=Path(path).read_text(encoding='utf-8')
        self.assertIn('joblock-active-order',str(path))
        self.assertIn('active_order.json',content)
        self.assertTrue(content.startswith('---\n'))

    def test_webhook_route_subscribes_active_order_skill(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            (home/'config.yaml').write_text('''platforms:
  webhook:
    enabled: true
    extra:
      host: 127.0.0.1
      port: 8648
''',encoding='utf-8')
            subs=home/'webhook_subscriptions.json'
            subs.write_text(json.dumps({'joblock-order-intake':{'events':['joblock_order_intake'],'deliver':'telegram',
                'deliver_extra':{'chat_id':'-1004489232913'},'prompt':'old prompt','secret':'test-secret'}}),encoding='utf-8')
            calls=[]
            class Result: returncode=0
            def runner(args,**kwargs):
                calls.append(args)
                prompt=args[args.index('--prompt')+1]
                skill=args[args.index('--skills')+1]
                subs.write_text(json.dumps({'joblock-order-intake':{'events':['joblock_order_intake'],'deliver':'telegram',
                    'deliver_extra':{'chat_id':'-1004489232913'},'prompt':prompt,'skills':[skill],'secret':'test-secret'}}),encoding='utf-8')
                return Result()
            changed=hermes_order_intake.ensure_profile_route('slug',home,'hermes',runner=runner)
            saved=json.loads(subs.read_text(encoding='utf-8'))['joblock-order-intake']
        self.assertTrue(changed)
        self.assertIn('--skills',calls[0])
        self.assertEqual(saved['skills'],['joblock-active-order'])
        self.assertIn('{context_path}',saved['prompt'])

    def test_webhook_headers_sign_exact_json_body(self):
        secret='test-secret'
        body=b'{"event_type":"joblock_order_intake","order_id":"WZ-1"}'
        headers=hermes_order_intake.signed_headers(secret,body,'delivery-1')
        expected='sha256='+hmac.new(secret.encode(),body,hashlib.sha256).hexdigest()
        self.assertEqual(headers['X-Hub-Signature-256'],expected)
        self.assertEqual(headers['X-GitHub-Delivery'],'delivery-1')
        self.assertEqual(headers['X-GitHub-Event'],'joblock_order_intake')


if __name__ == '__main__':
    unittest.main()
