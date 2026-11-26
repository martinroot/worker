"""TDD: MLL-подгонка скиллов под ТЗ → пейплайн → проверки → новый профиль."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pipeline_composer as pc


ORDER = {
    'id': 7, 'external_id': 'WZ-TEST', 'source': 'workzilla',
    'title': 'Создание шортс видео', 'description': 'Нужен ролик 9:16 на 55 секунд',
}

CANDIDATES = [
    {'name': 'ah-shorts-generator', 'source': 'clawhub', 'description': 'Short-form video'},
    {'name': 'pdf-pro', 'source': 'clawhub', 'description': 'PDF editing'},
]


class TestPipelineComposer(unittest.TestCase):
    def test_01_mll_selects_relevant(self):
        fake = json.dumps({
            'selected': ['ah-shorts-generator'],
            'pipeline': ['сценарий', 'монтаж', 'QA'],
            'checks': ['ffprobe', 'validate'],
            'score': {'match': 90, 'technical': 88, 'ready': 85},
        })
        with patch.object(pc, '_ask_mll', return_value=fake):
            r = pc.compose(ORDER, CANDIDATES)
        self.assertEqual(r['skills'], ['ah-shorts-generator'])
        self.assertEqual(len(r['pipeline']), 3)
        self.assertTrue(r['checks'])
        self.assertEqual(r['source'], 'mll')

    def test_02_fallback_without_mll(self):
        """Без MLL — детерминированный fallback по совпадению слов."""
        with patch.object(pc, '_ask_mll', side_effect=RuntimeError('no model')):
            r = pc.compose(ORDER, CANDIDATES)
        self.assertIn('ah-shorts-generator', r['skills'])
        self.assertEqual(r['source'], 'fallback')
        self.assertTrue(r['pipeline'])

    def test_03_build_profile_writes_skill(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plan = {'skills': ['ah-shorts-generator'], 'pipeline': ['сценарий', 'QA'],
                    'checks': ['ffprobe'], 'score': {'match': 90, 'technical': 88, 'ready': 85},
                    'source': 'mll'}
            out = pc.build_profile(root, ORDER, plan)
            self.assertTrue((root / 'skills' / 'pipeline' / 'SKILL.md').exists())
            text = (root / 'skills' / 'pipeline' / 'SKILL.md').read_text(encoding='utf-8')
            self.assertIn('ah-shorts-generator', text)
            self.assertIn('ffprobe', text)
            self.assertTrue(out['ok'])

    def test_04_quality_gate_blocks_low_score(self):
        plan = {'skills': ['x'], 'pipeline': ['a'], 'checks': ['c'],
                'score': {'match': 40, 'technical': 90, 'ready': 90}, 'source': 'mll'}
        out = pc.build_profile(Path('/tmp/none'), ORDER, plan)
        self.assertFalse(out['ok'])
        self.assertIn('низк', out.get('error', '').lower())


if __name__ == '__main__':
    unittest.main()
