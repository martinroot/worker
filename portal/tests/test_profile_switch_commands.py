import unittest
from unittest.mock import patch

import profile_switch
import tg_bot


class ProfileSwitchCommandsTests(unittest.TestCase):
    def test_profiles_command_lists_prepared_profiles_from_orders_control_chat(self):
        profiles = [
            {'name': 'dev', 'description': 'Web development', 'model': 'model/dev', 'skills': 20},
            {'name': 'text', 'description': 'Writing', 'model': 'model/text', 'skills': 18},
        ]
        with patch.object(profile_switch.MANAGER, 'profiles', return_value=profiles), \
             patch.object(profile_switch.MANAGER, 'active_profile', return_value='dev'):
            text = tg_bot._команда('/profiles', '-1004478446318', user_id=353169388)
        self.assertIn('dev', text)
        self.assertIn('text', text)
        self.assertIn('активен', text)

    def test_profile_command_switches_only_from_authorized_orders_chat(self):
        with patch.object(profile_switch.MANAGER, 'switch', return_value={'ok': True, 'message': 'Active text'} ) as switch, \
             patch.object(tg_bot, '_послать', return_value={'ok': True}):
            text = tg_bot._команда('/profile text', '-1004478446318', user_id=353169388)
        self.assertIn('Active text', text)
        switch.assert_called_once_with('text', chat_id='-1004478446318', user_id=353169388)

    def test_profile_create_fork_rename_commands_use_native_profile_manager(self):
        with patch.object(profile_switch.MANAGER, 'create_profile', return_value={'ok': True, 'message': 'created'}) as create, \
             patch.object(profile_switch.MANAGER, 'fork_profile', return_value={'ok': True, 'message': 'forked'}) as fork, \
             patch.object(profile_switch.MANAGER, 'rename_profile', return_value={'ok': True, 'message': 'renamed'}) as rename:
            with patch.object(tg_bot, '_послать', return_value={'ok': True}):
                self.assertIn('created', tg_bot._команда('/profile create new-agent A new agent', '-1004478446318', user_id=353169388))
                self.assertIn('forked', tg_bot._команда('/profile fork text text-copy Writing copy', '-1004478446318', user_id=353169388))
                self.assertIn('renamed', tg_bot._команда('/profile rename text text-new', '-1004478446318', user_id=353169388))
        create.assert_called_once_with('new-agent','A new agent',chat_id='-1004478446318',user_id=353169388)
        fork.assert_called_once_with('text','text-copy','Writing copy',chat_id='-1004478446318',user_id=353169388)
        rename.assert_called_once_with('text','text-new',chat_id='-1004478446318',user_id=353169388)

    def test_order_detail_card_offers_apply_and_agent_training_side_by_side(self):
        order={'id':123,'source':'workzilla','external_id':'WZ-123','title':'Сайт','price':1000}
        with patch('order_assignment.get_assignment',return_value=None):
            keyboard,assigned=tg_bot._кнопки_заказа(order)
        first_row=keyboard['inline_keyboard'][0]
        self.assertEqual(first_row[0],{'text':'Откликнуться','callback_data':'apply:123'})
        self.assertEqual(first_row[1],{'text':'🧠 Обучить профиль','callback_data':'train:123'})

    def test_ready_list_is_navigation_only_and_order_card_has_actions(self):
        item={'id':321,'external_id':'KW-3273687','source':'kwork','title':'Проект','price':1500,'analysis_json':'{"pass2":{"score":55}}'}
        with patch.object(tg_bot,'_ready',return_value=[item]):
            keyboard=tg_bot._orders_клавиатура()
        row=keyboard['inline_keyboard'][0]
        self.assertEqual(len(row),1)
        self.assertEqual(row[0]['callback_data'],'order:KW-3273687')

    def test_training_profile_picker_offers_create_for_this_order(self):
        order={'id':123,'source':'workzilla','external_id':'WZ-123','title':'Сайт'}
        with patch.object(profile_switch.MANAGER,'profiles',return_value=[{'name':'text','model':'m'}]):
            keyboard=tg_bot._профили_обучения(order)
        callbacks=[button['callback_data'] for row in keyboard['inline_keyboard'] for button in row]
        self.assertIn('train_profile_create:123',callbacks)
        self.assertIn('bmm:123:text:t',callbacks)

    def test_order_training_create_profile_returns_to_picker_without_dispatch(self):
        uid=353169388; chat='-1004478446318'; order={'id':123,'source':'workzilla','external_id':'WZ-123','title':'Сайт'}
        tg_bot._PENDING_PROFILE_ACTIONS.pop(str(uid),None)
        with patch.object(tg_bot,'_api',return_value={'ok':True,'result':{'message_id':77}}):
            self.assertEqual(tg_bot.меню_callback('train_profile_create:123',chat,1,user_id=uid),(None,None))
        self.assertEqual(tg_bot._PENDING_PROFILE_ACTIONS[str(uid)]['action'],'create_order_profile')
        profiles=[{'name':'new-agent','model':'m','description':'','skills':0}]
        try:
            with patch.object(profile_switch.MANAGER,'create_profile',return_value={'ok':True,'message':'created'}) as create, \
                 patch.object(profile_switch.MANAGER,'profiles',return_value=profiles), \
                 patch.object(tg_bot,'_заказ_по_pk',return_value=order), \
                 patch.object(tg_bot,'_api',return_value={'ok':True,'result':{'message_id':78}}) as api, \
                 patch('order_assignment.dispatch_order') as dispatch:
                handled=tg_bot._handle_profile_input({'text':'new-agent | New agent profile','from':{'id':uid},'chat':{'id':chat},'reply_to_message':{'message_id':77}})
            self.assertTrue(handled)
            create.assert_called_once_with('new-agent','New agent profile',chat_id=chat,user_id=str(uid))
            dispatch.assert_not_called()
            payload=api.call_args[0][1]
            self.assertEqual(payload['reply_markup']['inline_keyboard'][0][0]['callback_data'],'train_to:123:new-agent')
        finally:
            tg_bot._PENDING_PROFILE_ACTIONS.pop(str(uid),None)

    def test_train_callback_opens_owner_only_profile_picker_for_primary_key(self):
        order={'id':123,'source':'workzilla','external_id':'WZ-123','title':'Сайт','description':'Полное ТЗ'}
        with patch.object(tg_bot,'_заказ_по_pk',return_value=order), \
             patch('order_assignment.get_assignment',return_value=None), \
             patch.object(profile_switch.MANAGER,'profiles',return_value=[{'name':'dev','model':'m'}]):
            text,kb=tg_bot.меню_callback('train:123','-1004478446318',99,user_id=353169388)
        self.assertIn('Полное ТЗ',text)
        actions=[b['callback_data'] for row in kb['inline_keyboard'] for b in row if 'callback_data' in b]
        self.assertIn('train_to:123:dev',actions)

    def test_training_submission_allowed_for_any_chat_member(self):
        order={'id':123,'source':'workzilla','external_id':'WZ-123','title':'Сайт','description':'Полное ТЗ'}
        with patch('order_assignment.dispatch_order',return_value={'ok':True,'message':'accepted'}) as dispatch, \
             patch.object(tg_bot,'_заказ_по_pk',return_value=order), \
             patch.object(tg_bot,'_послать',return_value={'ok':True}):
            text,kb=tg_bot.меню_callback('train_to:123:dev','-1004478446318',99,user_id=999)
        self.assertIn('accepted',text)
        dispatch.assert_called_once_with(order,'dev',chat_id='-1004478446318',user_id=999)

    def test_train_to_callback_dispatches_order_to_selected_hermes_profile(self):
        order={'id':123,'source':'workzilla','external_id':'WZ-123','title':'Сайт','description':'Полное ТЗ'}
        with patch.object(tg_bot,'_заказ_по_pk',return_value=order), \
             patch('order_assignment.dispatch_order',return_value={'ok':True,'message':'accepted'}) as dispatch, \
             patch.object(tg_bot,'_послать',return_value={'ok':True}):
            text,kb=tg_bot.меню_callback('train_to:123:dev','-1004478446318',99,user_id=353169388)
        self.assertIn('accepted',text)
        dispatch.assert_called_once_with(order,'dev',chat_id='-1004478446318',user_id=353169388)

    def test_presets_are_removed_and_order_rows_open_individual_card(self):
        self.assertIsNone(tg_bot._команда('/presets','-1004478446318',user_id=353169388))
        self.assertIsNone(tg_bot._команда('/use universal','-1004478446318',user_id=353169388))
        callbacks=[b['callback_data'] for row in tg_bot.меню_клавиатура()['inline_keyboard'] for b in row]
        self.assertNotIn('menu:presets',callbacks)
        with patch.object(tg_bot,'_ready',return_value=[{'external_id':'WZ-123','title':'Сайт','price':1000,'analysis_json':'{}'}]):
            keyboard=tg_bot._orders_клавиатура()
        self.assertEqual(keyboard['inline_keyboard'][0][0]['callback_data'],'order:WZ-123')

    def test_profile_menu_exposes_create_fork_and_rename_actions(self):
        profiles=[{'name':'dev','description':'','model':'m','skills':1}]
        with patch.object(profile_switch.MANAGER,'profiles',return_value=profiles), patch.object(profile_switch.MANAGER,'active_profile',return_value='dev'):
            kb=tg_bot._профили_клавиатура()
        data=[button['callback_data'] for row in kb['inline_keyboard'] for button in row]
        self.assertTrue({'profile:create','profile:fork','profile:rename'}.issubset(set(data)))

    def test_assignment_profile_picker_has_a_persistent_model_control_per_profile(self):
        profiles=[{'name':'text','model':'openai/gpt-6-luna'},{'name':'design','model':'z-ai/glm-5.3-flash'}]
        with patch.object(profile_switch.MANAGER,'profiles',return_value=profiles):
            keyboard=tg_bot._профили_выбора_заказа('123')
        buttons=[button for row in keyboard['inline_keyboard'] for button in row]
        callbacks=[button.get('callback_data') for button in buttons]
        self.assertIn('assign_to:123:text',callbacks)
        self.assertIn('bmm:123:text:a',callbacks)

    def test_base_model_callback_changes_profile_and_returns_to_order_picker(self):
        order={'id':123,'source':'workzilla','external_id':'WZ-123','title':'Фото'}
        profiles=[{'name':'text','model':'openai/gpt-6-luna'},
                  {'name':'design','model':'z-ai/glm-5.3-flash'}]
        with patch.object(tg_bot,'_заказ_по_pk',return_value=order):
            with patch.object(profile_switch.MANAGER,'profiles',return_value=profiles):
                text,keyboard=tg_bot.меню_callback('bmm:123:text:a','-1004478446318',77,user_id=353169388)
        callbacks=[button.get('callback_data') for row in keyboard['inline_keyboard'] for button in row]
        key=tg_bot._модель_ключ('z-ai/glm-5.3-flash')
        self.assertIn('bms:123:text:'+key+':a',callbacks)
        updated=[{'name':'text','model':'z-ai/glm-5.3-flash'},profiles[1]]
        with patch.object(tg_bot,'_заказ_по_pk',return_value=order):
            with patch.object(profile_switch.MANAGER,'profiles',return_value=updated):
                with patch.object(profile_switch.MANAGER,'set_base_model',return_value={'ok':True,'message':'saved'}) as set_model:
                    text,keyboard=tg_bot.меню_callback('bms:123:text:'+key+':a','-1004478446318',77,user_id=353169388)
        self.assertIn('saved',text)
        set_model.assert_called_once_with('text','z-ai/glm-5.3-flash',chat_id='-1004478446318',user_id=353169388)
        self.assertIn('z-ai/glm-5.3-flash',str(keyboard))

    def test_assign_callback_opens_real_profile_picker(self):
        order={'id':123,'external_id':'WZ-123','source':'workzilla'}
        with patch.object(tg_bot,'_заказ',return_value=order), patch('order_assignment.get_assignment',return_value=None):
            with patch.object(profile_switch.MANAGER,'profiles',return_value=[{'name':'dev','model':'m'}]):
                text,kb=tg_bot.меню_callback('assign:WZ-123','-1004478446318',1,user_id=353169388)
        self.assertIn('полное ТЗ',text)
        callbacks=[b['callback_data'] for row in kb['inline_keyboard'] for b in row]
        self.assertIn('assign_to:123:dev',callbacks)
        self.assertIn('bmm:123:dev:a',callbacks)

    def test_create_profile_menu_button_uses_force_reply_and_runs_native_create(self):
        uid=353169388; chat='-1004478446318'
        tg_bot._PENDING_PROFILE_ACTIONS.pop(str(uid),None)
        with patch.object(tg_bot,'_api',return_value={'ok':True,'result':{'message_id':77}}):
            result=tg_bot.меню_callback('profile:create',chat,1,user_id=uid)
        self.assertEqual(result,(None,None))
        self.assertEqual(tg_bot._PENDING_PROFILE_ACTIONS[str(uid)]['prompt_id'],77)
        with patch.object(profile_switch.MANAGER,'create_profile',return_value={'ok':True,'message':'created'}) as create:
            with patch.object(tg_bot,'_послать',return_value={'ok':True}):
                handled=tg_bot._handle_profile_input({'text':'draft-agent | Drafting','from':{'id':uid},'chat':{'id':chat},'reply_to_message':{'message_id':77}})
        self.assertTrue(handled)
        create.assert_called_once_with('draft-agent','Drafting',chat_id=chat,user_id=str(uid))
        self.assertNotIn(str(uid),tg_bot._PENDING_PROFILE_ACTIONS)

    def test_profile_command_rejects_non_owner_without_invoking_switch(self):
        with patch.object(profile_switch.MANAGER, 'switch') as switch:
            text=tg_bot._команда('/profile text','-1004489232913',user_id=353169388)
        self.assertIn('только',text.lower())
        switch.assert_not_called()



if __name__ == '__main__':
    unittest.main()
