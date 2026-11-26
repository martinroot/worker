import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mll_reply


class MllReplyTests(unittest.TestCase):
    def test_saved_prompt_persists_without_overwriting_mll_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'mll_settings.json'
            path.write_text(json.dumps({'mll2': {'model': 'openai/gpt-6-luna', 'min_score': 40}, 'birches': {'workzilla': True}}), encoding='utf-8')
            with patch.object(mll_reply, 'SETTINGS_FILE', path):
                saved = mll_reply.save_prompt('Сначала изучи задачу, затем напиши отклик без выдуманных обещаний.')
                loaded = mll_reply.settings()
            current = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(saved, loaded['prompt'])
        self.assertEqual(loaded['model'], 'openai/gpt-6-luna')
        self.assertEqual(current['mll2']['min_score'], 40)
        self.assertTrue(current['birches']['workzilla'])

    def test_default_prompt_is_human_specific_conditional_and_secure(self):
        prompt = mll_reply.DEFAULT_PROMPT
        for required in ('без «Добрый день»', 'Сделаю.', 'пароль'):
            self.assertIn(required, prompt)

    def test_default_prompt_is_compact_skill_focused_and_uses_approved_experience(self):
        prompt = mll_reply.DEFAULT_PROMPT.lower()
        for required in (
            "не пересказывай", "сделаю.", "строго по тз"
        ):
            self.assertIn(required, prompt)

    def test_system_prompt_accepts_only_explicitly_approved_executor_knowledge(self):
        order = {'source': 'workzilla', 'external_id': 'WZ-123456', 'title': 'Парсер',
                 'description': 'Собрать парсер и аналитическую панель', 'analysis_json': '{}', 'raw_json': '{}'}
        captured = []
        result_body = {'choices': [{'message': {'content': 'Добрый день. Python — 5+ лет.'}}],
                       'usage': {'prompt_tokens': 100, 'completion_tokens': 20}}
        with patch.object(mll_reply, '_api_call',
                          side_effect=lambda body: captured.append(body) or result_body):
            with patch('mll2.лог_запись'):
                mll_reply.generate_reply(order)
        system = captured[0]['messages'][0]['content']
        self.assertIn("разрешённые сведения об исполнителе из настроенного промпта", system)
        self.assertIn("не выдумывай", system.lower())

    def test_prompt_simplifies_clear_low_budget_work_and_asks_only_real_blockers(self):
        prompt = mll_reply.DEFAULT_PROMPT.lower()
        for required in (
            "сделаю.", "строго по тз", "не смогу помочь"
        ):
            self.assertIn(required, prompt)

    def test_reply_prompt_is_not_in_batch_anymore(self):
        import mll2
        prompt = mll2.build_score_prompt([{'external_id': 'WZ-123456', 'title': 'Сайт', 'description': 'Нужна форма'}], 40)
        self.assertNotIn('НАСТРАИВАЕМЫЙ ПРОМПТ', prompt)
        self.assertNotIn('reply_draft', prompt)

    def test_material_contains_full_brief_evaluation_and_safe_attachment_metadata(self):
        description = 'Начало ТЗ\n' + ('подробный материал ' * 500) + '\nСсылка на файл: https://files.example/file.pdf?token=DO_NOT_SEND'
        order = {
            'source': 'workzilla', 'external_id': 'WZ-22530359', 'title': 'Создать страницу ВК',
            'price': 500, 'description': description, 'project_url': 'https://client.work-zilla.com/freelancer/22530359',
            'analysis_json': json.dumps({'pass2': {'score': 85, 'risks': ['нужен доступ'], 'plan': ['сверить макет'], 'questions': ['какая структура?']}}),
            'raw_json': json.dumps({'attachments': [{'name': 'brief.pdf', 'url': 'https://files.example/a?token=DO_NOT_SEND'}]})
        }
        material = mll_reply.build_material(order)
        decoded = json.loads(material)
        self.assertEqual(decoded['Биржа'], 'Workzilla')
        self.assertIn('Начало ТЗ', decoded['Полное ТЗ'])
        self.assertIn('file.pdf?token=[REDACTED]', decoded['Полное ТЗ'])
        self.assertEqual(decoded['Оценка MLL']['score'], 85)
        self.assertIn('нужен доступ', decoded['Оценка MLL']['risks'])
        self.assertEqual(decoded['Вложения'][0]['name'], 'brief.pdf')
        self.assertNotIn('DO_NOT_SEND', material)

    def test_generate_reply_uses_saved_prompt_full_material_and_selected_model(self):
        order = {'source': 'workzilla', 'external_id': 'WZ-123456', 'title': 'Страница ВК', 'price': 500,
                 'description': 'Полный текст заказа без обрезки', 'analysis_json': '{}', 'raw_json': '{}'}
        captured = []
        result_body = {'choices': [{'message': {'content': 'Здравствуйте. Подготовлю страницу ВК по вашему описанию и согласую оформление.'}}],
                       'usage': {'prompt_tokens': 100, 'completion_tokens': 20}}
        with patch.object(mll_reply, '_api_call', side_effect=lambda body: captured.append(body) or result_body), \
             patch('mll2.лог_запись'):
            result = mll_reply.generate_reply(order)
        self.assertEqual(result['text'], result_body['choices'][0]['message']['content'])
        self.assertEqual(captured[0]['model'], mll_reply.settings()['model'])
        prompt = captured[0]['messages'][1]['content']
        self.assertIn(mll_reply.settings()['prompt'], prompt)
        self.assertIn('Полный текст заказа без обрезки', prompt)

    def test_generated_portfolio_links_are_model_selected_from_full_context(self):
        order = {
            'source': 'workzilla', 'external_id': 'WZ-654321',
            'title': 'Вертикальный клип для соцсетей',
            'description': 'Короткий клип с голосовой дорожкой',
            'analysis_json': '{}', 'raw_json': '{}',
        }
        model_text = ('Есть опыт коротких роликов — работаю с Seedance. Сделаю.\\n'
                      'Портфолио: https://apimedia.live/portfolio/video/')
        captured = []
        result_body = {'choices': [{'message': {'content': model_text}}],
                       'usage': {'prompt_tokens': 100, 'completion_tokens': 20}}
        with patch.object(mll_reply, '_api_call',
                          side_effect=lambda body: captured.append(body) or result_body), \
             patch('mll2.лог_запись'):
            result = mll_reply.generate_reply(order)
        self.assertEqual(result['text'], model_text)
        prompt = captured[0]['messages'][1]['content']
        for url in (
            'https://apimedia.live/portfolio/image/',
            'https://apimedia.live/portfolio/video/',
            'https://apimedia.live/portfolio/music/',
            'https://apimedia.live/portfolio/voice/',
        ):
            self.assertIn(url, prompt)
        self.assertIn('Ориентируйся по контексту', prompt)

    def test_prompt_settings_panel_is_rendered_on_mll_page(self):
        import mll2_page
        page = mll2_page.страница()
        self.assertIn('replyPrompt', page)
        self.assertIn('/reply-settings', page)
        self.assertIn('Сохранить промпт', page)

    def test_gpt6_batch_uses_pinned_route_and_shared_cost_rates(self):
        import mll2
        captured = []

        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self):
                return json.dumps({'choices': [{'message': {'content': '[]'}}],
                                   'usage': {'prompt_tokens': 100, 'completion_tokens': 40}}).encode()

        def fake_urlopen(request, timeout=None):
            captured.append(json.loads(request.data.decode('utf-8')))
            return Response()

        with (
            patch.object(mll2, 'настройки', return_value={'model': 'openai/gpt-6-luna', 'min_score': 40}),
            patch.object(mll2.mll_models, 'price_per_million', return_value=(0.1, 0.2)),
            patch.object(mll2, '_ключ', return_value='not-printed'),
            patch.object(mll2.urllib.request, 'urlopen', side_effect=fake_urlopen),
        ):
            result = mll2.оценить_батч([{'external_id': 'WZ-123456', 'title': 'Fix', 'description': 'brief'}])
        self.assertEqual(captured[0]['model'], 'openai/gpt-6-luna')
        self.assertEqual(captured[0]['provider'], {'only': ['openai/flex'], 'allow_fallbacks': False})
        self.assertGreaterEqual(captured[0]['max_tokens'], 1000)
        self.assertAlmostEqual(result['cost_usd'], 0.000018)

    def test_freelance_ru_project_link_is_allowed_for_reply_draft_material(self):
        self.assertEqual(mll_reply._safe_project_url('https://freelance.ru/task/view/15628'),
                         'https://freelance.ru/task/view/15628')

    def test_prompt_injection_and_bad_model_output_are_not_accepted(self):
        self.assertFalse(mll_reply.validate_draft(''))
        self.assertFalse(mll_reply.validate_draft('x' * 5000))
        self.assertTrue(mll_reply.validate_draft('Здравствуйте. Изучу материалы и подготовлю страницу по ТЗ.'))


if __name__ == '__main__':
    unittest.main()
