"""Offline rolling-window retention tests; source bytes, not hand-entered arrays."""
import base64
import copy
from datetime import datetime, timedelta
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
import zipfile

from scripts import pce_distribution as pce
from scripts.test_pce_distribution import fixture, replace_body, mutate_cell


def rolling_bundle():
    """Test-only truncation of genuine fixture XLSX; never used for publication."""
    bundle = fixture()
    bundle.pop('tables', None)
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(bundle['resources']['chart']['body']))) as source:
        with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as target:
            for name in source.namelist():
                content = source.read(name)
                if name == 'xl/worksheets/sheet1.xml':
                    tree = ET.fromstring(content)
                    for row in tree.findall('.//s:row', pce.NS):
                        for cell in list(row):
                            ref = cell.get('r', '')
                            if len(ref) == 2 and ref[1] in '345678' and 'B' <= ref[0] <= 'N':
                                if ref[0] == 'B':
                                    row.remove(cell)
                                else:
                                    cell.set('r', chr(ord(ref[0]) - 1) + ref[1])
                    content = ET.tostring(tree)
                target.writestr(name, content)
    replace_body(bundle, 'chart', output.getvalue())
    for resource in bundle['resources'].values():
        resource['fetchedAt'] = (datetime.fromisoformat(resource['fetchedAt']) + timedelta(days=1)).isoformat()
    # A genuine revision scenario in a test workbook; current overlap must win.
    chart = pce.parse_tables(bundle)['chart']
    mutate_cell(bundle, 'chart', 'B4', chart['B4'] + 0.01)
    return bundle


class PceHistoryRetentionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch = Path(os.environ.get('TMPDIR') or pce.PROJECT_ROOT / 'data/raw/pce-history-test-tmp')
        cls.scratch.mkdir(parents=True, exist_ok=True)

    def test_old_bytes_fill_only_dropped_month_current_revisions_win(self):
        old, current = fixture(), rolling_bundle()
        previous, fresh = pce.build_distribution(old), pce.build_distribution(current)
        combined = copy.deepcopy(current)
        combined['archivedHistoryBundles'] = [old]
        original = copy.deepcopy(combined)
        with patch('urllib.request.urlopen', side_effect=AssertionError('offline')), \
                patch.object(Path, 'read_bytes', side_effect=AssertionError('pure build')):
            result = pce.build_distribution(combined)
        self.assertEqual(combined, original)
        self.assertEqual(result['periods'], previous['periods'])
        for bucket, before, now in zip(result['buckets'], previous['buckets'], fresh['buckets']):
            self.assertEqual(bucket['values'], [before['values'][0], *now['values']])
        self.assertEqual(result['latestComponents'], fresh['latestComponents'])
        self.assertEqual(result['source'], fresh['source'])
        provenance = result['periodProvenance']
        self.assertEqual([p['period'] for p in provenance], result['periods'])
        self.assertEqual(provenance[0]['fetchedAt'], previous['source']['fetchedAt'])
        self.assertEqual(provenance[0]['chartSha'], old['resources']['chart']['sha256'])
        self.assertTrue(provenance[0]['retainedFromArchive'])
        self.assertFalse(provenance[-1]['retainedFromArchive'])
        self.assertIn('本次下载12月+归档保留1月=展示13月', result['methodology']['coverage'])
        self.assertTrue(any('旧vintage' in n for n in result['notes']))

    def test_history_rejects_future_reversed_nested_and_malformed_snapshots(self):
        for kind, message in [('future', 'future|chronolog'), ('reverse', 'chronolog'),
                              ('nested', 'flat'), ('wrong-shape', 'list'),
                              ('extra-resource', 'identity'), ('identity', 'identity'),
                              ('sha', 'SHA256'), ('tables', 'tables'),
                              ('batch', 'one hour'), ('missing-month', 'date|month'),
                              ('weight', 'weight'), ('monthly-total', 'share/weight')]:
            with self.subTest(kind=kind):
                old, current = fixture(), rolling_bundle()
                if kind == 'future':
                    for resource in old['resources'].values():
                        resource['fetchedAt'] = (datetime.fromisoformat(resource['fetchedAt']) + timedelta(days=2)).isoformat()
                elif kind == 'reverse':
                    old['resources']['page']['fetchedAt'], old['resources']['detail']['fetchedAt'] = (
                        old['resources']['detail']['fetchedAt'], old['resources']['page']['fetchedAt'])
                elif kind == 'nested':
                    old['archivedHistoryBundles'] = [fixture()]
                elif kind == 'extra-resource':
                    old['resources']['other'] = copy.deepcopy(old['resources']['chart'])
                elif kind == 'identity':
                    old['resources']['chart']['url'] = pce.DETAIL_URL
                elif kind == 'sha':
                    old['resources']['chart']['sha256'] = '0' * 64
                elif kind == 'tables':
                    old['tables'] = {'chart': {}, 'detail': {}}
                elif kind == 'batch':
                    old['resources']['detail']['fetchedAt'] = (datetime.fromisoformat(old['resources']['detail']['fetchedAt']) + timedelta(hours=2)).isoformat()
                elif kind in ('missing-month', 'monthly-total', 'weight'):
                    old.pop('tables', None)
                    key, ref, value = {'missing-month': ('chart', 'C3', None),
                                       'monthly-total': ('chart', 'B4', 99),
                                       'weight': ('detail', 'D3', 7)}[kind]
                    mutate_cell(old, key, ref, value)
                current['archivedHistoryBundles'] = [old] if kind != 'wrong-shape' else {}
                with self.assertRaisesRegex(ValueError, message):
                    pce.build_distribution(current)

    def test_empty_history_has_exact_legacy_output(self):
        current = fixture()
        expected = pce.build_distribution(current)
        current['archivedHistoryBundles'] = []
        self.assertEqual(pce.build_distribution(current), expected)

    def test_reversed_archive_list_rejected(self):
        old, later, current = fixture(), fixture(), rolling_bundle()
        for resource in later['resources'].values():
            resource['fetchedAt'] = (datetime.fromisoformat(resource['fetchedAt']) + timedelta(hours=1)).isoformat()
        current['archivedHistoryBundles'] = [later, old]
        with self.assertRaisesRegex(ValueError, 'chronolog'):
            pce.build_distribution(current)

    def test_union_gap_rejected_instead_of_interpolating(self):
        old, current = fixture(), fixture()
        # Move the whole older snapshot back two years, preserving genuine rows
        # only as a deliberately invalid synthetic chronology test.
        old.pop('tables', None)
        for col in 'BCDEFGHIJKLMN':
            serial = pce.parse_tables(old)['chart'][col + '3']
            date = datetime(1899, 12, 30) + timedelta(days=serial)
            moved = date.replace(year=date.year - 2)
            mutate_cell(old, 'chart', col + '3', (moved - datetime(1899, 12, 30)).days)
        page = base64.b64decode(old['resources']['page']['body']).replace(b'September 2026', b'September 2024')
        replace_body(old, 'page', page)
        for resource in current['resources'].values():
            resource['fetchedAt'] = (datetime.fromisoformat(resource['fetchedAt']) + timedelta(days=1)).isoformat()
        pce.build_distribution(old)  # Negative case must be valid by itself.
        current['archivedHistoryBundles'] = [old]
        with self.assertRaisesRegex(ValueError, 'missing|gap'):
            pce.build_distribution(current)

    def test_retention_flattens_deduplicates_and_prunes_daily_repeats(self):
        self.assertTrue(hasattr(pce, 'retain_history'), 'Missing pure history retention API')
        old, current = fixture(), rolling_bundle()
        unchanged = copy.deepcopy((old, current))
        merged = pce.retain_history(current, old)
        self.assertEqual((old, current), unchanged)
        self.assertEqual(merged['archivedHistoryBundles'], [old])
        self.assertEqual(pce.build_distribution(merged)['periods'][0], '202509')
        for _ in range(4):
            next_bundle = copy.deepcopy(current)
            for resource in next_bundle['resources'].values():
                resource['fetchedAt'] = (datetime.fromisoformat(merged['resources']['detail']['fetchedAt']) + timedelta(days=1)).isoformat()
            merged = pce.retain_history(next_bundle, merged)
            self.assertEqual(merged['archivedHistoryBundles'], [old])
            self.assertNotIn('archivedHistoryBundles', merged['archivedHistoryBundles'][0])
        # When current officially provides every month again, no history needed.
        wider = copy.deepcopy(old)
        for resource in wider['resources'].values():
            resource['fetchedAt'] = (datetime.fromisoformat(merged['resources']['detail']['fetchedAt']) + timedelta(days=1)).isoformat()
        self.assertNotIn('archivedHistoryBundles', pce.retain_history(wider, merged))

    def test_same_bytes_deduplicated_without_relabeling_original_vintage(self):
        old, duplicate, current = fixture(), fixture(), rolling_bundle()
        for resource in duplicate['resources'].values():
            resource['fetchedAt'] = (datetime.fromisoformat(resource['fetchedAt']) + timedelta(hours=1)).isoformat()
        current['archivedHistoryBundles'] = [old, duplicate]
        result = pce.build_distribution(current)
        self.assertEqual(result['periodProvenance'][0]['fetchedAt'], pce.build_distribution(old)['source']['fetchedAt'])

    def test_same_acquisition_different_bytes_rejected(self):
        old, other, current = fixture(), fixture(), rolling_bundle()
        other.pop('tables', None)
        mutate_cell(other, 'chart', 'B4', pce.parse_tables(other)['chart']['B4'] + 0.01)
        current['archivedHistoryBundles'] = [old, other]
        with self.assertRaisesRegex(ValueError, 'conflict'):
            pce.build_distribution(current)

    def test_fetch_explicit_history_path_and_environment_survive_offline_replay(self):
        self.assertTrue(hasattr(pce, '_load_previous_bundle'), 'Missing scoped previous-bundle loader')
        old, current = fixture(), rolling_bundle()
        by_url = {r['url']: r for r in current['resources'].values()}
        def response(request, timeout):
            return io.BytesIO(base64.b64decode(by_url[request.full_url]['body']))
        with tempfile.TemporaryDirectory(dir=self.scratch) as folder:
            root = Path(folder)
            old_path = root / 'old.json'
            old_path.write_text(json.dumps({'__pceDistribution': old}), encoding='utf-8')
            for use_environment in (False, True):
                with self.subTest(environment=use_environment):
                    with patch.dict(os.environ, {'PCE_DISTRIBUTION_OLD_BUNDLE': str(old_path) if use_environment else ''}), \
                            patch('urllib.request.urlopen', side_effect=response) as network:
                        merged = pce.fetch_distribution(root / 'raw', root / 'durable',
                                                        old_bundle_path=None if use_environment else old_path)
                    self.assertEqual(network.call_count, 3)
                    self.assertEqual(merged['archivedHistoryBundles'], [old])
                    replay = pce.build_distribution(merged)
                    self.assertEqual(replay['periods'][0], '202509')
                    for field in ('archivePath', 'backupArchivePath'):
                        self.assertEqual(json.loads(Path(merged[field]).read_bytes()), merged)
            old_path.write_text('{}', encoding='utf-8')
            with patch('urllib.request.urlopen', side_effect=AssertionError('must fail before download')):
                with self.assertRaises((ValueError, KeyError)):
                    pce.fetch_distribution(root / 'failed', root / 'durable', old_bundle_path=old_path)

    def test_default_loader_is_ignored_project_raw_only_and_fail_closed(self):
        self.assertTrue(hasattr(pce, '_load_previous_bundle'), 'Missing scoped previous-bundle loader')
        import subprocess
        with tempfile.TemporaryDirectory(dir=self.scratch) as folder:
            root = Path(folder)
            subprocess.run(['git', 'init', '--quiet', str(root)], check=True, capture_output=True)
            (root / '.gitignore').write_text('data/raw/\n', encoding='utf-8')
            raw_path = root / 'data/raw/old.json'
            raw_path.parent.mkdir(parents=True)
            old = fixture()
            raw_path.write_text(json.dumps({'__pceDistribution': old}), encoding='utf-8')
            published = {'rawSnapshots': {'ifind': 'data/raw/old.json'},
                         'actual': {'pceDistribution': pce.build_distribution(old)}}
            output = root / 'src/data/usInflationData.json'
            output.parent.mkdir(parents=True)
            output.write_text(json.dumps(published), encoding='utf-8')
            with patch.object(pce, 'PROJECT_ROOT', root), patch.dict(os.environ, {'PCE_DISTRIBUTION_OLD_BUNDLE': ''}):
                self.assertEqual(pce._load_previous_bundle(root / 'data/raw/next'), old)
                for outside in (root / 'temp/raw', root / 'public/data/raw', root.parent / 'raw'):
                    with patch.object(Path, 'read_text', side_effect=AssertionError('must not read published library')):
                        self.assertIsNone(pce._load_previous_bundle(outside))
                published['actual']['pceDistribution']['buckets'][0]['values'][0] += 0.01
                output.write_text(json.dumps(published), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'published'):
                    pce._load_previous_bundle(root / 'data/raw/next')
                raw_path.unlink()
                with self.assertRaises(FileNotFoundError):
                    pce._load_previous_bundle(root / 'data/raw/next')
                (root / '.gitignore').write_text('', encoding='utf-8')
                self.assertIsNone(pce._load_previous_bundle(root / 'data/raw/next'))


if __name__ == '__main__':
    unittest.main()
