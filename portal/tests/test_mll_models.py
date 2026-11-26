import unittest
import json
from unittest.mock import patch

import mll_models


class _FakeResponse:
    def __init__(self):
        self.data=json.dumps({"choices":[{"message":{"content":"[]"}}],"usage":{"prompt_tokens":10,"completion_tokens":2}}).encode()
    def __enter__(self): return self
    def __exit__(self,*args): return False
    def read(self): return self.data


class MllModelRoutingTests(unittest.TestCase):
    def test_gpt6_luna_uses_a_supported_pinned_provider_without_fallbacks(self):
        self.assertEqual(mll_models.provider_for_model('openai/gpt-6-luna'),
                         {'only':['openai/flex'],'allow_fallbacks':False})

    def test_custom_openrouter_model_ids_are_accepted_but_whitespace_is_rejected(self):
        self.assertTrue(mll_models.valid_model_id('vendor/new-model:v2'))
        self.assertFalse(mll_models.valid_model_id('vendor /model'))

    def test_gpt6_luna_price_is_model_specific(self):
        self.assertEqual(mll_models.price_per_million('openai/gpt-6-luna'),(0.05,0.25))

    def test_legacy_glm_models_keep_the_relace_provider_pin(self):
        self.assertEqual(mll_models.provider_for_model('z-ai/glm-5.3-flash'),
                         {'only':['relace/fp4'],'allow_fallbacks':False})

    def test_glm_flash_price_matches_pinned_relace_endpoint(self):
        self.assertEqual(mll_models.price_per_million('z-ai/glm-5.3-flash'),(0.0399,0.0784))

    def test_openrouter_429_payload_is_reported_instead_of_keyerror(self):
        payload={'error':{'code':429,'message':'temporarily rate-limited upstream',
                          'metadata':{'error_type':'rate_limit_exceeded'}}}
        with self.assertRaisesRegex(RuntimeError,'429.*rate_limit_exceeded.*temporarily rate-limited'):
            mll_models.response_content(payload)

    def test_response_content_extracts_choice_message(self):
        self.assertEqual(mll_models.response_content({'choices':[{'message':{'content':'[]'}}]}),'[]')

    def test_batch_array_parser_selects_expected_ids_from_wrapped_output(self):
        text='Example []\\n```json\\n[{"id":"FR-1","v":"ok"}]\\n```\\nDone []'
        self.assertEqual(mll_models.parse_batch_array(text,['FR-1']),[{'id':'FR-1','v':'ok'}])

    def test_batch_array_parser_refuses_missing_ids(self):
        with self.assertRaisesRegex(ValueError,'missing.*FR-2'):
            mll_models.parse_batch_array('[{"id":"FR-1","v":"ok"}]',['FR-1','FR-2'])

    def test_batch_results_allow_unique_numeric_suffixes(self):
        mapped=mll_models.match_batch_results(['FR-15628','PR-15629'],[
            {'id':'15628','v':'ok'},{'id':'PR-15629','v':'junk'}])
        self.assertEqual(mapped['FR-15628']['v'],'ok')
        self.assertEqual(mapped['PR-15629']['v'],'junk')

    def test_pass1_posts_the_selected_model_and_provider(self):
        import mll_filter
        captured={}
        def fake_urlopen(req,timeout):
            captured['body']=json.loads(req.data.decode('utf-8'))
            return _FakeResponse()
        with patch.object(mll_filter,'_ключ',return_value='not-a-real-key'), \
             patch.object(mll_filter.urllib.request,'urlopen',side_effect=fake_urlopen):
            mll_filter.прогон_батч([{'external_id':'T-1','title':'Test','description':'brief','price':100}], 'openai/gpt-6-luna')
        self.assertEqual(captured['body']['model'],'openai/gpt-6-luna')
        self.assertEqual(captured['body']['provider'],{'only':['openai/flex'],'allow_fallbacks':False})

    def test_pass2_posts_the_selected_model_and_provider(self):
        import mll2
        captured={}
        def fake_urlopen(req,timeout):
            captured['body']=json.loads(req.data.decode('utf-8'))
            return _FakeResponse()
        with patch.object(mll2,'_ключ',return_value='not-a-real-key'), \
             patch.object(mll2.urllib.request,'urlopen',side_effect=fake_urlopen):
            mll2.оценить_батч([{'external_id':'T-2','title':'Test','description':'brief','price':100}], 'openai/gpt-6-luna')
        self.assertEqual(captured['body']['model'],'openai/gpt-6-luna')
        self.assertEqual(captured['body']['provider'],{'only':['openai/flex'],'allow_fallbacks':False})


    def test_pass1_posts_glm53flash_to_relace_without_fallback(self):
        import mll_filter
        captured={}
        def fake_urlopen(req,timeout):
            captured['body']=json.loads(req.data.decode('utf-8'))
            return _FakeResponse()
        with patch.object(mll_filter,'_ключ',return_value='not-a-real-key'):
            with patch.object(mll_filter.urllib.request,'urlopen',side_effect=fake_urlopen):
                result=mll_filter.прогон_батч([{'external_id':'FR-1','title':'Test','description':'brief','price':100}], 'z-ai/glm-5.3-flash')
        self.assertEqual(captured['body']['model'],'z-ai/glm-5.3-flash')
        self.assertEqual(captured['body']['provider'],{'only':['relace/fp4'],'allow_fallbacks':False})
        self.assertEqual(result['cost_usd'],round((10*0.0399+2*0.0784)/1_000_000,6))

    def test_pass2_posts_glm53flash_to_relace_without_fallback(self):
        import mll2
        captured={}
        def fake_urlopen(req,timeout):
            captured['body']=json.loads(req.data.decode('utf-8'))
            return _FakeResponse()
        with patch.object(mll2,'_ключ',return_value='not-a-real-key'):
            with patch.object(mll2.urllib.request,'urlopen',side_effect=fake_urlopen):
                result=mll2.оценить_батч([{'external_id':'PR-1','title':'Test','description':'brief','price':100}], 'z-ai/glm-5.3-flash')
        self.assertEqual(captured['body']['model'],'z-ai/glm-5.3-flash')
        self.assertEqual(captured['body']['provider'],{'only':['relace/fp4'],'allow_fallbacks':False})
        self.assertEqual(result['cost_usd'],round((10*0.0399+2*0.0784)/1_000_000,6))

    def test_pass1_surfaces_openrouter_error_payload(self):
        import mll_filter
        class ErrorResponse(_FakeResponse):
            def __init__(self):
                self.data=json.dumps({'error':{'code':429,'message':'provider rate limited'}}).encode()
        with patch.object(mll_filter,'_ключ',return_value='not-a-real-key'):
            with patch.object(mll_filter.urllib.request,'urlopen',return_value=ErrorResponse()):
                with self.assertRaisesRegex(RuntimeError,'OpenRouter error 429'):
                    mll_filter.прогон_батч([{'external_id':'FR-2','title':'Test','description':'brief','price':100}], 'z-ai/glm-5.3-flash')

    def test_pass2_surfaces_openrouter_error_payload(self):
        import mll2
        class ErrorResponse(_FakeResponse):
            def __init__(self):
                self.data=json.dumps({'error':{'code':429,'message':'provider rate limited'}}).encode()
        with patch.object(mll2,'_ключ',return_value='not-a-real-key'):
            with patch.object(mll2.urllib.request,'urlopen',return_value=ErrorResponse()):
                with self.assertRaisesRegex(RuntimeError,'OpenRouter error 429'):
                    mll2.оценить_батч([{'external_id':'PR-2','title':'Test','description':'brief','price':100}], 'z-ai/glm-5.3-flash')

if __name__=='__main__': unittest.main()
