"""Current discovery must route frozen tests without weakening assertions."""
import importlib.util
from collections import Counter
import json
import io
from pathlib import Path
import unittest
from unittest.mock import patch
import zipfile


class SnapshotTests(unittest.TestCase):
    def test_successor_snapshot_exists(self):
        self.assertIsNotNone(importlib.util.find_spec('macro_refresh_v3_snapshot'),
                             'A cc4-frozen successor snapshot is required')

    def test_exact_baseline_and_unnested_delta(self):
        import macro_refresh_v3_snapshot as s
        files = s.snapshot_files()
        manifest = json.loads(s.members((s.ROOT / s.SNAPSHOT).read_bytes())['__manifest__.json'])
        self.assertEqual(set(files), set(manifest['filePins']))
        self.assertEqual(manifest['baselineCommit'], 'cc4fc2e440ba998b7449d74ce675b390a495f11e')
        for n, h in manifest['filePins'].items():
            self.assertEqual(s.sha(files[n]), h, n)
        self.assertFalse(any(n.endswith('.zip') for n in manifest['overlayFiles']))
        self.assertIn('release/snapshots/policy-reality-inverse-01.zip', manifest['externalFiles'])

    def test_version_partition_keeps_current_data_and_every_id(self):
        import macro_refresh_v3_snapshot as s
        self.assertTrue(hasattr(s, 'split_history'), 'Successor historical routing is missing')
        loader = unittest.TestLoader()
        suite = loader.discover(str(s.ROOT / 'scripts'), pattern='test_*.py')
        self.assertFalse(loader.errors)
        expected = Counter(case.id() for case in s.flatten(suite))
        current, historical = s.split_history(suite)
        self.assertEqual(Counter(case.id() for case in historical), Counter(s.history_ids()))
        self.assertEqual(Counter(case.id() for case in s.flatten(current)) +
                         Counter(case.id() for case in historical), expected)
        for name in ('test_cpi_seasonality', 'test_pce_distribution', 'test_heatmap_history',
                     'test_ifind_full_history_outputs', 'test_macro_precision_contracts'):
            self.assertNotIn(name, s.HISTORY_MODULES)
        for name in ('test_verify_policy_reality_publish', 'test_verify_shared_comments_publish',
                     'test_verify_aggressive_publish', 'test_verify_comments_publish',
                     'test_verify_cpi_correction_publish'):
            self.assertIn(name, s.HISTORY_MODULES)

    def test_frozen_bytes_and_original_zip_names_fail_closed(self):
        import macro_refresh_v3_snapshot as s
        original = Path.read_bytes
        for name in (s.SNAPSHOT, 'release/snapshots/policy-reality-inverse-01.zip'):
            with self.subTest(name=name), patch.object(
                    Path, 'read_bytes', lambda p: original(p) + b'x' if p == s.ROOT / name else original(p)):
                with self.assertRaisesRegex(ValueError, 'binding differs|archive differs'):
                    s.snapshot_files()
        for name in ('/absolute', '../private', 'C:/private', 'a\\b', 'a\x00hidden'):
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, 'w') as archive:
                archive.writestr('valid', b'x')
            raw = stream.getvalue()
            if '\x00' in name:
                # Preserve the raw NUL name in both ZIP headers; ZipInfo's
                # normalized filename must not hide the original suffix.
                raw = raw.replace(b'valid', b'a\x00hid')
            elif '\\' in name:
                # Windows ZipFile.writestr normalizes separators on creation.
                # Mutate original local/central headers, not the normalized API.
                raw = raw.replace(b'valid', b'a\\hid')
            else:
                stream = io.BytesIO()
                with zipfile.ZipFile(stream, 'w') as archive:
                    archive.writestr(name, b'x')
                raw = stream.getvalue()
            with self.subTest(name=name), self.assertRaises(ValueError):
                s.members(raw)

    def test_historical_assertion_mutation_and_ledger_fail_closed(self):
        import macro_refresh_v3_snapshot as s
        loader = unittest.TestLoader()
        suite = loader.discover(str(s.ROOT / 'scripts'), pattern='test_verify*publish*.py')
        self.assertFalse(loader.errors)
        original = Path.read_bytes
        target = s.ROOT / 'scripts/test_verify_policy_reality_publish.py'
        with patch.object(Path, 'read_bytes', lambda p: original(p) + b'\n# mutation' if p == target else original(p)):
            with self.assertRaisesRegex(ValueError, 'Historical assertions changed'):
                s.split_history(suite)
        ids = s.history_ids()
        output = '\n'.join(f'{name.rsplit(".", 1)[1]} ({name}) ... ok' for name in ids)
        self.assertEqual(Counter(s.execution_report(output, ids)['ids']), Counter(ids))
        for changed in (output + '\n' + output.splitlines()[0], '\n'.join(output.splitlines()[1:]),
                        output.replace('... ok', '... skipped'), output + '\nFAILED'):
            with self.assertRaisesRegex(ValueError, 'discovery/execution differs'):
                s.execution_report(changed, ids)


if __name__ == '__main__':
    unittest.main()