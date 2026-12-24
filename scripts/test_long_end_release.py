"""Scoped publication tests; old suites execute under their own original source and assets."""
import copy
import json
import unittest

import verify_long_end_release as gate


class LongEndReleaseTests(unittest.TestCase):
    def test_approved_article_and_mutations(self):
        doc = json.loads((gate.ROOT / gate.DATA).read_bytes())
        self.assertEqual(gate.check_article(doc), (334, 1021, 181))
        for key in ('permission', 'status', 'eligibility', 'quota', 'credit', 'mirror', 'source', 'headline', 'market'):
            with self.subTest(key=key):
                data = copy.deepcopy(doc)
                if key == 'permission':
                    data['localReview']['publicReleaseAllowed'] = False
                elif key == 'status':
                    data['localPresentation']['researchStatus'] = '本地审阅'
                elif key == 'eligibility':
                    data['localReview']['strictHistoricalEligible'] = True
                elif key == 'quota':
                    data['localReview']['verifiedCoverage']['rows'][0]['Wind']['accepted'] = 12
                elif key == 'credit':
                    data['marketAnalysis']['sections'][2]['deepDive']['realityTimeline'][0]['reviewedParagraphs'][0]['sourceIds'].pop()
                elif key == 'mirror':
                    data['reviewProjection']['monthlyProgress'][1]['paragraphs'][0]['text'] += 'test'
                elif key == 'source':
                    data['sources'][0]['historicalAsOfEligible'] = True
                elif key == 'market':
                    data['marketPaths'] = {}
                else:
                    data['marketAnalysis']['sections'][0]['judgement'] += 'changed'
                self.assertNotEqual(data, doc)
                with self.assertRaisesRegex(ValueError, 'Authorization|Eligibility|Review|Quota'):
                    gate.check_article(data)

    def test_previous_baseline(self):
        with gate.previous() as root:
            self.assertEqual(set(gate.public_files(root)), set(gate.previous_pins()))
            self.assertFalse((root / gate.DATA).exists())
            self.assertTrue((root / 'scripts/verify_bank_stress_release.py').is_file())

    def test_scoped_receipt(self):
        receipt = json.loads((gate.ROOT / gate.RECEIPT).read_bytes())
        self.assertEqual(gate.verify(receipt, gate.ROOT / 'dist')['article'], (334, 1021, 181))
        for key, value in [('publicationAuthorized', False), ('baseline', 'none'), ('fullStageReady', True),
                           ('strictEligible', True), ('reviewSHA256', '0' * 64), ('sourcePins', {}),
                           ('sourcePins', {**receipt['sourcePins'], 'other.ts': '0' * 64}), ('distPins', {})]:
            with self.subTest(field=key), self.assertRaises(ValueError):
                gate.verify({**receipt, key: value}, gate.ROOT / 'dist')
