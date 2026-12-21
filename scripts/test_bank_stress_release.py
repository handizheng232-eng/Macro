import copy
import json
import unittest

import verify_bank_stress_release as v


class BankStressReleaseTests(unittest.TestCase):
    def test_approved_and_negative_controls(self):
        data = json.loads((v.ROOT / v.DATA).read_bytes())
        self.assertEqual(v.check_article(data), (67, 61))
        for key in ('publicationAuthorized', 'strict', 'text', 'source', 'price', 'quota'):
            with self.subTest(key=key):
                doc = copy.deepcopy(data)
                first = doc['marketAnalysis']['sections'][0]['deepDive']['expectationTimeline'][0]
                if key == 'publicationAuthorized':
                    doc[key] = False
                elif key == 'strict':
                    doc['localReview']['strictHistoricalEligible'] = True
                elif key == 'text':
                    first['text'] += 'changed'
                elif key == 'source':
                    first['sourceIds'].pop()
                elif key == 'quota':
                    doc['localReview']['verifiedCoverage']['rows'][-1]['Wind']['accepted'] = 12
                else:
                    doc['marketPaths'] = {}
                with self.assertRaisesRegex(ValueError, 'Authorization|Eligibility|Review'):
                    v.check_article(doc)

    def test_inverse(self):
        with v.previous() as prior:
            self.assertEqual(set(v.public_files(prior)), set(v.previous_pins()))
            self.assertFalse((prior / v.DATA).exists())
            self.assertTrue((prior / 'scripts/verify_slowing_views.py').is_file())

    def test_scoped_release(self):
        rec = json.loads((v.ROOT / v.RECEIPT).read_bytes())
        v.verify(rec, v.ROOT / 'dist')
        for key, value in [('publicationAuthorized', False), ('fullStageReady', True),
                           ('reviewSHA256', '0' * 64), ('sourcePins', {}), ('distPins', {})]:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'Scope|Source|Asset'):
                v.verify({**rec, key: value}, v.ROOT / 'dist')
