"""Small structural negatives; no case replays a predecessor subprocess chain."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import unittest
from contextlib import contextmanager


class RefreshTests(unittest.TestCase):
    @contextmanager
    def fixture(self):
        import verify_macro_refresh_v4_publish as v
        from macro_refresh_v4_snapshot import previous_root
        with previous_root() as root:
            for name in v.IMPLEMENTATION:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((v.ROOT / name).read_bytes())
            for name, raw in v.expected_infrastructure(v.snapshot_files()).items():
                (root / name).write_bytes(raw)
            from test_payroll_ui_publish import PayrollGateTests
            PayrollGateTests().dist_fixture(root)  # Synthetic unit bytes, not QA evidence.
            yield root

    def test_inflation_only_scope_freezes_four_documents_even_if_rehashed(self):
        import verify_macro_refresh_v4_publish as v
        self.assertEqual(v.SCOPE, 'inflation-only-medical-correction')
        with self.fixture() as root:
            v.check_sources(root, v.make_receipt(root))
            for name in sorted(v.DATA_FILES - {'src/data/usInflationData.json'}):
                path = root / name; original = path.read_bytes()
                path.write_bytes(original + b' ')
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'Frozen baseline changed'):
                    v.check_sources(root, v.make_receipt(root))
                path.write_bytes(original)
            with self.assertRaisesRegex(ValueError, 'corrected entity candidate required'):
                v.verify(self.signed(root), root)

    def test_corrected_candidate_needs_separately_pinned_source_approval(self):
        import verify_macro_refresh_v4_publish as v
        import cpi_medical_v4 as m
        from test_cpi_medical_v4 import MedicalContractTests
        from unittest.mock import patch
        self.assertTrue(hasattr(v, 'ENTITY_APPROVAL_SHA256'), 'Missing independent entity approval pin')
        docs, _ = MedicalContractTests().current_fixture()
        with self.fixture() as root:
            path = root / 'src/data/usInflationData.json'
            path.write_bytes(m.canonical(docs['src/data/usInflationData.json']))
            with patch.object(v, 'ENTITY_APPROVAL_SHA256', None), self.assertRaisesRegex(ValueError, 'approval pin'):
                v.candidate_quality(root)
            approval = m.approval_template(docs['src/data/usInflationData.json'], root)
            approval.update(correctionAuthorized=True, sourceReviewComplete=True)
            approval['evidence'] = {k:'a'*64 for k in m.SOURCE_EVIDENCE}  # UNIT TEST ONLY
            raw = m.canonical(approval); (root / m.AUTHORIZATION).write_bytes(raw)
            with patch.object(v, 'ENTITY_APPROVAL_SHA256', v.sha(raw)):
                result = v.verify(self.signed(root), root)
                self.assertTrue(result['publicationAuthorized'])
                self.assertIn('medicalServices', result['currentDataQuality'])
                for name in m.REVIEWED_FILES:
                    path = root / name; original = path.read_bytes(); path.write_bytes(original + b'\n')
                    with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'reviewed source pin'):
                        v.verify(self.signed(root), root)
                    path.write_bytes(original)

    def test_cli_candidate_never_authorizes(self):
        import sys
        with self.fixture() as root:
            command = [sys.executable, '-B', 'scripts/verify_macro_refresh_v4_publish.py', '--dist', 'dist']
            missing = subprocess.run(command + ['--legacy-tests'], cwd=root, capture_output=True, text=True, encoding='utf8')
            self.assertNotEqual(missing.returncode, 0, 'Publication CLI must require a new receipt')
            self.assertIn('Publication receipt absent', missing.stderr)
            candidate = subprocess.run(command + ['--candidate-quality'], cwd=root, capture_output=True, text=True, encoding='utf8')
            self.assertEqual(candidate.returncode, 0, candidate.stderr)
            result = json.loads(candidate.stdout)
            self.assertIs(result['publicationAuthorized'], False)
            self.assertIs(result['completePredecessorGateReplayed'], False)
            self.assertFalse((root / 'release/macro-refresh-publication-04.json').exists())

    def signed(self, root):
        import verify_macro_refresh_v4_publish as v
        receipt = v.make_receipt(root, publication_authorized=True, qa_complete=True)
        receipt['qualityEvidence'] = {key: {'status': 'PASS', 'sha256': 'a' * 64,
                                           'candidateSHA256': v.candidate_digest(receipt)}
                                      for key in v.EVIDENCE_KEYS}
        return receipt

    def test_current_quality_and_bound_evidence(self):
        import verify_macro_refresh_v4_publish as v
        with self.fixture() as root:
            self.assertEqual(v.verify(v.make_receipt(root), root, candidate=True).get('macroFiles'), 5,
                             'Current five-document validation missing')
            good = self.signed(root)
            with self.assertRaisesRegex(ValueError, 'corrected entity candidate required'):
                v.verify(good, root)
            self.assertIs(v.verify(good, root, candidate=True)['publicationAuthorized'], False)
            for key, value, reason in (('scope', 'other', 'scope'), ('baselineCommit', '0'*40, 'baseline'),
                                       ('snapshotSHA256', '0'*64, 'baseline'),
                                       ('historicalResearchAuthorizationExpanded', True, 'research')):
                bad = copy.deepcopy(good); bad[key] = value
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, reason):
                    v.verify(bad, root)
            for mode in ('missing', 'extra', 'stale', 'failed'):
                bad = copy.deepcopy(good)
                if mode == 'missing': bad['qualityEvidence'].pop('browser')
                elif mode == 'extra': bad['qualityEvidence']['unapproved'] = {}
                elif mode == 'failed': bad['qualityEvidence']['data']['status'] = 'FAIL'
                else: bad['qualityEvidence']['frontend']['candidateSHA256'] = '0'*64
                with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, 'evidence'):
                    v.verify(bad, root)
            # Former ordinary refresh is deliberately narrowed: even valid numerical
            # revisions outside inflation cannot enter this single-module release.
            from macro_refresh_v2_quality import walk
            name = 'src/data/usConsumptionData.json'; path = root / name; original = path.read_bytes()
            doc = json.loads(original)
            series = next(o for _, o in walk(doc) if 'dates' in o and 'values' in o)
            i = next(i for i,vv in enumerate(series['values']) if vv is not None)
            series['values'][i] += 0.01
            path.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf8')
            with self.assertRaisesRegex(ValueError, 'Frozen baseline changed'):
                v.verify(self.signed(root), root)
            for mutation, reason in (('missing', 'previous observations became missing'),
                                     ('deleted', 'available series history was removed'), ('identity', 'identity differs')):
                doc = json.loads(original)
                series = next(o for _, o in walk(doc) if 'dates' in o and 'values' in o)
                if mutation == 'missing': series['values'][i] = None
                elif mutation == 'deleted': series['dates'].pop(i); series['values'].pop(i)
                else: series['unit'] = 'wrong'
                path.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf8')
                with self.subTest(mutation=mutation), self.assertRaisesRegex(ValueError, 'Frozen baseline changed'):
                    v.verify(self.signed(root), root)
            path.write_bytes(original)
            path = root / 'src/data/usInflationData.json'; original = path.read_bytes()
            doc = json.loads(original)
            doc['actual']['cpiHeatmap']['rows'][0]['source']['mom']['seasonalAdjustment'] = 'NSA'
            path.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf8')
            with self.assertRaisesRegex(ValueError, 'requires versioned entity correction'):
                v.verify(self.signed(root), root)
            path.write_bytes(original)
            bad = v.make_receipt(root, publication_authorized=True, qa_complete=True, evidence=good['qualityEvidence'])
            (root / 'scripts/test_verify_macro_refresh_v4_publish.py').write_bytes(b'# changed test\n')
            bad = v.make_receipt(root, publication_authorized=True, qa_complete=True, evidence=good['qualityEvidence'])
            with self.assertRaisesRegex(ValueError, 'evidence'):
                v.verify(bad, root)

    def test_rehashed_assets_and_real_directory_links(self):
        import verify_macro_refresh_v4_publish as v
        with self.fixture() as root:
            self.assertEqual(v.verify(v.make_receipt(root), root, candidate=True).get('macroFiles'), 5,
                             'Current structural acceptance missing')
            dist = root / 'dist'
            for name in ('assets/extra.js', 'public/extra.svg', 'node_modules/extra.js'):
                path = dist / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(b'extra')
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'scope|path'):
                    v.verify(v.make_receipt(root), root, candidate=True)
                path.unlink()
            chart = next(p for p in dist.rglob('*.svg')); raw = chart.read_bytes(); chart.write_bytes(raw + b' ')
            with self.assertRaisesRegex(ValueError, 'chart bytes'):
                v.verify(v.make_receipt(root), root, candidate=True)
            chart.write_bytes(raw)
            # Root and child junctions must fail even when they point inside the tree.
            for name, target, reason in (('linked-dist', dist, 'Asset root is linked'),
                                         ('public/linked', root / 'src', 'Source path is linked')):
                link = root / name
                if os.name == 'nt':
                    subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(target)], check=True, capture_output=True)
                else: link.symlink_to(target, target_is_directory=True)
                try:
                    with self.assertRaisesRegex(ValueError, reason):
                        if name == 'linked-dist': v.check_assets(link, v.make_receipt(root), root)
                        else: v.check_sources(root, v.make_receipt(root))
                finally:
                    if os.name == 'nt': os.rmdir(link)
                    else: link.unlink()

    def test_receipt_exact_scope_and_frozen_sources(self):
        self.assertIsNotNone(importlib.util.find_spec('verify_macro_refresh_v4_publish'),
                             'Missing five-document v4 gate')
        import verify_macro_refresh_v4_publish as v
        with self.fixture() as root:
            receipt = v.make_receipt(root)
            self.assertIs(receipt['publicationAuthorized'], False)
            self.assertIs(receipt['pageQAComplete'], False)
            with self.assertRaisesRegex(ValueError, 'authorization or QA absent'):
                v.verify(receipt, root)
            v.check_sources(root, receipt)
            for key in ('sourcePins', 'dataPins', 'approvalPins', 'vintages'):
                for mode in ('missing', 'extra', 'wrong'):
                    bad = copy.deepcopy(receipt)
                    if mode == 'extra':
                        bad[key]['src/extra.json'] = '0' * 64
                    elif mode == 'missing':
                        bad[key].pop(next(iter(bad[key])))
                    else:
                        bad[key][next(iter(bad[key]))] = '0' * 64
                    with self.subTest(key=key, mode=mode), self.assertRaisesRegex(ValueError, 'coverage|pin|Vintage'):
                        v.check_sources(root, bad)
            for name in ('src/payrollScale.ts', 'src/data/historyReplaySlowingHikesReviewed.json',
                         'scripts/pce_distribution.py', 'scripts/verify_cpi_correction_publish.py',
                         'release/cpi-seasonality-authorization-01.json', 'release/slowing-hikes-publication-01.json'):
                path = root / name
                raw = path.read_bytes(); path.write_bytes(raw + b' ')
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'Frozen baseline changed'):
                    v.check_sources(root, v.make_receipt(root))
                path.write_bytes(raw)
            for name in ('public/dist/extra.js', 'public/node_modules/extra.js', 'src/dist/extra.js',
                         'public/data/raw/extra.json', 'data/other.json'):
                path = root / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(b'{}')
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'Unapproved public file'):
                    v.check_sources(root, v.make_receipt(root))
                path.unlink()
            for name in v.INFRASTRUCTURE:
                path = root / name; raw = path.read_bytes(); path.write_bytes(raw + b'\n# drift')
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'infrastructure'):
                    v.check_sources(root, v.make_receipt(root))
                path.write_bytes(raw)
            for name in ('node_modules/local.js', 'dist/local.js', 'scripts/__pycache__/local.pyc', 'data/raw/private.json'):
                path = root / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(b'local')
            v.check_sources(root, receipt)
