import json
import unittest
from verify_slowing_release import ROOT, DATA, RECEIPT, check_text, verify, predecessor


class SlowingRelease(unittest.TestCase):
    def test_projection(self):
        self.assertEqual(check_text((ROOT / DATA).read_bytes()), [27, 30, 31])

    def test_tampering(self):
        raw = (ROOT / DATA).read_bytes()
        for before, after in [('重点号覆盖不足', '重点号达标'), ('"admit": 36', '"admit": 37'),
                              ('"fullStageReady": false', '"fullStageReady": true'),
                              ('"sourceIds": [', '"sourceIds": ["bogus",'),
                              ('"publicationAuthorized": true', '"publicationAuthorized": false')]:
            self.assertIn(before.encode(), raw)
            with self.subTest(before=before), self.assertRaises(ValueError):
                check_text(raw.replace(before.encode(), after.encode(), 1))

    def test_restored(self):
        with predecessor() as prior:
            self.assertFalse((prior / DATA).exists())
            self.assertIn('verify_payroll_ui_publish.py', (prior / '.github/workflows/deploy.yml').read_text())
            self.assertNotIn('slowing-hikes-terminal-rate', (prior / 'src/App.tsx').read_text(encoding='utf8'))

    def test_signed_scope(self):
        for key, value in [('publicationAuthorized', False), ('fullStageReady', True), ('sourcePins', {}), ('distPins', {})]:
            receipt = json.loads((ROOT / RECEIPT).read_bytes())
            receipt[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify(receipt, ROOT / 'dist')
