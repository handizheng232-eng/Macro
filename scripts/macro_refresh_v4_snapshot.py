"""Exact public 3143 recovery from the existing 1ee snapshot and thin delta."""
import base64
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import tempfile
import zlib
from payroll_ui_snapshot import snapshot_files as preceding_files, safe, sha
from verify_comments_publish import require, public_commands

ROOT = Path(__file__).resolve().parents[1]
BASE_COMMIT = '3143b1a12555719d394e8fcce22db37a229a67c5'
SNAPSHOT = 'release/snapshots/macro-refresh-base-3143b1a.json'
SNAPSHOT_SHA = '97059b2ce07a040e15334575aa9c9e732dd215e40cf1f9140d4b89aae00a9a6e'


def blob_id(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


def snapshot_files(root=ROOT):
    raw = (Path(root) / SNAPSHOT).read_bytes()
    require(sha(raw) == SNAPSHOT_SHA, 'Immutable 3143 snapshot binding differs')
    index = json.loads(raw)
    require(index['baselineCommit'] == BASE_COMMIT and
            index['precedingCommit'] == '1ee2130014fc4a9488928c3956e1a64c5b7e0a29', '3143 baseline differs')
    files = preceding_files(Path(root))
    for name in index['deleted']:
        safe(name)
        del files[name]
    for name, encoded in index['overlayZlibBase64'].items():
        safe(name)
        require(not name.startswith('release/snapshots/'), 'Nested snapshots forbidden')
        files[name] = zlib.decompress(base64.b64decode(encoded, validate=True))
    for name, pin in index['externalFiles'].items():
        raw = (Path(root) / safe(name)).read_bytes()
        require(sha(raw) == pin, 'Referenced snapshot differs: ' + name)
        files[name] = raw
    require(set(files) == set(index['filePins']) == set(index['gitBlobs']), '3143 file inventory differs')
    for name, raw in files.items():
        safe(name)
        require(sha(raw) == index['filePins'][name] and blob_id(raw) == index['gitBlobs'][name],
                '3143 exact Git blob differs: ' + name)
    return files


@contextmanager
def previous_root(root=ROOT):
    with tempfile.TemporaryDirectory(prefix='macro-v4-exact-3143-') as folder:
        target = Path(folder).resolve()
        for name, raw in snapshot_files(root).items():
            path = target / safe(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        yield target


def macro_raw_references(documents):
    """Only explicit five-document data/raw references; never research discovery."""
    from pathlib import PurePosixPath
    from verify_cpi_correction_publish import DATA_FILES
    require(set(documents) == DATA_FILES, 'macro raw document coverage differs')
    references = set()
    for document in documents.values():
        refs = document.get('rawSnapshots')
        require(isinstance(refs, dict) and refs, 'macro raw reference inventory missing')
        for ref in refs.values():
            require(isinstance(ref, str) and ref.startswith('data/raw/') and
                    '\\' not in ref and ':' not in ref and '\x00' not in ref,
                    'macro raw reference is not a confined relative path')
            parts = PurePosixPath(ref).parts
            require('/'.join(parts) == ref and '..' not in parts and len(parts) > 2,
                    'macro raw reference escapes or is noncanonical')
            references.add(ref)
    return references


def macro_raw_path(root, ref):
    """Reject every symlink/junction segment, even one resolving inside root."""
    root = Path(root).absolute()
    path = root / ref
    for candidate in (root, *[root.joinpath(*Path(ref).parts[:i]) for i in range(1, len(Path(ref).parts) + 1)]):
        require(not candidate.is_symlink() and candidate.absolute() == candidate.resolve(),
                'macro raw path is linked: ' + str(candidate))
    require(path.resolve().is_relative_to(root.resolve()), 'macro raw path escapes root')
    return path


def copy_macro_raw(source_root, target_root, documents):
    """Byte-exact copies of selected macro originals; no recursive private copy.

    Call with snapshot_files' five documents for 3143, or the actual five current
    documents for a candidate scratch copy. This returns a readback pin ledger;
    it is not original-source approval. Both namespaces are checked before writes.
    """
    selected = []
    for ref in sorted(macro_raw_references(documents)):
        source = macro_raw_path(source_root, ref)
        target = macro_raw_path(target_root, ref)
        require(source.is_file(), 'Required macro raw original missing: ' + ref)
        raw = source.read_bytes()
        if target.exists():
            require(target.is_file() and target.read_bytes() == raw, 'Existing macro raw target differs: ' + ref)
        selected.append((ref, source, target, raw))
    pins = {}
    for ref, source, target, raw in selected:
        target.parent.mkdir(parents=True, exist_ok=True)
        macro_raw_path(target_root, ref)
        if not target.exists(): target.write_bytes(raw)
        require(target.read_bytes() == source.read_bytes() == raw, 'Macro raw byte verification failed: ' + ref)
        pins[ref] = sha(raw)
    return pins


def inherited_commands(root=ROOT, *, candidate=False):
    name = '.github/workflows/' + ('verify-macro-candidate.yml' if candidate else 'deploy.yml')
    text = snapshot_files(root)[name].decode('utf8')
    return public_commands(text.replace('- name: Public successor', '- name: Verify public successor'))


# Only frozen publication suites move; current CPI/PCE/source tests stay current.
import ast
from collections import Counter
from contextlib import ExitStack
import importlib.util
import os
import sys
import unittest
from macro_publication_snapshot import flatten
from macro_refresh_v3_snapshot import HISTORY_MODULES as OLDER_MODULES, dependencies, execute
from cpi_correction_snapshot import execution_report

ADDITIONAL_SHARDS = {'test_slowing_release', 'test_payroll_ui_publish',
                     'test_payroll_ui_snapshot', 'test_verify_macro_refresh_v3_publish'}
HISTORY_MODULES = set(OLDER_MODULES) | ADDITIONAL_SHARDS
# These six original tests bind the superseded parent identity and October
# boundary negatives. Keep their exact assertions on 3143; the other original
# CPI tests remain current (offline archived-builder contract). Current dynamic
# equivalents live in test_cpi_entity_current_v4, never on the old reference.
ENTITY_LEGACY_CASES = {'test_cpi_seasonality.CpiSeasonalityTests.' + name for name in (
    'test_heatmap_latest_cannot_be_changed_with_matching_status',
    'test_heatmap_boundaries_cannot_be_changed_with_matching_metadata_or_status',
    'test_core_summaries_and_digest_are_bound_to_public_observations',
    'test_contribution_residual_must_remain_strictly_diagnostic_only',
    'test_current_gate_rejects_review_reproductions_against_real_public_candidate',
    'test_publication_validation_rejects_mixed_sources_and_changed_heatmap_values')}
ARCHIVE_LEGACY_CASES = {'test_heatmap_history.ArchivedReplayTests.' + name for name in (
    'test_wage_history_contains_all_actual_mom_observations',
    'test_all_cpi_history_cells_and_weight_dates_equal_original_payload',
    'test_all_employment_cells_equal_consecutive_raw_level_differences',
    'test_wage_history_keeps_one_industry_gap_and_following_mom_null',
    'test_same_snapshot_replay_preserves_every_existing_field')}


def history_ids(root=ROOT):
    files = snapshot_files(root)
    return [f'{module}.{cls.name}.{method.name}' for module in sorted(HISTORY_MODULES)
            for cls in ast.parse(files['scripts/' + module + '.py'].decode('utf8')).body
            if isinstance(cls, ast.ClassDef)
            for method in cls.body if isinstance(method, ast.FunctionDef) and method.name.startswith('test_')] + sorted(ENTITY_LEGACY_CASES | ARCHIVE_LEGACY_CASES)


def split_history(suite, root=ROOT):
    current, historical = [], []
    for case in flatten(suite):
        require('_FailedTest' not in case.id(), 'Data test discovery failed')
        (historical if case.__class__.__module__.split('.')[-1] in HISTORY_MODULES or case.id() in ENTITY_LEGACY_CASES | ARCHIVE_LEGACY_CASES else current).append(case)
    require(Counter(c.id() for c in historical) == Counter(history_ids(root)),
            'Current discovery differs from exact historical case IDs')
    files = snapshot_files(root)
    for module in HISTORY_MODULES | {'test_cpi_seasonality', 'test_heatmap_history'}:
        name = 'scripts/' + module + '.py'
        require((Path(root) / name).read_bytes() == files[name], 'Historical assertions changed: ' + name)
    return unittest.TestSuite(current), historical


def discover_ids(root, pattern, env=None):
    code = ("import sys,json,unittest;sys.path.insert(0,'scripts');"
            "from macro_publication_snapshot import flatten;loader=unittest.TestLoader();"
            f"suite=loader.discover('scripts',pattern={pattern!r});"
            "assert not loader.errors,loader.errors;print(json.dumps([c.id() for c in flatten(suite)]))")
    return json.loads(execute([sys.executable, '-B', '-c', code], Path(root).resolve(), env).strip())


def run_history(root=ROOT):
    """Disjoint exact 3143 / 67db / 1ee / existing cc4-and-earlier shards."""
    reports = []
    with ExitStack() as stack:
        prior = stack.enter_context(previous_root(root))
        spec = importlib.util.spec_from_file_location('_frozen_v4_slowing', prior / 'scripts/verify_slowing_release.py')
        slowing = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(slowing)
        payroll = stack.enter_context(slowing.predecessor()).resolve()
        from payroll_ui_snapshot import previous_root as before_payroll
        v3 = stack.enter_context(before_payroll(root)).resolve()
        for target, modules in ((prior, ['test_slowing_release']),
                                (payroll, ['test_payroll_ui_snapshot', 'test_payroll_ui_publish']),
                                (v3, ['test_verify_macro_refresh_v3_publish'])):
            for module in modules:
                ids = discover_ids(target, module + '.py')
                output = execute([sys.executable, '-B', '-m', 'unittest', 'discover',
                                  '-s', 'scripts', '-p', module + '.py', '-v'], target)
                reports.append(execution_report(output, ids))
        expected = sorted(ENTITY_LEGACY_CASES)
        require(set(expected) <= set(discover_ids(prior, 'test_cpi_seasonality.py')),
                'Exact parent-identity cases missing from original discovery')
        output = execute([sys.executable, '-B', '-m', 'unittest', '-v', *expected], prior / 'scripts')
        reports.append(execution_report(output, expected))
        reports.append(run_archive_history(root, prior=prior))
        from macro_refresh_v3_snapshot import run_history as older_history
        # Supply exact 1ee public inputs and the current locked dependency source.
        stack.enter_context(dependencies(v3, root))
        reports.append(older_history(v3))
    ids = [identity for report in reports for identity in report['ids']]
    require(Counter(ids) == Counter(history_ids(root)), 'Historical shard execution multiset differs')
    return {'run': len(ids), 'ids': sorted(ids), 'skipped': 0, 'discoveryErrors': [], 'shards': reports}


def run_archive_history(root=ROOT, *, prior=None):
    """Only the five original archived-builder cases, exact 3143 and real raws.

    A compact independent entry point for verification; does not invoke any
    publication/build chain. run_history includes this same shard exactly once.
    """
    from contextlib import nullcontext
    from verify_cpi_correction_publish import DATA_FILES
    files = snapshot_files(root)
    documents = {n:json.loads(files[n]) for n in DATA_FILES}
    with previous_root(root) if prior is None else nullcontext(Path(prior)) as restored:
        for name in DATA_FILES | {'scripts/test_heatmap_history.py', 'scripts/refresh_ifind_us_inflation.py',
                                  'scripts/refresh_ifind_us_employment.py'}:
            require((restored/name).read_bytes() == files[name], 'Archive replay baseline bytes differ: ' + name)
        pins = copy_macro_raw(root, restored, documents)
        discovered = discover_ids(restored, 'test_heatmap_history.py')
        expected = sorted(ARCHIVE_LEGACY_CASES)
        require({n for n in discovered if n.startswith('test_heatmap_history.ArchivedReplayTests.')} == set(expected),
                'Original archive class discovery differs')
        code = ("import sys,unittest;sys.path.insert(0,'scripts');"
                f"unittest.main(module=None,argv=['unittest','-v',*{expected!r}])")
        output = execute([sys.executable, '-B', '-c', code], restored)
        report = execution_report(output, expected)
        report['macroRawPins'] = pins
        report['baselineCommit'] = BASE_COMMIT
        return report


def replay_previous_gate(root=ROOT, *, candidate=False):
    """Actual frozen build and exact 3143 workflow commands, nested chain intact."""
    commands = inherited_commands(root, candidate=candidate)
    with previous_root(root) as prior, dependencies(prior, root) as source:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
        env.pop('VITE_CUSTOM_COMMENTS_ENABLED', None)
        env.pop('VITE_COMMENTS_API', None)
        build = dict(env, VITE_CUSTOM_COMMENTS_ENABLED='true',
                     VITE_COMMENTS_API='https://macro-replay-comments.handizheng232.workers.dev')
        execute(['node', str(source / 'vite/bin/vite.js'), 'build'], prior, build)
        reports, executed = [], []
        for original in commands:
            expected = discover_ids(prior, original[original.index('-p') + 1], env) if 'unittest' in original else None
            output = execute([sys.executable, *original[1:]], prior, env)
            if expected is not None:
                reports.append(execution_report(output, expected))
            else:
                rows = [json.loads(line) for line in output.splitlines()
                        if line.startswith('{') and '"completePredecessorGateReplayed"' in line]
                require(rows and rows[-1]['completePredecessorGateReplayed'] is True, 'Incomplete predecessor chain')
            executed.append(original)
        require(executed == commands and len(reports) == 1, '3143 original command inventory differs')
        return {'baselineCommit': BASE_COMMIT, 'commands': executed, 'testReports': reports,
                'realBaselineBuildPerformed': True, 'completePredecessorGateReplayed': True}
