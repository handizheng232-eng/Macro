"""Structural checks only: never nest the complete predecessor chain."""
import importlib.util
import json
import unittest


class SnapshotTests(unittest.TestCase):
    def test_partition_preserves_all_current_data_and_frozen_ids(self):
        import macro_refresh_v4_snapshot as s
        self.assertTrue(callable(getattr(s, 'split_history', None)), 'Missing complete v4 data partition')
        from collections import Counter
        from macro_publication_snapshot import flatten
        loader = unittest.TestLoader()
        suite = loader.discover(str(s.ROOT / 'scripts'), pattern='test_*.py')
        self.assertFalse(loader.errors)
        expected = Counter(c.id() for c in flatten(suite))
        current, historical = s.split_history(suite)
        self.assertEqual(Counter(c.id() for c in flatten(current)) + Counter(c.id() for c in historical), expected)
        self.assertEqual(Counter(c.id() for c in historical), Counter(s.history_ids()))
        self.assertTrue({'test_slowing_release', 'test_payroll_ui_publish', 'test_payroll_ui_snapshot',
                         'test_verify_macro_refresh_v3_publish'} <= s.HISTORY_MODULES)
        for name in ('test_cpi_seasonality', 'test_pce_distribution', 'test_pce_history_retention',
                     'test_ifind_full_history_outputs', 'test_macro_range_exceptions'):
            self.assertNotIn(name, s.HISTORY_MODULES)
        self.assertTrue(callable(getattr(s, 'replay_previous_gate', None)))
        from unittest.mock import patch
        from pathlib import Path
        original = Path.read_bytes
        target = s.ROOT / 'scripts/test_slowing_release.py'
        with patch.object(Path, 'read_bytes', lambda p: original(p) + b' ' if p == target else original(p)):
            with self.assertRaisesRegex(ValueError, 'Historical assertions changed'):
                s.split_history(loader.discover(str(s.ROOT / 'scripts'), pattern='test_*.py'))
        ids = s.history_ids()
        for output in ('', 'setUpClass (test_slowing_release.SlowingRelease) ... ERROR',
                       '\\n'.join(f'{n.rsplit(".", 1)[1]} ({n}) ... skipped' for n in ids)):
            with self.assertRaisesRegex(ValueError, 'discovery/execution'):
                s.execution_report(output, ids)

    def test_six_parent_identity_cases_are_versioned_not_dropped(self):
        import macro_refresh_v4_snapshot as s
        self.assertTrue(hasattr(s, 'ENTITY_LEGACY_CASES'), 'Missing exact CPI identity-version partition')
        from macro_publication_snapshot import flatten
        loader = unittest.TestLoader()
        suite = loader.discover(str(s.ROOT / 'scripts'), pattern='test_*.py')
        current, historical = s.split_history(suite)
        selected = {c.id() for c in historical if c.id().startswith('test_cpi_seasonality.')}
        self.assertEqual(selected, set(s.ENTITY_LEGACY_CASES))
        self.assertEqual(len(selected), 6)
        self.assertTrue(any(c.id().startswith('test_cpi_seasonality.') for c in flatten(current)))
        self.assertTrue(any(c.id().startswith('test_cpi_entity_current_v4.') for c in flatten(current)))

    def test_macro_raw_copy_is_exact_referenced_and_confined(self):
        import macro_refresh_v4_snapshot as s
        self.assertTrue(hasattr(s, 'copy_macro_raw'), 'Missing confined original raw recovery')
        from pathlib import Path
        import tempfile
        from verify_cpi_correction_publish import DATA_FILES
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'source'; target = Path(folder) / 'target'
            root.mkdir(); target.mkdir()
            ref = 'data/raw/approved/original.json'
            path = root / ref; path.parent.mkdir(parents=True); path.write_bytes(b'original raw\r\n')
            extra = root / 'data/raw/unreferenced.json'; extra.write_bytes(b'private not selected')
            docs = {n:{'rawSnapshots': {'ifind':ref}} for n in DATA_FILES}
            pins = s.copy_macro_raw(root,target,docs)
            self.assertEqual(pins,{ref:s.sha(path.read_bytes())})
            self.assertEqual((target/ref).read_bytes(),path.read_bytes())
            self.assertFalse((target/'data/raw/unreferenced.json').exists())
            for bad in ('../private.json','data/raw/../secret.json','data/raw/./original.json',
                        'data/raw//original.json','data/raw\\evil.json','C:/private.json',
                        '/data/raw/original.json','docs/private.json','data/raw/file:stream'):
                wrong = {n:{'rawSnapshots':{'ifind':bad}} for n in DATA_FILES}
                with self.subTest(ref=bad),self.assertRaisesRegex(ValueError,'raw reference'):
                    s.copy_macro_raw(root,target,wrong)
            import os,subprocess
            linked = root/'data/raw/linked'
            if os.name == 'nt':
                subprocess.run(['cmd','/c','mklink','/J',str(linked),str(path.parent)],check=True,capture_output=True)
            else: linked.symlink_to(path.parent,target_is_directory=True)
            try:
                wrong = {n:{'rawSnapshots':{'ifind':'data/raw/linked/original.json'}} for n in DATA_FILES}
                with self.assertRaisesRegex(ValueError,'raw path is linked'):
                    s.copy_macro_raw(root,target,wrong)
            finally:
                if os.name == 'nt': os.rmdir(linked)
                else: linked.unlink()

    def test_five_legacy_archive_ids_have_current_full_replay_equivalents(self):
        import macro_refresh_v4_snapshot as s
        self.assertTrue(hasattr(s,'ARCHIVE_LEGACY_CASES'),'Missing original-builder archive partition')
        from macro_publication_snapshot import flatten
        suite = unittest.TestLoader().discover(str(s.ROOT/'scripts'),pattern='test_*.py')
        current,historical = s.split_history(suite)
        expected = {c.id() for c in historical if c.id().startswith('test_heatmap_history.ArchivedReplayTests.')}
        self.assertEqual(expected,set(s.ARCHIVE_LEGACY_CASES))
        self.assertEqual(len(expected),5)
        self.assertTrue(any(c.id().startswith('test_heatmap_history.PublishedHistoryTests.') for c in flatten(current)))
        ids = {c.id().split('.')[-1] for c in flatten(current) if '.CurrentArchiveReplayTests.' in c.id()}
        self.assertEqual(ids,{name.rsplit('.',1)[1] for name in expected})

    def test_public_ci_discovery_retains_all_local_archive_coverage(self):
        import macro_refresh_v4_snapshot as s
        from macro_publication_snapshot import flatten
        public = unittest.TestLoader().discover(str(s.ROOT/'scripts'), pattern='test_*v4*.py')
        public_ids = {case.id() for case in flatten(public)}
        self.assertFalse(any('.CurrentArchiveReplayTests.' in name for name in public_ids),
                         'Private raw tests leaked into the public-only CI suite')
        complete = unittest.TestLoader().discover(str(s.ROOT/'scripts'), pattern='test_*.py')
        current, historical = s.split_history(complete)
        archive = {case.id().rsplit('.', 1)[1] for case in flatten(current)
                   if '.CurrentArchiveReplayTests.' in case.id()}
        self.assertEqual(archive, {name.rsplit('.', 1)[1] for name in s.ARCHIVE_LEGACY_CASES})
        self.assertEqual(len(archive), 5)
        self.assertTrue(public_ids <= {case.id() for case in flatten(current)})
        self.assertTrue(s.ARCHIVE_LEGACY_CASES <= {case.id() for case in historical})

    def test_exact_3143_snapshot_and_original_workflow(self):
        self.assertIsNotNone(importlib.util.find_spec('macro_refresh_v4_snapshot'),
                             'Missing exact 3143 successor snapshot')
        import macro_refresh_v4_snapshot as s
        files = s.snapshot_files()
        index = json.loads((s.ROOT / s.SNAPSHOT).read_bytes())
        self.assertEqual(s.BASE_COMMIT, '3143b1a12555719d394e8fcce22db37a229a67c5')
        self.assertEqual(set(files), set(index['gitBlobs']))
        self.assertIn('src/data/historyReplaySlowingHikesReviewed.json', files)
        self.assertTrue(all(not n.startswith('release/snapshots/') for n in index['overlayZlibBase64']))
        for n, raw in files.items():
            self.assertEqual(s.blob_id(raw), index['gitBlobs'][n], n)
        for candidate in (False, True):
            commands = s.inherited_commands(candidate=candidate)
            self.assertEqual(commands[0], ['python', '-B', '-m', 'unittest', 'discover', '-s',
                                          'scripts', '-p', 'test_slowing_release*.py', '-v'])
            self.assertEqual(commands[1], ['python', '-B', 'scripts/verify_slowing_release.py'] +
                             (['--candidate-quality'] if candidate else []) + ['--legacy-tests', '--dist', 'dist'])
