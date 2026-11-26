import unittest
from pathlib import Path
from unittest.mock import patch
import json
import tempfile

import mll2_page
import settings_page


class MllModelSettingsUiTests(unittest.TestCase):
    def test_pass1_settings_uses_editable_model_combobox_and_saves_model(self):
        html=settings_page.страница()
        js=Path('mll_panel.js').read_text(encoding='utf-8')
        self.assertIn('id="mllModel"',html)
        self.assertIn('list="mllModels"',html)
        self.assertIn('openai/gpt-6-luna',html)
        self.assertIn('model: mllGet("mllModel").value',js)

    def test_pass2_settings_uses_editable_model_combobox(self):
        html=mll2_page.страница()
        self.assertIn('id="m2model"',html)
        self.assertIn('list="m2models"',html)
        self.assertIn('openai/gpt-6-luna',html)
        self.assertIn("model:document.getElementById('m2model').value",html)
    def test_freelance_ru_is_available_in_exchange_settings(self):
        html=settings_page.страница()
        self.assertIn('name="freelance_ru"',html)
        self.assertIn('Freelance.ru',html)

    def test_missing_exchange_toggle_defaults_to_enabled_without_overwriting_saved_flags(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"settings.json"
            path.write_text(json.dumps({"биржи":{"workzilla":False}}),encoding="utf-8")
            with patch.object(settings_page,"НАСТРОЙКИ",str(path)):
                exchanges=settings_page._прочитать()
        self.assertFalse(exchanges["workzilla"])
        self.assertTrue(exchanges["freelance_ru"])
        self.assertTrue(exchanges["profi_ru"])

    def test_profi_ru_is_available_in_exchange_settings(self):
        html=settings_page.страница()
        self.assertIn('name="profi_ru"',html)
        self.assertIn('Profi.ru',html)


if __name__=='__main__': unittest.main()
