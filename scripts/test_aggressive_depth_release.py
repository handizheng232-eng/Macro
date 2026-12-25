"""A new public edition is not a new data vintage or a strict history upgrade."""
import copy
import json
import unittest

import verify_aggressive_depth_release as gate


class AggressiveDepthTests(unittest.TestCase):
    def test_review_scope_and_untrusted_edits(self):
        doc = json.loads((gate.ROOT / gate.ARTICLE).read_bytes())
        original = copy.deepcopy(doc)
        self.assertEqual(gate.check_article(doc), (390, 1082, 129, 58, 101, 132, 48))
        self.assertEqual(doc, original)
        for key, reason in [('permission', 'Publication'), ('status', 'Publication'),
                            ('eligibility', 'Eligibility'), ('quota', 'Quota'), ('mirror', 'Mirror'),
                            ('missing', 'Citation'), ('anchor', 'Citation'), ('month', 'Months'),
                            ('views', 'Review bytes'), ('markets', 'Review bytes'),
                            ('actual', 'Review bytes'), ('policy', 'Review bytes')]:
            with self.subTest(key=key):
                changed = copy.deepcopy(doc)
                local = changed['localReview']
                topic = changed['marketAnalysis']['sections'][2]
                if key == 'permission':
                    local['publicReleaseAllowed'] = False
                elif key == 'status':
                    changed['localPresentation']['researchStatus'] = '本地审阅'
                elif key == 'eligibility':
                    changed['sources'][0]['historicalAsOfEligible'] = True
                elif key == 'quota':
                    local['verifiedCoverage']['rows'][0]['Wind']['accepted'] += 1
                elif key == 'mirror':
                    changed['reviewProjection']['monthlyProgress'][1]['paragraphs'].pop()
                elif key == 'missing':
                    topic['aspectSummaries']['mechanism']['sourceIds'] = ['unlisted']
                elif key == 'anchor':
                    changed['sources'].append(changed['sources'][0])
                elif key == 'month':
                    topic['deepDive']['realityTimeline'].reverse()
                elif key == 'markets':
                    changed['marketPaths'] = {}
                elif key == 'policy':
                    changed['marketAnalysis']['sections'][0]['deepDive']['realityTimeline'][0]['text'] += '!'
                else:
                    field = 'expectationTimeline' if key == 'views' else 'realityTimeline'
                    topic['deepDive'][field][0]['reviewedParagraphs'][0]['text'] += '!'
                self.assertNotEqual(changed, original)
                with self.assertRaisesRegex(ValueError, reason):
                    gate.check_article(changed)

    def test_inverse_matches_all_predecessor_files(self):
        with gate.previous() as root:
            pins = gate.previous_pins()
            self.assertEqual(set(gate.public_files(root)), set(pins))
            for path, digest in pins.items():
                self.assertEqual(gate.sha((root / path).read_bytes()), digest, path)
        with self.assertRaisesRegex(ValueError, 'Previous article'):
            gate.prior_article({'text': 'other'})

    def test_release_boundaries(self):
        release = json.loads((gate.ROOT / gate.RECEIPT).read_bytes())
        self.assertEqual(gate.verify(release, gate.ROOT / 'dist')['article'], gate.COUNTS)
        for key, value in [('publicationAuthorized', False), ('review', 'different'),
                           ('fullStageReady', True), ('strictEligible', True), ('baseline', 'other'),
                           ('sourcePins', {}), ('sourcePins', {**release['sourcePins'], 'other': '0' * 64}),
                           ('sourcePins', {**release['sourcePins'], gate.PRIOR: '0' * 64}),
                           ('distPins', {**release['distPins'], 'index.html': '0' * 64})]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                gate.verify({**release, key: value}, gate.ROOT / 'dist')
