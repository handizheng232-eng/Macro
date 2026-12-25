"""Recover the exact public QT release. Keep private archives out of public CI."""
import ast
import base64
from collections import Counter
from contextlib import contextmanager, ExitStack
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import zlib

import macro_refresh_v4_snapshot as v4
from macro_publication_snapshot import flatten
from macro_refresh_v4_snapshot import (dependencies, discover_ids, execute, execution_report,
                                       public_commands, require, safe, sha)
from verify_cpi_correction_publish import DATA_FILES, INFLATION

ROOT = Path(__file__).resolve().parents[1]
BASE = '10026755bd57c3f1af3f7fe1ac72e2ca0fa04b40'
PRIOR = 'release/aggressive-depth-publication-01.json'
PRIOR_SHA = 'c6fce787a52d8ff7185ea83219ab3881ee894f7316d64cb354648d32234fa1ca'
SNAPSHOT = 'release/snapshots/macro-refresh-base-1002675.json'
SNAPSHOT_SHA = '769c8a770ebfe344915aab6942728aa7937de41ace47669473a3eecc544a2a83'
RUNNER = 'scripts/run_data_tests.py'
DEPLOY = '.github/workflows/deploy.yml'
CANDIDATE = '.github/workflows/verify-macro-candidate.yml'
INFRA = {RUNNER, DEPLOY, CANDIDATE}
ADDITIONS = {SNAPSHOT, 'scripts/macro_refresh_v5_snapshot.py', 'scripts/macro_refresh_v5_quality.py',
             'scripts/verify_macro_refresh_v5_publish.py', 'scripts/test_macro_refresh_v5.py',
             'scripts/test_refresh_december_archive.py', 'release/macro-refresh-sources-05.json'}
EDITIONS = ('test_aggressive_depth_release', 'test_dual_depth_release', 'test_long_end_release',
            'test_bank_stress_release', 'test_slowing_views')
# The previous coordinated-tampering test assumes the 2017 IP source and the old
# December rate endpoint. Replay it unchanged AND run its full current equivalent.
CPI_METHOD = 'test_current_gate_rejects_headline_latest_and_future_reproductions'
OLD_CPI = 'test_cpi_entity_current_v4.CurrentEntityTests.' + CPI_METHOD
NEW_CPI = 'test_macro_refresh_v5.CurrentQuality.' + CPI_METHOD


def decode_snapshot(raw):
    require(sha(raw) == SNAPSHOT_SHA, 'Incorrect public snapshot')
    doc = json.loads(raw)
    require(doc['baseline'] == BASE and set(doc['overlay']) == INFRA | {INFLATION}, 'Unexpected inverse scope')
    return doc


def snapshot_files(root=ROOT):
    root = Path(root)
    index = decode_snapshot((root / SNAPSHOT).read_bytes())
    receipt = (root / PRIOR).read_bytes()
    require(sha(receipt) == PRIOR_SHA, 'Previous release receipt changed')
    pins = {**json.loads(receipt)['sourcePins'], PRIOR: PRIOR_SHA}
    require(set(pins) == set(index['gitBlobs']), 'Prior source inventory differs')
    older = v4.snapshot_files(root)
    files = {}
    for name, pin in pins.items():
        path = root / safe(name)
        if name in index['overlay']:
            raw = zlib.decompress(base64.b64decode(index['overlay'][name], validate=True))
        elif name in DATA_FILES:
            raw = older[name]
        else:
            require(not path.is_symlink() and path.absolute() == path.resolve(), 'Linked source: ' + name)
            raw = path.read_bytes()
        require(sha(raw) == pin and v4.blob_id(raw) == index['gitBlobs'][name], 'Frozen file differs: ' + name)
        files[name] = raw
    return files


@contextmanager
def previous_root(root=ROOT):
    with tempfile.TemporaryDirectory(prefix='macro-qt-') as folder:
        target = Path(folder).resolve()
        for name, raw in snapshot_files(root).items():
            path = target / safe(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        yield target


def edition_ids(files):
    return [f'{mod}.{cls.name}.{method.name}' for mod in EDITIONS
            for cls in ast.parse(files['scripts/' + mod + '.py'].decode('utf8')).body
            if isinstance(cls, ast.ClassDef) for method in cls.body
            if isinstance(method, ast.FunctionDef) and method.name.startswith('test_')] + [OLD_CPI]


def history_ids(root=ROOT):
    return v4.history_ids(root) + edition_ids(snapshot_files(root))


def split_history(suite, root=ROOT):
    active, historical = v4.split_history(suite, root)
    current, editions = [], []
    for case in flatten(active):
        is_prior = case.id().split('.')[0] in EDITIONS or case.id() == OLD_CPI
        (editions if is_prior else current).append(case)
    require(Counter(c.id() for c in editions) == Counter(edition_ids(snapshot_files(root))) and
            sum(c.id() == NEW_CPI for c in current) == 1, 'Incomplete release partition')
    return unittest.TestSuite(current), historical + editions


def build_environment():
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    env.pop('VITE_COMMENTS_API', None)
    env.pop('VITE_CUSTOM_COMMENTS_ENABLED', None)
    return env


def build(target, modules, env):
    production = dict(env, VITE_CUSTOM_COMMENTS_ENABLED='true',
                      VITE_COMMENTS_API='https://macro-replay-comments.handizheng232.workers.dev')
    execute(['node', str(modules / 'vite/bin/vite.js'), 'build'], target, production)


def run_editions(root=ROOT):
    reports = []
    env = build_environment()
    with ExitStack() as stack:
        target = stack.enter_context(previous_root(root))
        for mod in EDITIONS:
            with dependencies(target, root) as modules:
                build(target, modules, env)
                ids = discover_ids(target, mod + '.py', env)
                output = execute([sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'scripts',
                                  '-p', mod + '.py', '-v'], target, env)
                reports.append(execution_report(output, ids))
                if mod == EDITIONS[0]:
                    require(OLD_CPI in discover_ids(target, 'test_cpi_entity_current_v4.py', env), 'Prior CPI ID absent')
                    output = execute([sys.executable, '-B', '-m', 'unittest', '-v', OLD_CPI], target / 'scripts', env)
                    reports.append(execution_report(output, [OLD_CPI]))
            if mod != EDITIONS[-1]:
                gate = mod.replace('test_', 'verify_', 1)
                spec = importlib.util.spec_from_file_location('_exact_' + gate, target / 'scripts' / (gate + '.py'))
                if spec is None or spec.loader is None:
                    raise ImportError('Missing exact release loader: ' + gate)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                target = stack.enter_context(module.previous()).resolve()
    ids = [x for result in reports for x in result['ids']]
    require(Counter(ids) == Counter(edition_ids(snapshot_files(root))), 'Edition coverage mismatch')
    return ids


def run_history(root=ROOT):
    ids = run_editions(root) + v4.run_history(root)['ids']
    require(Counter(ids) == Counter(history_ids(root)), 'Historical test multiset differs')
    return {'run': len(ids), 'ids': sorted(ids), 'skipped': 0, 'discoveryErrors': []}


def commands(files, candidate):
    workflow = files[CANDIDATE if candidate else DEPLOY].decode('utf8')
    result = public_commands(workflow.replace('- name: Public successor', '- name: Verify public successor'))
    require(len(result) == 2 and 'unittest' in result[0] and '--legacy-tests' in result[1]
            and 'scripts/verify_aggressive_depth_release.py' in result[1], 'Predecessor commands differ')
    return result


def replay(root=ROOT, *, candidate=False):
    steps = commands(snapshot_files(root), candidate)
    env = build_environment()
    with previous_root(root) as target, dependencies(target, root) as modules:
        build(target, modules, env)
        suite, gate = steps
        ids = discover_ids(target, suite[suite.index('-p') + 1], env)
        report = execution_report(execute([sys.executable, *suite[1:]], target, env), ids)
        output = execute([sys.executable, *gate[1:]], target, env)
        result = json.loads(output.strip().splitlines()[-1])
        require(ids and result['completePredecessorGateReplayed'] is True, 'Incomplete predecessor chain')
        return {'baseline': BASE, 'commands': steps, 'tests': report['run'], 'completePredecessorGateReplayed': True}
