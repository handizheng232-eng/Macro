"""Regression: original release tests must execute on their own exact releases."""
import copy
import importlib.util
import json
from pathlib import Path
import unittest
from collections import Counter

import cpi_medical_v4 as entity
from macro_publication_snapshot import flatten
from verify_cpi_correction_publish import DATA_FILES

ROOT = Path(__file__).resolve().parents[1]


class ReleaseHistory(unittest.TestCase):
    def test_frozen_editions_and_current_successor(self):
        self.assertIsNotNone(importlib.util.find_spec('macro_refresh_v5_snapshot'),
                             'Missing edition-aware data runner')
        import macro_refresh_v5_snapshot as s
        loader = unittest.TestLoader()
        suite = loader.discover(str(ROOT / 'scripts'), pattern='test_*.py')
        self.assertFalse(loader.errors)
        expected = Counter(case.id() for case in flatten(suite))
        current, historic = s.split_history(suite)
        active = {x.id() for x in flatten(current)}
        self.assertEqual(expected, Counter(active) + Counter(x.id() for x in historic))
        self.assertEqual(Counter(x.id() for x in historic), Counter(s.history_ids()))
        self.assertTrue(s.NEW_CPI in active and s.OLD_CPI not in active)
        self.assertEqual({x.id() for x in historic if x.id().startswith('test_cpi_entity_current_v4.')},
                         {s.OLD_CPI})
        self.assertEqual(len([n for n in active if '.CurrentArchiveReplayTests.' in n]), 5)
        self.assertTrue(all(n.split('.')[0] not in s.EDITIONS for n in active))
        self.assertEqual(set(s.EDITIONS), {'test_aggressive_depth_release', 'test_dual_depth_release',
                         'test_long_end_release', 'test_bank_stress_release', 'test_slowing_views'})
        with self.assertRaisesRegex(ValueError, 'partition'):
            s.split_history(unittest.TestSuite(c for c in flatten(suite) if c.id() != s.NEW_CPI))

    def test_snapshot_and_commands(self):
        import macro_refresh_v5_snapshot as s
        files = s.snapshot_files()
        self.assertEqual(s.BASE, '10026755bd57c3f1af3f7fe1ac72e2ca0fa04b40')
        self.assertEqual(len(files), 395)
        self.assertTrue(set(files).isdisjoint(s.ADDITIONS))
        for candidate in (True, False):
            commands = s.commands(files, candidate)
            self.assertEqual(commands[0][-2:], ['test_aggressive_depth_release*.py', '-v'])
            self.assertEqual(commands[1], ['python', '-B', 'scripts/verify_aggressive_depth_release.py'] +
                             (['--candidate-quality'] if candidate else []) + ['--legacy-tests', '--dist', 'dist'])
        with self.assertRaisesRegex(ValueError, 'snapshot'):
            s.decode_snapshot((ROOT / s.SNAPSHOT).read_bytes() + b' ')


class CurrentQuality(unittest.TestCase):
    def test_current_gate_rejects_headline_latest_and_future_reproductions(self):
        import verify_cpi_correction_publish as old
        from macro_refresh_v4_snapshot import snapshot_files
        docs = {n:json.loads((ROOT / n).read_bytes()) for n in old.DATA_FILES}
        baseline = {n:json.loads(raw) for n,raw in snapshot_files().items() if n in old.DATA_FILES}
        from macro_refresh_v5_quality import project
        baseline = project(docs, baseline)
        approval,_ = old.load_authorization(ROOT)
        check = entity.validate_current if 'medicalServices' in docs[old.INFLATION]['dataQuality'] else old.validate_current
        check(docs, baseline, approval, ROOT)
        for key,name in [('cpi_mom','cpiMom'), ('core_cpi_mom','coreCpiMom')]:
            for kind in ('latest','future'):
                wrong = copy.deepcopy(docs)
                record = wrong[old.INFLATION]['dataQuality']['cpiSeasonality']['series'][key]
                status = wrong[old.INFLATION]['actual']['releaseStatus']
                if kind == 'latest': record['latest'] = status[name] = record['latest'] + 9.9
                else:
                    record['last'] = record['metadata']['edate'] = '20991231'
                    status.update(period='209912',missingYoyReason='not-available-for-period')
                reason = ('CPI row ' if key == 'cpi_mom' else 'CPI core ') + ('latest observation' if kind == 'latest' else 'observation boundary')
                with self.subTest(key=key,kind=kind), self.assertRaisesRegex(ValueError, reason):
                    check(wrong, baseline, approval, ROOT)

    def test_current_units_and_sampled_daily_history(self):
        self.assertIsNotNone(importlib.util.find_spec('macro_refresh_v5_quality'), 'Missing 2022-base check')
        import macro_refresh_v5_quality as q
        from macro_refresh_v5_snapshot import snapshot_files
        docs = {n: json.loads((ROOT / n).read_bytes()) for n in DATA_FILES}
        before = {n: json.loads(raw) for n, raw in snapshot_files().items() if n in DATA_FILES}
        untouched = copy.deepcopy(before)
        self.assertTrue(q.validate(docs, before)['datedSeries'])
        self.assertEqual(untouched, before)
        for key in (q.GDP, q.LATE):
            bad = copy.deepcopy(docs)
            q.ip(bad, key)['source']['rawUnit'] = '2017年=100'
            with self.assertRaisesRegex(ValueError, 'IP identity'):
                q.project(bad, before)
        for field in ('dates', 'values'):
            bad = copy.deepcopy(docs)
            q.targets(bad)[2][field].pop(-2)
            with self.assertRaisesRegex(ValueError, 'policy sample'):
                q.project(bad, before)
        bad = copy.deepcopy(docs)
        q.ip(bad, q.GDP)['source']['name'] = 'wrong'
        with self.assertRaisesRegex(ValueError, 'identity differs'):
            q.validate(bad, before)
        bad = copy.deepcopy(docs)
        q.korea(bad)['values'][-1] = 100.21945
        with self.assertRaisesRegex(ValueError, 'Korea'):
            q.project(bad, before)


class Publication(unittest.TestCase):
    def test_candidate_does_not_grant_publication(self):
        self.assertIsNotNone(importlib.util.find_spec('verify_macro_refresh_v5_publish'), 'Missing new gate')
        import verify_macro_refresh_v5_publish as v
        candidate = v.make_receipt()
        self.assertFalse(v.validate_receipt(candidate, candidate=True))
        with self.assertRaisesRegex(ValueError, 'authorization'):
            v.validate_receipt(candidate, candidate=False)
        authorized = dict(candidate, publicationAuthorized=True, pageQAComplete=True)
        with self.assertRaisesRegex(ValueError, 'evidence'):
            v.validate_receipt(authorized, candidate=False)
        evidence = {key: {'status': 'PASS', 'sha256': v.sha(key.encode()),
                          'candidateSHA256': v.candidate_digest(candidate)} for key in v.EVIDENCE}
        authorized['qualityEvidence'] = evidence
        self.assertTrue(v.validate_receipt(authorized, candidate=False))
        self.assertFalse(v.validate_receipt(authorized, candidate=True))
        for key in v.EVIDENCE:
            bad = copy.deepcopy(authorized)
            bad['qualityEvidence'][key]['candidateSHA256'] = '0' * 64
            with self.assertRaisesRegex(ValueError, 'evidence'):
                v.validate_receipt(bad, candidate=False)
        for field, value in [('historicalResearchAuthorizationExpanded', True), ('dataPins', {}),
                             ('scope', 'everything'), ('sourcePins', {}), ('distPins', {}),
                             ('vintages', {}), ('baselineCommit', 'other')]:
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'binding'):
                v.validate_receipt({**authorized, field: value}, candidate=False)

    def test_protection_even_if_rehashed(self):
        import verify_macro_refresh_v5_publish as v
        from macro_refresh_v5_snapshot import previous_root, ADDITIONS, DATA_FILES, INFRA
        import shutil
        with previous_root() as root:
            for name in ADDITIONS | DATA_FILES | INFRA:
                shutil.copyfile(ROOT / name, root / name)
            v.make_receipt(root)
            for name in ['src/data/usConsumptionData.json', 'src/App.tsx', '.github/workflows/deploy.yml',
                         'release/aggressive-depth-publication-01.json', v.quality.SOURCES]:
                path = root / name
                raw = path.read_bytes()
                path.write_bytes(raw + b' ')
                with self.subTest(name=name), self.assertRaises(ValueError):
                    v.make_receipt(root)
                path.write_bytes(raw)
            extra = root / 'public/dist/private.txt'
            extra.parent.mkdir(exist_ok=True)
            extra.write_bytes(b'not public')
            with self.assertRaisesRegex(ValueError, 'inventory'):
                v.make_receipt(root)
