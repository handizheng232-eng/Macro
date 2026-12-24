"""The two authorizations apply to the exact reviewed revisions, not to siblings."""
import copy
import json
import unittest

import verify_dual_depth_release as gate


class DualDepthTests(unittest.TestCase):
    def test_reviews_and_boundary_mutations(self):
        for name, path in gate.ARTICLES.items():
            doc = json.loads((gate.ROOT / path).read_bytes())
            self.assertEqual(gate.check_article(name, doc), gate.COUNTS[name])
            for field, reason in [('permission', 'Authorization'), ('quota', 'Quota'),
                                  ('eligibility', 'Eligibility'), ('mirror', 'Mirror'),
                                  ('status', 'Authorization'), ('body', 'Review mismatch'),
                                  ('expectations', 'Review mismatch'), ('markets', 'Review mismatch'),
                                  ('citation', 'Review mismatch')]:
                with self.subTest(article=name, field=field):
                    x = copy.deepcopy(doc)
                    s = x['marketAnalysis']['sections'][2]
                    if field == 'permission':
                        x['reviewProjection']['publicationAuthorized'] = False
                    elif field == 'quota':
                        x['localReview']['verifiedCoverage']['rows'][-1]['Wind']['accepted'] += 1
                    elif field == 'eligibility':
                        x['localReview']['strictHistoricalEligible'] = True
                    elif field == 'mirror':
                        x['reviewProjection']['monthlyProgress'][2]['paragraphs'][0]['text'] += '!'
                    elif field == 'status':
                        x['localPresentation']['researchStatus'] = 'draft'
                    elif field == 'markets':
                        x['marketPaths'] = {}
                    elif field == 'expectations':
                        s['deepDive']['expectationTimeline'][0]['reviewedParagraphs'][0]['text'] += '!'
                    elif field == 'body':
                        s['deepDive']['realityTimeline'][0]['reviewedParagraphs'][0]['text'] += '!'
                    else:
                        s['deepDive']['realityTimeline'][0]['reviewedParagraphs'][0]['sourceIds'].pop()
                    self.assertNotEqual(x, doc)
                    with self.assertRaisesRegex(ValueError, reason):
                        gate.check_article(name, x)

    def test_inverse_keeps_every_predecessor_byte(self):
        with gate.previous() as old:
            self.assertEqual(set(gate.public_files(old)), set(gate.previous_pins()))
            for path, digest in gate.previous_pins().items():
                self.assertEqual(gate.sha((old / path).read_bytes()), digest)
            self.assertTrue((old / 'scripts/test_long_end_release.py').exists())
        for path in gate.ARTICLES.values():
            inverse = gate.snapshot()['inverse'][path]
            raw = (gate.ROOT / path).read_bytes()
            inverse[0][1] = '0' * 64
            with self.assertRaisesRegex(ValueError, 'Inverse field'):
                gate.restore_article(raw, inverse)

    def test_current_release(self):
        rec = json.loads((gate.ROOT / gate.RECEIPT).read_bytes())
        self.assertEqual(gate.verify(rec, gate.ROOT / 'dist')['articles'], gate.COUNTS)
        for field, value in [('publicationAuthorized', False), ('baseline', 'other'),
                             ('fullStageReady', True), ('strictEligible', True),
                             ('reviews', {'bank': gate.REVIEWS['bank']}), ('sourcePins', {}),
                             ('sourcePins', {**rec['sourcePins'], 'extra.ts': '0' * 64}),
                             ('distPins', {}), ('distPins', {**rec['distPins'], 'index.html': '0' * 64})]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                gate.verify({**rec, field: value}, gate.ROOT / 'dist')
