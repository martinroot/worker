import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mll2


class MllThresholdTests(unittest.TestCase):
    def test_default_pass2_threshold_is_forty_percent(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'settings.json'
            path.write_text(json.dumps({'mll2':{'model':'openai/gpt-6-luna'}}),encoding='utf-8')
            with patch.object(mll2,'SET',path):
                self.assertEqual(mll2.настройки()['min_score'],40)

    def test_score_equal_to_threshold_is_ready(self):
        self.assertEqual(mll2.вердикт_по_порогу(40,40),'ready')
        self.assertEqual(mll2.вердикт_по_порогу(39,40),'reject')

    def test_existing_pass2_reject_at_forty_is_promoted(self):
        status,analysis,changed=mll2.пересчитать_запись('white',{'pass2':{'score':40,'verdict':'reject'}},40)
        self.assertTrue(changed)
        self.assertEqual(status,'ready')
        self.assertEqual(analysis['pass2']['verdict'],'ready')

    def test_existing_pass2_below_forty_remains_white(self):
        status,analysis,changed=mll2.пересчитать_запись('white',{'pass2':{'score':39,'verdict':'reject'}},40)
        self.assertFalse(changed)
        self.assertEqual(status,'white')

    def test_ready_list_uses_the_configured_threshold(self):
        from unittest.mock import patch
        import tg_bot
        row={'external_id':'WZ-1','title':'Сайт','price':100,'analysis_json':'{"pass2":{"score":40}}'}
        with patch.object(tg_bot,'_ready',return_value=[row]), \
             patch('mll2.настройки',return_value={'min_score':40}):
            text=tg_bot._список_ready()
        self.assertIn('score ≥ 40%',text)


if __name__=='__main__': unittest.main()
