import unittest
from unittest.mock import Mock, patch

import bids
import offer_drafts
import tg_bot


CHAT = '-1004478446318'
OWNER = 353169388
DRAFT_ID = 'a1' * 16


class ReplyCallbacksTests(unittest.TestCase):
    def test_apply_callback_is_owner_only(self):
        with patch.object(tg_bot, '_заказ_по_pk') as lookup:
            text, kb = tg_bot.меню_callback('apply:321', CHAT, 100, user_id=999)
        self.assertIn('только владельцу', text)
        lookup.assert_not_called()

    def test_owner_apply_starts_one_background_generation_for_legacy_order(self):
        order = {'id': 321, 'source': 'workzilla', 'external_id': 'WZ-12345',
                 'title': 'Разработка сайта', 'price': 1200, 'description': 'Полный текст', 'status': 'ready'}
        reserved = {'id': DRAFT_ID, 'status': 'generating'}
        with (
            patch.object(tg_bot, '_заказ_по_pk', return_value=order),
            patch.object(offer_drafts, 'existing_bid', return_value=False),
            patch.object(offer_drafts, 'reserve', return_value=(reserved, True)),
            patch.object(tg_bot, '_послать'),
            patch.object(tg_bot.threading, 'Thread') as thread,
        ):
            result = tg_bot.меню_callback('apply:321', CHAT, 100, user_id=OWNER)
        self.assertEqual(result, (None, None))
        thread.assert_called_once()
        thread.return_value.start.assert_called_once()

    def test_owner_apply_passes_scored_reply_to_draft_worker_without_regeneration(self):
        import json
        reply = 'Добрый день! Готов взяться за сайт, уточню детали доступа.'
        order = {'id': 321, 'source': 'workzilla', 'external_id': 'WZ-12345',
                 'title': 'Разработка сайта', 'price': 1200, 'description': 'Полный текст', 'status': 'ready',
                 'analysis_json': json.dumps({'pass2': {'reply_draft': reply, 'model': 'openai/gpt-6-luna',
                     'customer_risk_score': 7, 'customer_risk_confidence': 'medium',
                     'customer_risk_reasons': ['low_review_history']}})}
        reserved = {'id': DRAFT_ID, 'status': 'generating'}
        with (
            patch.object(tg_bot, '_заказ_по_pk', return_value=order),
            patch.object(offer_drafts, 'existing_bid', return_value=False),
            patch.object(offer_drafts, 'reserve', return_value=(reserved, True)),
            patch.object(tg_bot, '_послать'),
            patch.object(tg_bot.threading, 'Thread') as thread,
        ):
            result = tg_bot.меню_callback('apply:321', CHAT, 100, user_id=OWNER)
        self.assertEqual(result, (None, None))
        self.assertEqual(thread.call_args.kwargs['args'][3]['text'], reply)

    def test_draft_message_uses_full_marketplace_name_and_customer_risk(self):
        order = {'source': 'profi_ru', 'external_id': 'PR-12345', 'title': 'Task',
                 'analysis_json': '{"pass2":{"customer_risk_score":8,"customer_risk_confidence":"high","customer_risk_reasons":["off_platform_payment_request"]}}'}
        draft = {'draft_text': 'Добрый день! Готов взяться за задачу.'}
        text = tg_bot._текст_черновика(order, draft)
        self.assertIn('Profi.ru', text)
        self.assertIn('Риск клиента: 8/10', text)
        self.assertIn('off_platform_payment_request', text)

    def test_response_resume_callback_returns_search_without_repeating_or_marking_sent(self):
        import cycle
        draft = {"id": DRAFT_ID, "status": "test_prepared", "source": "workzilla", "external_id": "WZ-12345"}
        with (
            patch.object(offer_drafts, "get", return_value=draft),
            patch.object(cycle, "режим_и_фокус", return_value=("respond", "12345")),
            patch.object(cycle, "переключить", return_value=True) as switch,
            patch.object(tg_bot, "_послать") as send,
            patch.object(offer_drafts, "record_marketplace_result") as record,
        ):
            result = tg_bot.меню_callback("response_resume:" + DRAFT_ID, CHAT, 100, user_id=OWNER)
        self.assertEqual(result, (None, None))
        switch.assert_called_once_with("search", "telegram:response_resume:" + DRAFT_ID)
        record.assert_not_called()
        self.assertIn("повторный отклик не запускался", send.call_args.args[1].lower())

    def test_repeated_response_resume_is_idempotent(self):
        import cycle
        draft = {"id": DRAFT_ID, "status": "test_prepared", "source": "workzilla", "external_id": "WZ-12345"}
        with (
            patch.object(offer_drafts, "get", return_value=draft),
            patch.object(cycle, "режим_и_фокус", return_value=("search", "")),
            patch.object(cycle, "переключить") as switch,
            patch.object(tg_bot, "_послать") as send,
        ):
            result = tg_bot.меню_callback("response_resume:" + DRAFT_ID, CHAT, 100, user_id=OWNER)
        self.assertEqual(result, (None, None))
        switch.assert_not_called()
        self.assertIn("уже", send.call_args.args[1].lower())

    def test_response_resume_requires_owner(self):
        import cycle
        with patch.object(cycle, "переключить") as switch:
            result = tg_bot.меню_callback("response_resume:" + DRAFT_ID, CHAT, 100, user_id="someone-else")
        self.assertIn("владелец", result[0].lower())
        switch.assert_not_called()

    def test_legacy_reply_approve_callback_uses_safe_response_handler(self):
        with patch.object(tg_bot, '_начать_режим_отклика', return_value=('queued', None)) as start:
            result = tg_bot.меню_callback('reply_approve:' + DRAFT_ID, CHAT, 100, user_id=OWNER)
        self.assertEqual(result, ('queued', None))
        start.assert_called_once_with(DRAFT_ID, CHAT, OWNER)


    def test_respond_test_mode_switches_before_starting_fill_only_worker(self):
        import response_settings
        import cycle
        draft = {'id': DRAFT_ID, 'status': 'draft', 'source': 'workzilla', 'external_id': 'WZ-12345',
                 'market_project_id': 321, 'draft_text': 'Здравствуйте, подготовлю результат по вашему заданию.'}
        order = {'id': 321, 'source': 'workzilla', 'external_id': 'WZ-12345', 'status': 'ready'}
        with (
            patch.object(offer_drafts, 'get', return_value=draft),
            patch.object(tg_bot, '_заказ_по_pk', return_value=order),
            patch.object(response_settings, 'load_settings', return_value={'workzilla': {'mode': 'test'}}),
            patch.object(bids, 'effective_mode', return_value='test'),
            patch.object(offer_drafts, 'existing_bid', return_value=False),
            patch.object(offer_drafts, 'begin_response', return_value=True) as begin,
            patch.object(offer_drafts, 'record_check', return_value=True) as check,
            patch.object(cycle, 'переключить') as switch,
            patch.object(tg_bot, '_послать'),
            patch.object(tg_bot.threading, 'Thread') as thread,
        ):
            result = tg_bot.меню_callback('respond:' + DRAFT_ID, CHAT, 100, user_id=OWNER)
        self.assertEqual(result, (None, None))
        begin.assert_called_once_with(DRAFT_ID)
        check.assert_called_once_with(DRAFT_ID, 'checking', 'telegram_owner_click')
        switch.assert_not_called()
        self.assertEqual(thread.call_args.kwargs['args'], (DRAFT_ID, CHAT, 'test', '12345'))
        thread.return_value.start.assert_called_once()

    def test_response_entry_failure_rolls_back_draft_and_resumes_search_without_worker(self):
        import cycle
        with (
            patch.object(cycle, "переключить", side_effect=[False, True]) as switch,
            patch.object(offer_drafts, "return_to_draft", return_value=True) as rollback,
            patch.object(offer_drafts, "record_check", return_value=True) as check,
            patch.object(tg_bot, "_работник_отправки_отклика") as worker,
            patch.object(tg_bot, "_послать") as send,
        ):
            tg_bot._войти_в_режим_отклика(DRAFT_ID, CHAT, "test", "12345")
        self.assertEqual(switch.call_count, 2)
        self.assertEqual(switch.call_args_list[0].args[:2], ("respond", "telegram:respond:" + DRAFT_ID))
        self.assertEqual(switch.call_args_list[1].args[:2], ("search", "telegram:response_entry_failed:" + DRAFT_ID))
        rollback.assert_called_once_with(DRAFT_ID)
        check.assert_called_once_with(DRAFT_ID, "unknown", "mode_switch_failed")
        worker.assert_not_called()
        self.assertIn("не удалось остановить поиск", send.call_args.args[1].lower())

    def test_response_entry_switches_mode_before_worker_runs(self):
        import cycle
        events = []
        with patch.object(cycle, 'переключить', side_effect=lambda *a, **kw: events.append(('mode', a, kw)) or True), \
             patch.object(tg_bot, '_работник_отправки_отклика', side_effect=lambda *a: events.append(('worker', a))):
            tg_bot._войти_в_режим_отклика(DRAFT_ID, CHAT, 'test', '12345')
        self.assertEqual([event[0] for event in events], ['mode', 'worker'])
        self.assertEqual(events[0][1], ('respond', 'telegram:respond:' + DRAFT_ID))
        self.assertEqual(events[0][2]['focus'], '12345')
        self.assertEqual(events[1][1], (DRAFT_ID, CHAT, 'test'))

    def test_response_worker_thread_start_failure_releases_claimed_draft(self):
        import response_settings, cycle
        draft = {"id": DRAFT_ID, "status": "draft", "source": "workzilla", "external_id": "WZ-12345",
                 "market_project_id": 321, "draft_text": "Здравствуйте, выполню работу по вашему подробному ТЗ."}
        order = {"id": 321, "source": "workzilla", "external_id": "WZ-12345", "status": "ready"}
        thread = Mock()
        thread.start.side_effect = RuntimeError("thread unavailable")
        with (
            patch.object(offer_drafts, "get", return_value=draft),
            patch.object(tg_bot, "_заказ_по_pk", return_value=order),
            patch.object(response_settings, "load_settings", return_value={"workzilla": {"mode": "test"}}),
            patch.object(bids, "effective_mode", return_value="test"),
            patch("mll_reply.validate_draft", return_value=True),
            patch.object(offer_drafts, "existing_bid", return_value=False),
            patch.object(offer_drafts, "begin_response", return_value=True),
            patch.object(offer_drafts, "record_check", return_value=True) as check,
            patch.object(offer_drafts, "return_to_draft", return_value=True) as rollback,
            patch.object(cycle, "режим_и_фокус", return_value=("search", "")),
            patch.object(tg_bot.threading, "Thread", return_value=thread),
            patch.object(tg_bot, "_послать"),
        ):
            result = tg_bot.меню_callback("respond:" + DRAFT_ID, CHAT, 100, user_id=OWNER)
        self.assertIn("не удалось запустить", result[0].lower())
        rollback.assert_called_once_with(DRAFT_ID)
        self.assertTrue(any(call.args[1] == "unknown" for call in check.call_args_list))

    def test_live_response_requires_exchange_and_global_gates(self):
        import response_settings
        import cycle
        draft = {'id': DRAFT_ID, 'status': 'draft', 'source': 'workzilla', 'external_id': 'WZ-12345',
                 'market_project_id': 321, 'draft_text': 'Здравствуйте, подготовлю результат по вашему заданию.'}
        order = {'id': 321, 'source': 'workzilla', 'external_id': 'WZ-12345', 'status': 'ready'}
        with (
            patch.object(offer_drafts, 'get', return_value=draft),
            patch.object(tg_bot, '_заказ_по_pk', return_value=order),
            patch.object(response_settings, 'load_settings', return_value={'workzilla': {'mode': 'live'}}),
            patch.object(bids, 'effective_mode', return_value='test'),
            patch.object(offer_drafts, 'begin_response') as begin,
            patch.object(cycle, 'переключить') as switch,
            patch.object(tg_bot.threading, 'Thread') as thread,
        ):
            text, _ = tg_bot.меню_callback('respond:' + DRAFT_ID, CHAT, 100, user_id=OWNER)
        self.assertIn('общий', text.lower())
        begin.assert_not_called()
        switch.assert_not_called()
        thread.assert_not_called()

    def test_respond_callback_is_owner_only(self):
        with patch.object(offer_drafts, 'get') as lookup:
            text, _ = tg_bot.меню_callback('respond:' + DRAFT_ID, CHAT, 100, user_id=999)
        self.assertIn('только владельцу', text)
        lookup.assert_not_called()

    def test_draft_message_has_only_edit_and_respond_buttons(self):
        keyboard = tg_bot._кнопки_черновика(DRAFT_ID)
        row = keyboard['inline_keyboard'][0]
        self.assertEqual(len(row), 2)
        self.assertEqual(row[0]['callback_data'], 'reply_edit:' + DRAFT_ID)
        self.assertEqual(row[1]['text'], '🚀 Откликнуться')
        self.assertEqual(row[1]['callback_data'], 'respond:' + DRAFT_ID)

    def test_edit_ready_card_first_creates_a_persistent_reply_card(self):
        draft = {'id': DRAFT_ID, 'status': 'draft', 'telegram_message_id': None,
                 'telegram_chat_id': None, 'source': 'workzilla', 'market_project_id': 321,
                 'external_id': 'WZ-12345', 'draft_text': 'Текст сохранён в базе и готов к правке.'}
        order = {'id': 321, 'source': 'workzilla', 'external_id': 'WZ-12345',
                 'title': 'Сайт', 'status': 'ready'}
        tg_bot._PENDING_BID_EDITS.pop(str(OWNER), None)
        with (
            patch.object(offer_drafts, 'get', side_effect=[draft, dict(draft, telegram_message_id=77)]),
            patch.object(offer_drafts, 'attach_message', return_value=True) as attach,
            patch.object(tg_bot, '_заказ_по_pk', return_value=order),
            patch.object(tg_bot, '_api', side_effect=[
                {'ok': True, 'result': {'message_id': 77}},
                {'ok': True, 'result': {'message_id': 88}},
            ]) as api,
        ):
            result = tg_bot._начать_редактирование_отклика(DRAFT_ID, CHAT, OWNER)
        self.assertEqual(result, (None, None))
        attach.assert_called_once_with(DRAFT_ID, CHAT, 77)
        self.assertEqual(api.call_args_list[1].args[1]['reply_to_message_id'], 77)
        self.assertEqual(tg_bot._PENDING_BID_EDITS[str(OWNER)]['draft_id'], DRAFT_ID)
        tg_bot._PENDING_BID_EDITS.pop(str(OWNER), None)

    def test_edit_callback_sends_force_reply_and_binds_pending_draft(self):
        draft = {'id': DRAFT_ID, 'status': 'draft', 'telegram_message_id': 77, 'source': 'workzilla'}
        tg_bot._PENDING_BID_EDITS.pop(str(OWNER), None)
        with (
            patch.object(offer_drafts, 'get', return_value=draft),
            patch.object(tg_bot, '_api', return_value={'ok': True, 'result': {'message_id': 88}}) as api,
        ):
            result = tg_bot.меню_callback('reply_edit:' + DRAFT_ID, CHAT, 77, user_id=OWNER)
        self.assertEqual(result, (None, None))
        self.assertTrue(api.call_args[0][1]['reply_markup']['force_reply'])
        self.assertEqual(tg_bot._PENDING_BID_EDITS[str(OWNER)]['draft_id'], DRAFT_ID)
        tg_bot._PENDING_BID_EDITS.pop(str(OWNER), None)

    def test_edit_reply_updates_saved_draft_and_notifies_owner(self):
        pending = {'chat_id': CHAT, 'draft_id': DRAFT_ID, 'prompt_id': 55, 'expires': tg_bot.time.time() + 60}
        tg_bot._PENDING_BID_EDITS[str(OWNER)] = pending
        before = {'id': DRAFT_ID, 'status': 'draft', 'source': 'workzilla', 'market_project_id': 321,
                  'telegram_chat_id': CHAT, 'telegram_message_id': 77,
                  'draft_text': 'старый текст достаточно длинный для проверки'}
        after = dict(before, draft_text='Здравствуйте. Изучу материалы и подготовлю решение по вашему заданию.')
        order = {'id': 321, 'source': 'workzilla', 'external_id': 'WZ-12345', 'title': 'Сайт'}
        try:
            with (
                patch.object(offer_drafts, 'get', side_effect=[before, after]),
                patch.object(offer_drafts, 'edit', return_value=True) as edit,
                patch.object(tg_bot, '_заказ_по_pk', return_value=order),
                patch.object(tg_bot, '_обновить_сообщение_черновика', return_value=True),
                patch.object(tg_bot, '_послать') as send,
            ):
                handled = tg_bot._handle_bid_edit({'from': {'id': OWNER}, 'chat': {'id': CHAT},
                    'text': after['draft_text'], 'reply_to_message': {'message_id': 55}})
            self.assertTrue(handled)
            edit.assert_called_once_with(DRAFT_ID, after['draft_text'])
            self.assertIn('Заказчику ничего не отправлено', send.call_args[0][1])
        finally:
            tg_bot._PENDING_BID_EDITS.pop(str(OWNER), None)


if __name__ == '__main__':
    unittest.main()
