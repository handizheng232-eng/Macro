"""The rolling successor is unapproved by default, with independent semantic guards."""
import importlib.util
import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest


class RefreshTests(unittest.TestCase):
    def setUp(self):
        import verify_macro_refresh_v3_publish as v
        from macro_refresh_v3_snapshot import snapshot_files
        self.tmp = tempfile.TemporaryDirectory(prefix='v3-test-only-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for name, raw in snapshot_files().items():
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        for name in v.IMPLEMENTATION | v.INFRASTRUCTURE | set(v.SOURCE_REPAIR_PINS):
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(v.ROOT / name, target)

    def receipt(self):
        import verify_macro_refresh_v3_publish as v
        pins = {n: v.sha((self.root / n).read_bytes()) for n in v.DATA_FILES}
        evidence = {key: {'status': 'PASS', 'sha256': 'a' * 64, 'dataPins': pins}
                    for key in v.EVIDENCE_KEYS}
        return v.make_receipt(self.root, publication_authorized=True, qa_complete=True, evidence=evidence)

    def test_receipt_defaults_closed(self):
        self.assertIsNotNone(importlib.util.find_spec('verify_macro_refresh_v3_publish'),
                             'Missing rolling publication admission')
        import verify_macro_refresh_v3_publish as v
        receipt = v.make_receipt(self.root)
        self.assertIs(receipt['publicationAuthorized'], False)
        self.assertIs(receipt['pageQAComplete'], False)
        with self.assertRaisesRegex(ValueError, 'authorization or QA absent'):
            v.verify(receipt, self.root)

    def test_scope_pin_and_evidence_coverage(self):
        import verify_macro_refresh_v3_publish as v
        receipt = self.receipt()
        self.assertEqual(v.verify(receipt, self.root)['macroFiles'], 5)
        for key, value, reason in (('scope', 'other', 'scope'),
                                   ('schemaVersion', 'other', 'scope'),
                                   ('baselineCommit', '0' * 40, 'baseline'),
                                   ('snapshotSHA256', '0' * 64, 'baseline'),
                                   ('historicalResearchAuthorizationExpanded', True, 'research')):
            bad = copy.deepcopy(receipt)
            bad[key] = value
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, reason):
                v.verify(bad, self.root)
        for key in ('dataPins', 'infrastructurePins', 'implementationPins', 'approvalPins',
                    'vintages', 'qualityEvidence'):
            for extra in (False, True):
                bad = copy.deepcopy(receipt)
                if extra:
                    bad[key]['unapproved'] = '0' * 64
                else:
                    bad[key].pop(next(iter(bad[key])))
                with self.subTest(key=key, extra=extra), self.assertRaisesRegex(ValueError, key + ' coverage'):
                    v.verify(bad, self.root)
        for key, value in (('status', 'FAIL'), ('sha256', 'invalid'), ('dataPins', {})):
            bad = copy.deepcopy(receipt)
            bad['qualityEvidence']['sourceAudit'][key] = value
            with self.subTest(evidence=key), self.assertRaisesRegex(ValueError, 'evidence'):
                v.verify(bad, self.root)

    def test_valid_baseline_and_ordinary_numeric_revision(self):
        import verify_macro_refresh_v3_publish as v
        from macro_refresh_v2_quality import walk
        self.assertEqual(v.verify(self.receipt(), self.root)['macroFiles'], 5)
        name = 'src/data/usConsumptionData.json'
        doc = json.loads((self.root / name).read_bytes())
        series = next(obj for _, obj in walk(doc) if 'dates' in obj and 'values' in obj)
        i = next(i for i, value in enumerate(series['values']) if value is not None)
        series['values'][i] += 0.01
        (self.root / name).write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
        self.assertEqual(v.verify(self.receipt(), self.root)['macroFiles'], 5)

    def test_rehashed_history_loss_daily_downsample_missing_and_identity(self):
        import verify_macro_refresh_v3_publish as v
        from macro_refresh_v2_quality import walk
        name = 'src/data/usLateModulesData.json'
        path = self.root / name
        original = path.read_bytes()
        self.assertEqual(v.verify(self.receipt(), self.root)['macroFiles'], 5)
        for mutation, reason in (('removed', 'available series history was removed'),
                                 ('downsample', 'available series history was removed'),
                                 ('missing', 'previous observations became missing'),
                                 ('identity', 'identity differs')):
            doc = json.loads(original)
            series = next(obj for _, obj in walk(doc) if 'dates' in obj and 'values' in obj
                          and len(obj['dates']) > 5 and obj.get('frequency') == '日')
            if mutation == 'removed':
                series['dates'].pop(0)
                series['values'].pop(0)
            elif mutation == 'downsample':
                series['dates'] = series['dates'][::2]
                series['values'] = series['values'][::2]
            elif mutation == 'missing':
                i = next(i for i, value in enumerate(series['values']) if value is not None)
                series['values'][i] = None
            else:
                series['unit'] = 'unapproved'
            path.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
            with self.subTest(mutation=mutation), self.assertRaisesRegex(ValueError, reason):
                v.verify(self.receipt(), self.root)
        path.write_bytes(original)

    def test_rehashed_cpi_sa_identity_and_coordinated_headline(self):
        import verify_macro_refresh_v3_publish as v
        path = self.root / 'src/data/usInflationData.json'
        original = path.read_bytes()
        self.assertEqual(v.verify(self.receipt(), self.root)['macroFiles'], 5)
        doc = json.loads(original)
        doc['actual']['cpiHeatmap']['rows'][0]['source']['mom']['seasonalAdjustment'] = 'NSA'
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Explicit SA source metadata'):
            v.verify(self.receipt(), self.root)
        doc = json.loads(original)
        doc['dataQuality']['cpiSeasonality']['series']['core_cpi_mom']['latest'] += 0.1
        doc['actual']['releaseStatus']['coreCpiMom'] += 0.1
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'CPI core latest observation mismatch'):
            v.verify(self.receipt(), self.root)

    def test_rehashed_gdp_employment_pce_and_table_retention(self):
        import verify_macro_refresh_v3_publish as v
        self.assertEqual(v.verify(self.receipt(), self.root)['macroFiles'], 5)
        for kind, name, reason in (
                ('gdp', 'src/data/usGdpData.json', 'GDP published-precision closure failed'),
                ('payroll', 'src/data/usEmploymentData.json', 'employment residual not independently reproducible'),
                ('tableMissing', 'src/data/usEmploymentData.json', 'previous historical table observations became missing'),
                ('tableShort', 'src/data/usEmploymentData.json', 'available table history removed'),
                ('pce', 'src/data/usInflationData.json', 'PCE monthly weights do not close')):
            path = self.root / name
            original = path.read_bytes()
            doc = json.loads(original)
            if kind == 'gdp':
                chart = next(c for section in doc['sections'].values() for c in section.get('charts', [])
                             if c['id'] == 'growth-contributions')
                values = chart['totalSeries']['values']
                values[-1] += 10
            elif kind == 'pce':
                doc['actual']['pceDistribution']['buckets'][0]['values'][-1] += 1
            else:
                table = doc['sections']['officialSurveys']['sectorMonitor']
                history = table['history']
                if kind == 'payroll':
                    check = history['reconciliation']['checks'][0]['values']
                    i = next(i for i, value in enumerate(check) if value is not None)
                    check[i] += 1
                elif kind == 'tableMissing':
                    row = history['rows'][0]
                    i = next(i for i, value in enumerate(row['values'])
                             if value is not None and history['periods'][i] not in table['periods'])
                    row['values'][i] = None
                else:
                    history['periods'].pop()
                    for row in history['rows']:
                        row['values'].pop()
            path.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, reason):
                v.verify(self.receipt(), self.root)
            path.write_bytes(original)

    def test_research_legacy_source_and_extra_public_file_are_immutable(self):
        import verify_macro_refresh_v3_publish as v
        self.assertEqual(v.verify(self.receipt(), self.root)['macroFiles'], 5)
        for name in ('src/data/historyReplayAggressiveHikesQt.json',
                     'release/cpi-seasonality-authorization-01.json',
                     'scripts/refresh_ifind_us_inflation.py'):
            path = self.root / name
            raw = path.read_bytes()
            path.write_bytes(raw + b' ')
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'immutable research/source'):
                v.verify(self.receipt(), self.root)
            path.write_bytes(raw)
        (self.root / 'public/private.txt').write_text('test-only')
        with self.assertRaisesRegex(ValueError, 'Unapproved public file'):
            v.verify(self.receipt(), self.root)

    def test_root_raw_input_is_private_not_public_or_receipt_scope(self):
        import verify_macro_refresh_v3_publish as v
        from macro_refresh_v3_snapshot import snapshot_files
        self.assertIsNotNone(v.candidate_quality(self.root))
        private = self.root / 'data/raw/provider/private-input.json'
        private.parent.mkdir(parents=True)
        private.write_text('{"private": true}', encoding='utf-8')
        self.assertIsNotNone(v.candidate_quality(self.root))
        self.assertFalse(any(n.startswith('data/raw/') for n in snapshot_files(self.root)))
        self.assertNotIn('data/raw', v.IMPLEMENTATION)
        receipt = self.receipt()
        self.assertNotIn('data/raw', json.dumps(receipt))
        for name in ('data/other.json', 'public/data/raw/private-input.json'):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('{}', encoding='utf-8')
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'Unapproved public file'):
                v.candidate_quality(self.root)
            path.unlink()

    def test_reviewed_source_repairs_are_bound_to_exact_bytes(self):
        import verify_macro_refresh_v3_publish as v
        from macro_refresh_v3_snapshot import snapshot_files
        names = {'scripts/refresh_ifind_us_late_modules.py',
                 'scripts/test_macro_range_exceptions.py',
                 'scripts/fixtures/macro_range_exceptions.json',
                 'scripts/pce_distribution.py',
                 'scripts/test_pce_history_retention.py'}
        base = snapshot_files(self.root)
        for name in names:
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(v.ROOT / name, target)
        v.check_scope(self.root, base)
        self.assertEqual(set(v.SOURCE_REPAIR_PINS), names)
        for name in names:
            path = self.root / name
            original = path.read_bytes()
            self.assertEqual(v.sha(original), v.SOURCE_REPAIR_PINS[name])
            path.write_bytes(original + b' ')
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'Reviewed source repair pin differs'):
                v.verify(self.receipt(), self.root)
            path.write_bytes(original)
            path.unlink()
            with self.subTest(missing=name), self.assertRaisesRegex(ValueError, 'Missing reviewed source repair'):
                v.check_scope(self.root, base)
            path.write_bytes(original)
        # Reverting only the builder or changing another builder is not an
        # authorized range repair, even with a freshly generated receipt.
        builder = 'scripts/refresh_ifind_us_late_modules.py'
        (self.root / builder).write_bytes(base[builder])
        with self.assertRaisesRegex(ValueError, 'Reviewed source repair pin differs'):
            v.verify(self.receipt(), self.root)

    def target_range_fixture(self, indices=(2, 3)):
        name = 'src/data/usLateModulesData.json'
        doc = json.loads((self.root / name).read_bytes())
        for index in indices:
            series = doc['modules']['fed']['sections'][0]['charts'][0]['series'][index]
            self.assertEqual(series['dates'][-1], '20261111')
            series['dates'][-1] = '20261130'
            series['dates'].append('20261206')
            series['values'].append(series['values'][-1])
            series['latestObservation'] = series['source']['latestObservation'] = '20261206'
        return name, doc

    def test_target_range_projection_accepts_only_two_reviewed_series(self):
        import verify_macro_refresh_v3_publish as v
        from macro_refresh_v3_snapshot import snapshot_files
        name = 'src/data/usLateModulesData.json'
        original = (self.root / name).read_bytes()
        for index, code in ((2, 'DFEDTARL'), (3, 'DFEDTARU')):
            name, doc = self.target_range_fixture((index,))
            (self.root / name).write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
            with self.subTest(code=code):
                result = v.candidate_quality(self.root)
                projections = result['baselineProjections']
                self.assertEqual(len(projections), 1)
                self.assertEqual(projections[0]['code'], code)
                self.assertEqual(projections[0]['oldDate'], '20261111')
                self.assertEqual(projections[0]['replacementDate'], '20261130')
                baseline = {n: json.loads(raw) for n, raw in snapshot_files(self.root).items() if n in v.DATA_FILES}
                current = {n: json.loads((self.root / n).read_bytes()) for n in v.DATA_FILES}
                frozen, before = copy.deepcopy(baseline), copy.deepcopy(current)
                projected, details = v.project_target_range_baseline(current, baseline)
                self.assertEqual(baseline, frozen)
                self.assertEqual(current, before)
                self.assertEqual(details, projections)
                expected = copy.deepcopy(frozen)
                expected[name]['modules']['fed']['sections'][0]['charts'][0]['series'][index]['dates'][-1] = '20261130'
                self.assertEqual(projected, expected)
            (self.root / name).write_bytes(original)

    def test_target_range_projection_rejects_non_month_end_and_unrelated_pce_loss(self):
        import verify_macro_refresh_v3_publish as v
        name, valid = self.target_range_fixture()
        path = self.root / name
        path.write_text(json.dumps(valid, ensure_ascii=False), encoding='utf-8')
        self.assertEqual(len(v.candidate_quality(self.root)['baselineProjections']), 2)
        for index in (2, 3):
            doc = copy.deepcopy(valid)
            doc['modules']['fed']['sections'][0]['charts'][0]['series'][index]['dates'][-2] = '20261129'
            path.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, 'Fed target projection replacement is not month-end'):
                v.candidate_quality(self.root)
        path.write_text(json.dumps(valid, ensure_ascii=False), encoding='utf-8')
        inflation_path = self.root / 'src/data/usInflationData.json'
        inflation = json.loads(inflation_path.read_bytes())
        inflation['actual']['pceDistribution']['periods'].pop(0)
        inflation_path.write_text(json.dumps(inflation, ensure_ascii=False), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'available PCE history removed'):
            v.candidate_quality(self.root)

    def test_target_range_projection_retention_failures_are_specific(self):
        import verify_macro_refresh_v3_publish as v
        name, valid = self.target_range_fixture()
        path = self.root / name
        path.write_text(json.dumps(valid, ensure_ascii=False), encoding='utf-8')
        self.assertEqual(len(v.candidate_quality(self.root)['baselineProjections']), 2)
        for index in (2, 3):
            for mutation, reason in (
                    ('earlier_removed', 'Fed target projection removed nonterminal history'),
                    ('cross_month', 'Fed target projection needs one same-month forward sample'),
                    ('backward', 'Fed target projection needs one same-month forward sample'),
                    ('duplicate_month', 'Fed target projection needs one same-month forward sample'),
                    ('replacement_null', 'Fed target projection replacement is missing'),
                    ('earlier_null', 'previous observations became missing'),
                    ('wrong_id', 'Fed target projection identity differs'),
                    ('wrong_code', 'Fed target projection identity differs'),
                    ('wrong_provider', 'Fed target projection identity differs'),
                    ('wrong_name', 'Fed target projection identity differs'),
                    ('wrong_url', 'Fed target projection identity differs'),
                    ('wrong_unit', 'Fed target projection identity differs'),
                    ('wrong_frequency', 'Fed target projection identity differs'),
                    ('wrong_transform', 'Fed target projection identity differs'),
                    ('wrong_path', 'Fed target projection identity differs')):
                doc = copy.deepcopy(valid)
                series_list = doc['modules']['fed']['sections'][0]['charts'][0]['series']
                series = series_list[index]
                if mutation == 'earlier_removed':
                    series['dates'].pop(-3)
                    series['values'].pop(-3)
                elif mutation == 'cross_month':
                    series['dates'].pop(-2)
                    series['values'].pop(-2)
                elif mutation == 'backward':
                    series['dates'][-2] = '20261110'
                elif mutation == 'duplicate_month':
                    series['dates'].insert(-2, '20261120')
                    series['values'].insert(-2, series['values'][-2])
                elif mutation == 'replacement_null':
                    series['values'][-2] = None
                elif mutation == 'earlier_null':
                    series['values'][-3] = None
                elif mutation == 'wrong_path':
                    series_list[2], series_list[3] = series_list[3], series_list[2]
                elif mutation in ('wrong_code', 'wrong_provider', 'wrong_name', 'wrong_url'):
                    series['source'][mutation.removeprefix('wrong_')] = 'unapproved'
                else:
                    field = {'wrong_id': 'id', 'wrong_unit': 'unit',
                             'wrong_frequency': 'frequency', 'wrong_transform': 'transformLabel'}[mutation]
                    series[field] = 'unapproved'
                path.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
                with self.subTest(index=index, mutation=mutation), self.assertRaisesRegex(ValueError, reason):
                    v.candidate_quality(self.root)

    def test_generated_names_only_exempt_at_exact_local_locations(self):
        import verify_macro_refresh_v3_publish as v
        from macro_refresh_v3_snapshot import snapshot_files
        base = snapshot_files(self.root)
        v.check_scope(self.root, base)
        for name in ('dist/generated.js', 'node_modules/dependency/index.js',
                     '.git/test-object', 'scripts/__pycache__/module.pyc',
                     '__pycache__/module.pyc', 'comments-worker/node_modules/dependency/index.js',
                     'comments-worker/.wrangler/state.sqlite'):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('local-only', encoding='utf-8')
        v.check_scope(self.root, base)
        for name in ('public/dist/unapproved.js', 'public/node_modules/unapproved.js',
                     'public/__pycache__/unapproved.js', 'public/.git/unapproved.js',
                     'public/.wrangler/unapproved.js', 'public/unapproved.pyc',
                     'src/dist/unapproved.js', 'src/node_modules/unapproved.js',
                     'src/__pycache__/unapproved.pyc', 'scripts/unapproved.pyc',
                     'other/data/raw/unapproved.json', 'public/raw.xlsx',
                     'public/provider.local'):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('unapproved', encoding='utf-8')
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'Unapproved public file'):
                # A fresh receipt cannot authorize a new source/public file.
                v.verify(self.receipt(), self.root)
            path.unlink()

    def test_rehashed_infrastructure_outside_gate_only_change(self):
        import verify_macro_refresh_v3_publish as v
        self.assertEqual(v.verify(self.receipt(), self.root)['macroFiles'], 5)
        path = self.root / '.github/workflows/deploy.yml'
        original = path.read_bytes()
        for before, after in ((b'--testTimeout=12000', b'--testTimeout=99000'),
                              (b'node-version: 22', b'node-version: 24'),
                              (b'npm test --prefix comments-worker', b'npm --version')):
            path.write_bytes(original.replace(before, after))
            with self.subTest(before=before), self.assertRaisesRegex(ValueError, 'infrastructure change'):
                v.verify(self.receipt(), self.root)
        path.write_bytes(original)
        path = self.root / '.github/workflows/verify-macro-candidate.yml'
        path.write_bytes(path.read_bytes().replace(b'contents: read', b'contents: write'))
        with self.assertRaisesRegex(ValueError, 'infrastructure change'):
            v.verify(self.receipt(), self.root)

    def fixture_dist(self):
        from macro_refresh_v3_snapshot import snapshot_files
        dist = self.root / 'dist'
        files = {'index.html': '<script src="/Macro/assets/main.js"></script><link href="/Macro/assets/main.css">',
                 'assets/main.js': 'https://macro-replay-comments.handizheng232.workers.dev ./giscus-test.js',
                 'assets/main.css': 'body{}', 'assets/giscus-test.js': 'fallback'}
        files.update({n.removeprefix('public/'): raw.decode('utf-8')
                      for n, raw in snapshot_files(self.root).items() if n.startswith('public/')})
        for n, raw in files.items():
            (dist / n).parent.mkdir(parents=True, exist_ok=True)
            (dist / n).write_bytes(raw.encode('utf-8'))
        return dist, files

    def test_rehashed_dist_non_assets_inventory_is_frozen(self):
        import verify_macro_refresh_v3_publish as v
        dist, files = self.fixture_dist()
        self.assertEqual(v.verify_assets(dist, self.receipt(), self.root), len(files))
        for name in ('dist/unapproved.js', 'node_modules/unapproved.js',
                     '__pycache__/unapproved.js', 'unapproved.js',
                     'data/raw/private-input.js'):
            path = dist / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('unapproved', encoding='utf-8')
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'non-assets scope'):
                # Includes output of public/dist and public/node_modules, even
                # if the source file is no longer present and pins are rebuilt.
                v.verify_assets(dist, self.receipt(), self.root)
            path.unlink()
        chart = next(n for n in files if n.endswith('.svg'))
        path = dist / chart
        path.unlink()
        with self.assertRaisesRegex(ValueError, 'non-assets scope'):
            v.verify_assets(dist, self.receipt(), self.root)
        renamed = path.with_suffix('.js')
        renamed.write_text('unapproved', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'non-assets scope'):
            v.verify_assets(dist, self.receipt(), self.root)
        renamed.unlink()
        path.write_bytes(files[chart].encode('utf-8'))
        self.assertEqual(v.verify_assets(dist, self.receipt(), self.root), len(files))
        # Coordinated public and built chart rewriting still cannot change a
        # frozen resource's content/type, even under its original .svg name.
        path.write_text('console.log("not an SVG")', encoding='utf-8')
        (self.root / 'public' / chart).write_bytes(path.read_bytes())
        with self.assertRaisesRegex(ValueError, 'chart bytes differ'):
            v.verify_assets(dist, self.receipt(), self.root)

    def test_dist_exact_pins_private_scan_and_production_comments(self):
        import verify_macro_refresh_v3_publish as v
        dist, files = self.fixture_dist()
        result = v.verify(self.receipt(), self.root, dist)
        self.assertEqual(result.get('distFilesScanned'), len(files))
        path = dist / 'assets/main.js'
        path.write_text(files['assets/main.js'] + ' C:/private/raw.pdf', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'private support'):
            v.verify(self.receipt(), self.root, dist)
        path.write_text('./giscus-test.js', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'production API'):
            v.verify(self.receipt(), self.root, dist)
        path.write_text(files['assets/main.js'], encoding='utf-8')
        receipt = self.receipt()
        path.write_text('changed', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'asset pin'):
            v.verify(receipt, self.root, dist)


if __name__ == '__main__':
    unittest.main()