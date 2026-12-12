"""Exact public 1ee recovery, distinct from the inherited cc4 snapshot."""
import importlib.util
from pathlib import Path
from unittest.mock import patch
import unittest


class SnapshotTests(unittest.TestCase):
    def test_exact_public_snapshot_exists(self):
        self.assertIsNotNone(importlib.util.find_spec('payroll_ui_snapshot'),
                             'Missing exact 1ee public snapshot helper')
        import payroll_ui_snapshot as s
        files = s.snapshot_files()
        self.assertEqual(s.BASE_COMMIT, '1ee2130014fc4a9488928c3956e1a64c5b7e0a29')
        self.assertIn('release/macro-refresh-publication-03.json', files)
        self.assertNotIn('src/payrollScale.ts', files)
        self.assertFalse(any(n.startswith('data/raw/') for n in files))
        self.assertEqual(len([n for n in files if n.startswith('src/data/') and n.endswith('.json')]), 18)

    def test_portable_paths_and_bound_snapshot_bytes(self):
        import payroll_ui_snapshot as s
        self.assertEqual(s.safe('release/snapshots/valid.json'), Path('release/snapshots/valid.json'))
        for name in ('/absolute', '../escape', 'C:/escape', 'a\\b', 'a\x00hidden',
                     'a/CON', 'a/AUX.txt', 'a/b?', 'a/ends.', 'data/raw/private.json'):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'path'):
                s.safe(name)
        original = Path.read_bytes
        with patch.object(Path, 'read_bytes', lambda p: original(p) + b' ' if p == s.ROOT / s.SNAPSHOT else original(p)):
            with self.assertRaisesRegex(ValueError, 'Immutable 1ee snapshot binding'):
                s.snapshot_files()

    def test_original_workflow_commands_are_preserved_exactly(self):
        import payroll_ui_snapshot as s
        self.assertTrue(callable(getattr(s, 'inherited_commands', None)), 'Missing original workflow command inventory')
        tests = ['python', '-B', '-m', 'unittest', 'discover', '-s', 'scripts', '-p', 'test_*v3*.py', '-v']
        self.assertEqual(s.inherited_commands(), [tests,
                         ['python', '-B', 'scripts/verify_macro_refresh_v3_publish.py', '--legacy-tests', '--dist', 'dist']])
        self.assertEqual(s.inherited_commands(candidate=True), [tests,
                         ['python', '-B', 'scripts/verify_macro_refresh_v3_publish.py', '--candidate-quality', '--legacy-tests']])


if __name__ == '__main__':
    unittest.main()
