"""Exact cc4 public tree: baseline48 recovery plus a digest-bound thin delta."""
import ast
from collections import Counter
from contextlib import contextmanager, ExitStack
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from cpi_correction_snapshot import snapshot_files as preceding_files, SNAPSHOT_SHA as PRECEDING_SHA
from cpi_correction_snapshot import HISTORY_MODULES as OLDER_MODULES, execution_report
from macro_publication_snapshot import flatten
from macro_refresh_v2_snapshot import members, sha
from verify_comments_publish import safe, require, public_commands

ROOT = Path(__file__).resolve().parents[1]
BASE_COMMIT = 'cc4fc2e440ba998b7449d74ce675b390a495f11e'
SNAPSHOT = 'release/snapshots/macro-refresh-base-cc4fc2e.delta.zip'
SNAPSHOT_SHA = '3e272ac15e8b2f6934d1868e5c2abb92ea4caab706756361b4725f8a76579b68'
SHARDS = ('verify_policy_reality_publish', 'verify_shared_comments_publish',
          'verify_aggressive_publish', 'verify_comments_publish', 'verify_cpi_correction_publish')
HISTORY_MODULES = set(OLDER_MODULES) | {'test_' + name for name in SHARDS}


def snapshot_files(root=ROOT):
    raw = (root / SNAPSHOT).read_bytes()
    require(sha(raw) == SNAPSHOT_SHA, 'Immutable cc4 snapshot binding differs')
    delta = members(raw)
    manifest = json.loads(delta['__manifest__.json'])
    require(manifest['baselineCommit'] == BASE_COMMIT and
            manifest['baseSnapshotSHA256'] == PRECEDING_SHA, 'cc4 predecessor identity differs')
    require(set(delta) == {'__manifest__.json'} | {'files/' + n for n in manifest['overlayFiles']},
            'cc4 thin overlay coverage differs')
    files = preceding_files(root)
    for name in manifest['overlayFiles']:
        safe(name)
        require(not name.endswith('.zip'), 'Nested archives must be external references')
        files[name] = delta['files/' + name]
    for name, expected in manifest['externalFiles'].items():
        raw = (root / safe(name)).read_bytes()
        require(sha(raw) == expected, 'Referenced immutable archive differs: ' + name)
        files[name] = raw
    pins = manifest['filePins']
    require(set(files) == set(pins) and all(sha(files[n]) == h for n, h in pins.items()),
            'Exact cc4 public scope or bytes differ')
    return files


@contextmanager
def previous_root(root=ROOT):
    with tempfile.TemporaryDirectory(prefix='macro-v3-exact-cc4-') as folder:
        target = Path(folder)
        for name, raw in snapshot_files(root).items():
            path = target / safe(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        yield target


def history_ids(root=ROOT):
    files = snapshot_files(root)
    return [f'{name}.{cls.name}.{method.name}' for name in sorted(HISTORY_MODULES)
            for cls in ast.parse(files['scripts/' + name + '.py'].decode('utf-8')).body
            if isinstance(cls, ast.ClassDef)
            for method in cls.body if isinstance(method, ast.FunctionDef) and method.name.startswith('test_')]


def split_history(suite, root=ROOT):
    current, historical = [], []
    for case in flatten(suite):
        (historical if case.__class__.__module__.split('.')[-1] in HISTORY_MODULES else current).append(case)
    require(Counter(c.id() for c in historical) == Counter(history_ids(root)),
            'Current discovery differs from exact historical case IDs')
    files = snapshot_files(root)
    for module in HISTORY_MODULES:
        name = 'scripts/' + module + '.py'
        require((root / name).read_bytes() == files[name], 'Historical assertions changed: ' + name)
    return unittest.TestSuite(current), historical


@contextmanager
def dependencies(target, root=ROOT):
    source = (root / 'node_modules').resolve()
    require((source / 'vite/bin/vite.js').is_file(), 'Install locked node dependencies before historical replay')
    link = target / 'node_modules'
    if os.name == 'nt':
        subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(source)], check=True, stdout=subprocess.DEVNULL)
    else:
        link.symlink_to(source, target_is_directory=True)
    try:
        yield source
    finally:
        if os.name == 'nt':
            os.rmdir(link)
        else:
            link.unlink()


def execute(command, root, env=None):
    print('FROZEN COMMAND ' + json.dumps(command), flush=True)
    result = subprocess.run(command, cwd=root, env=env, capture_output=True,
                            text=True, encoding='utf-8', errors='replace')
    text = result.stdout + '\n' + result.stderr
    print(text, flush=True)
    require(result.returncode == 0, 'Frozen command failed: ' + repr(command))
    return text


def run_history(root=ROOT):
    """Only frozen publication tests: current data tests are NEVER relocated.

    Full predecessor workflow replay is a separate release gate. Its original
    workflow also tests PCE data; counting that again here would duplicate IDs.
    """
    output = []
    with ExitStack() as stack:
        prior = stack.enter_context(previous_root(root))
        for module in SHARDS:
            output.append(execute([sys.executable, '-B', '-m', 'unittest', 'discover',
                                   '-s', 'scripts', '-p', 'test_' + module + '.py', '-v'], prior))
            if module != SHARDS[-1]:
                prior = stack.enter_context(importlib.import_module(module).previous_root(prior))
        stack.enter_context(dependencies(prior, root))
        output.append(execute([sys.executable, '-B', '-c',
                               "import sys;sys.path.insert(0,'scripts');import cpi_correction_snapshot as s;print(s.run_history())"], prior))
    return execution_report('\n'.join(output), history_ids(root))


def replay_previous_gate(root=ROOT):
    """Run the exact cc4 deploy Verify command inventory, including every ancestor."""
    with previous_root(root) as prior, dependencies(prior, root) as source:
        env = dict(os.environ)
        env.pop('VITE_CUSTOM_COMMENTS_ENABLED', None)
        env.pop('VITE_COMMENTS_API', None)
        build_env = dict(env, VITE_CUSTOM_COMMENTS_ENABLED='true',
                         VITE_COMMENTS_API='https://macro-replay-comments.handizheng232.workers.dev')
        execute(['node', str(source / 'vite/bin/vite.js'), 'build'], prior, build_env)
        inventory = public_commands((prior / '.github/workflows/deploy.yml').read_text(encoding='utf-8'))
        executed = []
        for original in inventory:
            command = [sys.executable, *original[1:]] if original[0] == 'python' else original
            execute(command, prior, env)
            executed.append(original)
        require(executed == inventory, 'Predecessor command inventory differs')
        return {'baselineCommit': BASE_COMMIT, 'commands': executed,
                'completePredecessorGateReplayed': True}