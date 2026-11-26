import unittest
from unittest.mock import patch

import tg_notify


class ApplyButtonTests(unittest.TestCase):
    def test_ready_notification_has_edit_respond_and_training_callbacks(self):
        order={'id':123,'source':'workzilla','external_id':'WZ-22512345','title':'Project','price':1200,'description':'brief'}
        pass2={'score':82,'reply_draft':'Добрый день! Готов выполнить работу по вашему ТЗ.'}
        draft={'id':'a1'*16,'status':'draft','draft_text':pass2['reply_draft']}
        calls=[]
        with patch('offer_drafts.ensure_from_pass2',return_value=draft) as ensure:
            with patch.object(tg_notify,'_конфиг',return_value=('token','-1004478446318')):
                with patch.object(tg_notify,'_api',side_effect=lambda method,data: calls.append((method,data)) or True):
                    with patch.object(tg_notify,'_вложения',return_value=[]):
                        self.assertTrue(tg_notify.послать_ready(order,pass2))
        ensure.assert_called_once_with(order,pass2)
        message=calls[0][1]
        rows=message['reply_markup']['inline_keyboard']
        self.assertEqual(rows[0][0],{'text':'✏️ Редактировать','callback_data':'reply_edit:'+draft['id']})
        self.assertEqual(rows[0][1],{'text':'🚀 Откликнуться','callback_data':'respond:'+draft['id']})
        self.assertEqual(rows[1][0],{'text':'🧠 Обучить профиль','callback_data':'train:123'})
        self.assertLessEqual(max(len(button['callback_data'].encode('utf-8'))
                                 for row in rows for button in row),64)
        self.assertNotIn('url',rows[0][1])

    def test_ready_card_uses_full_marketplace_name(self):
        order={'source':'profi_ru','external_id':'PR-96051339','title':'Task','price':1200}
        text=tg_notify.текст_заказа(order,{'score':70})
        self.assertIn('🏷 Profi.ru',text)
        self.assertNotIn('🏷 PR',text)

    def test_ready_notification_posts_order_then_native_attachments(self):
        import json
        import tempfile
        from pathlib import Path
        order={'id':9,'source':'workzilla','external_id':'WZ-777','title':'Project','price':500,
               'description':'Brief','raw_json':'{}'}
        events=[]
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'mockup.jpg';path.write_bytes(b'jpeg')
            order['raw_json']=json.dumps({'attachments':[{'name':'mockup.jpg','path':str(path),'mime_type':'image/jpeg'}]})
            with patch.object(tg_notify,'_конфиг',return_value=('token','-1004478446318')), \
                 patch.object(tg_notify,'_api',side_effect=lambda method,data: events.append(('api',method,data)) or True), \
                 patch('attach_send.послать_вложения',side_effect=lambda token,chat,files: events.append(('media',token,chat,files)) or {'sent':1,'failed':0,'total':1}):
                self.assertTrue(tg_notify.послать_ready(order,{'score':85}))
        self.assertEqual(events[0][0:2],('api','sendMessage'))
        self.assertEqual(events[1][0],'media')
        self.assertEqual(events[1][3][0]['mime_type'],'image/jpeg')

    def test_kwork_and_fl_ids_get_canonical_safe_links(self):
        self.assertEqual(tg_notify.url_отклика({'source':'kwork','external_id':'KW-3273687'}),
                         'https://kwork.ru/new_offer?project=3273687')
        self.assertEqual(tg_notify.url_отклика({'source':'fl','external_id':'FL-5529416'}),
                         'https://www.fl.ru/projects/5529416/')

    def test_freelance_ru_has_direct_task_link_but_no_unverified_reply_callback(self):
        order={'source':'freelance_ru','external_id':'FR-15628','title':'Task',
               'project_url':'https://freelance.ru/task/view/15628'}
        self.assertIsNone(tg_notify.url_отклика(order))
        self.assertIn('href="https://freelance.ru/task/view/15628"',
                      tg_notify.текст_заказа(order,{'score':70}))

    def test_profi_ru_has_direct_task_link_but_no_unverified_reply_callback(self):
        order={'source':'profi_ru','external_id':'PR-96051339','title':'Task',
               'project_url':'https://profi.ru/backoffice/n.php?o=96051339'}
        self.assertIsNone(tg_notify.url_отклика(order))
        self.assertIn('href="https://profi.ru/backoffice/n.php?o=96051339"',
                      tg_notify.текст_заказа(order,{'score':70}))

    def test_insolvo_prefixed_numeric_id_gets_canonical_project_link(self):
        self.assertEqual(tg_notify.url_отклика({'source':'insolvo','external_id':'IN-936755'}),
                         'https://insolvo.com/projects/936755')

    def test_non_marketplace_fixture_never_gets_an_apply_button(self):
        self.assertIsNone(tg_notify.url_отклика({'source':'sandbox','external_id':'SBX-1'}))


if __name__=='__main__': unittest.main()
