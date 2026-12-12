"""Scoped UI successor: structural negatives never replay legacy subprocesses."""
import importlib.util
import copy
import json
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
import tempfile
import unittest


class PayrollGateTests(unittest.TestCase):
    @contextmanager
    def fixture(self):
        import verify_payroll_ui_publish as v
        from payroll_ui_snapshot import previous_root
        with previous_root() as root:
            for name in v.UI_FILES | v.IMPLEMENTATION:
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((v.ROOT / name).read_bytes())
            for name, raw in v.expected_workflows(v.snapshot_files()).items():
                (root / name).write_bytes(raw)
            yield root

    def test_source_scope_exact_pins_and_rehashed_frozen_mutations(self):
        import verify_payroll_ui_publish as v
        self.assertTrue(callable(getattr(v, 'check_sources', None)), 'Missing source scope guard')
        with self.fixture() as root:
            receipt = v.make_receipt(root)
            v.check_sources(root, receipt)
            for name in ('src/data/usEmploymentData.json', 'src/data/usGdpData.json',
                         'scripts/verify_macro_refresh_v3_publish.py',
                         'scripts/test_verify_macro_refresh_v3_publish.py',
                         'release/macro-refresh-publication-03.json', 'src/App.tsx'):
                path = root / name
                original = path.read_bytes()
                path.write_bytes(original + b' ')
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'Frozen baseline changed'):
                    v.check_sources(root, v.make_receipt(root))
                path.write_bytes(original)
            for mutation in ('missing', 'extra', 'wrong'):
                bad = copy.deepcopy(receipt)
                if mutation == 'missing':
                    bad['sourcePins'].pop('src/payrollScale.ts')
                elif mutation == 'extra':
                    bad['sourcePins']['src/unapproved.ts'] = '0' * 64
                else:
                    bad['sourcePins']['src/payrollScale.ts'] = '0' * 64
                with self.subTest(mutation=mutation), self.assertRaisesRegex(ValueError, 'source pin'):
                    v.check_sources(root, bad)
            for name in ('public/dist/unapproved.js', 'public/node_modules/unapproved.js',
                         'src/dist/unapproved.js', 'public/data/raw/private.json',
                         'unapproved.txt', 'data/raw/private.json'):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'not-approved')
                with self.subTest(extra=name), self.assertRaisesRegex(ValueError, 'Unapproved public file'):
                    v.check_sources(root, v.make_receipt(root))
                path.unlink()
            name = '.github/workflows/deploy.yml'
            path = root / name
            original = path.read_bytes()
            path.write_bytes(original.replace(b'--testTimeout=12000', b'--testTimeout=99000'))
            with self.assertRaisesRegex(ValueError, 'workflow change'):
                v.check_sources(root, v.make_receipt(root))
            path.write_bytes(original)
            for name in ('dist/generated.js', 'node_modules/local.js', 'scripts/__pycache__/local.pyc'):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'local only')
            v.check_sources(root, receipt)

    def test_receipt_defaults_fail_closed(self):
        self.assertIsNotNone(importlib.util.find_spec('verify_payroll_ui_publish'),
                             'Missing scoped UI successor gate')
        import verify_payroll_ui_publish as v
        receipt = v.make_receipt()
        self.assertIs(receipt['publicationAuthorized'], False)
        self.assertIs(receipt['pageQAComplete'], False)
        with self.assertRaisesRegex(ValueError, 'authorization or QA absent'):
            v.verify(receipt)

    def dist_fixture(self, root):
        import verify_payroll_ui_publish as v
        # Synthetic unit fixture, never used as QA/build evidence.
        files = {'index.html': b'<script src="/Macro/assets/index-unit.js"></script><link href="/Macro/assets/index-unit.css">',
                 'assets/index-unit.js': b'VITE_COMMENTS_API:`https://macro-replay-comments.handizheng232.workers.dev`,VITE_CUSTOM_COMMENTS_ENABLED:`true`; ./giscus-unit.js',
                 'assets/index-unit.css': b'body{}', 'assets/giscus-unit.js': b'fallback'}
        files.update({n.removeprefix('public/'): raw for n, raw in v.snapshot_files().items()
                      if n.startswith('public/')})
        for name, raw in files.items():
            path = root / 'dist' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        return root / 'dist'

    def test_current_assets_inventory_bytes_and_private_scan(self):
        import verify_payroll_ui_publish as v
        self.assertTrue(callable(getattr(v, 'check_assets', None)), 'Missing independent current dist guard')
        with self.fixture() as root:
            dist = self.dist_fixture(root)
            receipt = v.make_receipt(root)
            v.check_assets(dist, receipt, root)
            for name in ('dist/extra.js', 'node_modules/extra.js', 'assets/extra.js'):
                path = dist / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'extra')
                with self.subTest(extra=name), self.assertRaisesRegex(ValueError, 'scope differs'):
                    v.check_assets(dist, v.make_receipt(root), root)
                path.unlink()
            svg = next(dist.rglob('*.svg'))
            original = svg.read_bytes()
            svg.write_bytes(original + b' ')
            with self.assertRaisesRegex(ValueError, 'chart bytes differ'):
                v.check_assets(dist, v.make_receipt(root), root)
            svg.write_bytes(original)
            js = dist / 'assets/index-unit.js'
            original = js.read_bytes()
            for suffix in (b' C:/private/support.pdf', b' unicodeStart', b' ghp_' + b'A' * 36):
                js.write_bytes(original + suffix)
                with self.subTest(suffix=suffix[:12]), self.assertRaisesRegex(ValueError, 'private|secret'):
                    v.check_assets(dist, v.make_receipt(root), root)
            js.write_bytes(b'./giscus-unit.js')
            with self.assertRaisesRegex(ValueError, 'production API'):
                v.check_assets(dist, v.make_receipt(root), root)
            js.write_bytes(original.replace(b'ENABLED:`true`', b'ENABLED:`false`'))
            with self.assertRaisesRegex(ValueError, 'production comments switch'):
                v.check_assets(dist, v.make_receipt(root), root)
            js.write_bytes(original.replace(b'VITE_COMMENTS_API:', b'UNAPPROVED_API:'))
            with self.assertRaisesRegex(ValueError, 'production API binding'):
                v.check_assets(dist, v.make_receipt(root), root)
            js.write_bytes(original + b' ')
            with self.assertRaisesRegex(ValueError, 'asset pin'):
                v.check_assets(dist, receipt, root)
            js.write_bytes(original)
            bad = copy.deepcopy(receipt)
            bad['distPins']['../escape.js'] = '0' * 64
            with self.assertRaisesRegex(ValueError, 'unsafe path'):
                v.check_assets(dist, bad, root)

    def test_authorized_evidence_is_bound_to_exact_source_and_build(self):
        import verify_payroll_ui_publish as v
        with self.fixture() as root:
            dist = self.dist_fixture(root)
            receipt = v.make_receipt(root)
            result = v.verify(receipt, root, dist, candidate=True)
            self.assertEqual(result.get('status'), 'PASS_PAYROLL_UI_CANDIDATE', 'Candidate contract validation missing')
            self.assertIs(result['publicationAuthorized'], False)
            receipt['publicationAuthorized'] = receipt['pageQAComplete'] = True
            receipt['qualityEvidence'] = {key: {'status': 'PASS', 'sha256': 'a' * 64,
                                                'candidateSHA256': v.candidate_digest(receipt)}
                                          for key in v.EVIDENCE_KEYS}
            self.assertEqual(v.verify(receipt, root, dist)['status'], 'PASS_PAYROLL_UI_PUBLICATION_01')
            for key, value, reason in (('scope', 'other', 'scope'), ('schemaVersion', 'other', 'scope'),
                                       ('baselineCommit', '0' * 40, 'baseline'),
                                       ('snapshotSHA256', '0' * 64, 'baseline'),
                                       ('historicalResearchAuthorizationExpanded', True, 'expand'),
                                       ('dataRefreshAuthorized', True, 'expand')):
                bad = copy.deepcopy(receipt)
                bad[key] = value
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, reason):
                    v.verify(bad, root, dist)
            for key, value in (('status', 'FAIL'), ('sha256', 'wrong'), ('candidateSHA256', '0' * 64)):
                bad = copy.deepcopy(receipt)
                bad['qualityEvidence']['frontend'][key] = value
                with self.subTest(evidence=key), self.assertRaisesRegex(ValueError, 'evidence'):
                    v.verify(bad, root, dist)
            bad = copy.deepcopy(receipt)
            bad['qualityEvidence'].pop('browser')
            with self.assertRaisesRegex(ValueError, 'evidence coverage'):
                v.verify(bad, root, dist)
            path = root / 'src/payrollScale.ts'
            path.write_bytes(path.read_bytes() + b'\n// reviewed source changed\n')
            bad = v.make_receipt(root, publication_authorized=True, qa_complete=True, evidence=receipt['qualityEvidence'])
            with self.assertRaisesRegex(ValueError, 'evidence'):
                v.verify(bad, root, dist)
            path.write_bytes(path.read_bytes() + b'\n// ghp_' + b'A' * 36)
            with self.assertRaisesRegex(ValueError, 'secret'):
                v.verify(v.make_receipt(root), root, dist, candidate=True)

    def test_cli_candidate_is_never_publication_and_missing_receipt_fails(self):
        with self.fixture() as root:
            self.dist_fixture(root)
            command = [sys.executable, '-B', 'scripts/verify_payroll_ui_publish.py', '--dist', 'dist']
            result = subprocess.run(command + ['--legacy-tests'], cwd=root, capture_output=True, text=True, encoding='utf-8')
            self.assertNotEqual(result.returncode, 0, 'Publication CLI must fail without authorization')
            self.assertIn('Publication receipt absent', result.stderr)
            result = subprocess.run(command + ['--candidate-quality'], cwd=root, capture_output=True, text=True, encoding='utf-8')
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertIs(report['publicationAuthorized'], False)
            self.assertIs(report['completePredecessorGateReplayed'], False)

    def test_linked_dist_root_cannot_escape_the_asset_directory(self):
        import verify_payroll_ui_publish as v
        with self.fixture() as root, tempfile.TemporaryDirectory(prefix='payroll-outside-') as outside:
            dist = self.dist_fixture(root)
            receipt = v.make_receipt(root)
            v.check_assets(dist, receipt, root)
            link = Path(outside) / 'linked-dist'
            if os.name == 'nt':
                subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(dist)], check=True, capture_output=True)
            else:
                link.symlink_to(dist, target_is_directory=True)
            try:
                with self.assertRaisesRegex(ValueError, 'Asset root is linked'):
                    v.check_assets(link, receipt, root)
            finally:
                if os.name == 'nt':
                    os.rmdir(link)
                else:
                    link.unlink()


if __name__ == '__main__':
    unittest.main()
