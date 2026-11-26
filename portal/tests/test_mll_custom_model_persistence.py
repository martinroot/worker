import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mll2
import mll_filter


class MllCustomModelPersistenceTests(unittest.TestCase):
    def test_pass1_saves_custom_model_without_overwriting_other_settings(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'settings.json'
            path.write_text(json.dumps({'keep':'value','mll':{'белый':'own list'}}),encoding='utf-8')
            with patch.object(mll_filter,'НАСТРОЙКИ',path):
                saved=mll_filter.сохранить({'model':'vendor/custom-v7'})
            data=json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(saved['model'],'vendor/custom-v7')
            self.assertEqual(data['keep'],'value')
            self.assertEqual(data['mll']['белый'],'own list')

    def test_pass2_saves_custom_model(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'settings.json'
            path.write_text(json.dumps({'keep':'value'}),encoding='utf-8')
            with patch.object(mll2,'SET',path):
                saved=mll2.сохранить_настройки({'model':'vendor/custom-v7'})
            self.assertEqual(saved['model'],'vendor/custom-v7')
            self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['keep'],'value')

    def test_invalid_model_id_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'settings.json'
            original={'mll':{'model':'openai/gpt-6-luna'}}
            path.write_text(json.dumps(original),encoding='utf-8')
            with patch.object(mll_filter,'НАСТРОЙКИ',path):
                with self.assertRaises(ValueError):
                    mll_filter.сохранить({'model':'not an id'})
            self.assertEqual(json.loads(path.read_text(encoding='utf-8')),original)


if __name__=='__main__': unittest.main()
