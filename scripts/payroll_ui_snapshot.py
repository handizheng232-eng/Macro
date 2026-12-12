"""Exact public 1ee tree; cc4 is an input, never the UI release baseline."""
import base64
from contextlib import contextmanager
import hashlib
import json
import os
import re
from pathlib import Path
import tempfile
import sys
import zlib
from macro_refresh_v3_snapshot import snapshot_files as cc4_files, dependencies, execute
from verify_comments_publish import require, safe as previous_safe, public_commands
from cpi_correction_snapshot import execution_report

ROOT = Path(__file__).resolve().parents[1]
BASE_COMMIT = '1ee2130014fc4a9488928c3956e1a64c5b7e0a29'
SNAPSHOT = 'release/snapshots/payroll-ui-base-1ee2130.json'
SNAPSHOT_SHA = '726b7b093a4a05af977e903c09673536d86b544ca490a2912bc9a40691686bde'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def safe(name):
    require(isinstance(name, str) and not any(ord(c) < 32 for c in name), 'unsafe path')
    path = previous_safe(name)
    require(not name.startswith('data/') and all(not p.endswith((' ', '.')) for p in path.parts),
            'private or nonportable path')
    require(not any(c in name for c in '<>"|?*') and
            not any(re.fullmatch(r'(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?', p, re.IGNORECASE)
                    for p in path.parts), 'nonportable path')
    return path


def snapshot_files(root=ROOT):
    raw = (Path(root) / SNAPSHOT).read_bytes()
    require(sha(raw) == SNAPSHOT_SHA, 'Immutable 1ee snapshot binding differs')
    m = json.loads(raw)
    require(m['baselineCommit'] == BASE_COMMIT and
            m['precedingCommit'] == 'cc4fc2e440ba998b7449d74ce675b390a495f11e', '1ee baseline differs')
    files = cc4_files(Path(root))
    for name in m['deleted']:
        safe(name)
        del files[name]
    for name, encoded in m['overlayZlibBase64'].items():
        safe(name)
        require(not name.endswith(('.zip', '.gz')), 'Nested archives forbidden')
        files[name] = zlib.decompress(base64.b64decode(encoded, validate=True))
    for name, pin in m['externalFiles'].items():
        raw = (Path(root) / safe(name)).read_bytes()
        require(sha(raw) == pin, 'Referenced archive differs: ' + name)
        files[name] = raw
    require(set(files) == set(m['filePins']) == set(m['gitBlobs']), '1ee file inventory differs')
    for name, raw in files.items():
        safe(name)
        require(sha(raw) == m['filePins'][name], '1ee exact bytes differ: ' + name)
        blob = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
        require(blob == m['gitBlobs'][name], '1ee Git blob identity differs: ' + name)
    return files


@contextmanager
def previous_root(root=ROOT):
    with tempfile.TemporaryDirectory(prefix='payroll-ui-exact-1ee-') as folder:
        target = Path(folder)
        for name, raw in snapshot_files(root).items():
            path = target / safe(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        yield target


def inherited_commands(root=ROOT, *, candidate=False):
    name = '.github/workflows/' + ('verify-macro-candidate.yml' if candidate else 'deploy.yml')
    text = snapshot_files(root)[name].decode('utf-8')
    if candidate:
        # The old extractor selects "Verify" headings; adapt the in-memory
        # selector only. The frozen workflow and every extracted command survive.
        text = text.replace('      - name: Public successor and complete immutable predecessor chain',
                            '      - name: Verify public successor and complete immutable predecessor chain')
    return public_commands(text)


def replay_previous_gate(root=ROOT, *, candidate=False):
    """Real frozen Vite build, original tests and original CLI with nested chain."""
    inventory = inherited_commands(root, candidate=candidate)
    with previous_root(root) as prior, dependencies(prior, root) as source:
        env = dict(os.environ)
        env.pop('VITE_CUSTOM_COMMENTS_ENABLED', None)
        env.pop('VITE_COMMENTS_API', None)
        build_env = dict(env, VITE_CUSTOM_COMMENTS_ENABLED='true',
                         VITE_COMMENTS_API='https://macro-replay-comments.handizheng232.workers.dev')
        execute(['node', str(source / 'vite/bin/vite.js'), 'build'], prior, build_env)
        # Candidate's original CLI had no dist flag: retain it EXACTLY and add
        # a separate strict 1ee asset check, never pass a current bundle as old.
        if candidate:
            execute([sys.executable, '-B', 'scripts/verify_macro_refresh_v3_publish.py', '--dist', 'dist'], prior, env)
        discover = ("import sys,json,unittest;sys.path.insert(0,'scripts');"
                    "from macro_publication_snapshot import flatten;"
                    "loader=unittest.TestLoader();suite=loader.discover('scripts',pattern='test_*v3*.py');"
                    "assert not loader.errors,loader.errors;print(json.dumps([c.id() for c in flatten(suite)]))")
        ids = json.loads(execute([sys.executable, '-B', '-c', discover], prior, env).strip())
        executed, reports = [], []
        for original in inventory:
            command = [sys.executable, *original[1:]] if original[0] == 'python' else original
            output = execute(command, prior, env)
            require(not re.search(r'\bskipped=|\.\.\. skipped|_FailedTest|expected failure|unexpected success|^FAILED',
                                  output, re.MULTILINE), 'Inherited test skipped or failed')
            if '-m' in original and 'unittest' in original:
                reports.append(execution_report(output, ids))
            executed.append(original)
        require(executed == inventory and len(reports) == 1, 'Original 1ee command inventory differs')
        return {'baselineCommit': BASE_COMMIT, 'commands': executed, 'testReports': reports,
                'realBaselineBuildPerformed': True, 'completePredecessorGateReplayed': True}
