"""Payroll chart UI only; no data/research approval is widened."""
import argparse
import copy
import json
import os
import re
from pathlib import Path
from payroll_ui_snapshot import ROOT, BASE_COMMIT, SNAPSHOT, SNAPSHOT_SHA, sha, safe, snapshot_files
from verify_comments_publish import require

RECEIPT = 'release/payroll-ui-publication-01.json'
SCOPE = 'employment-payroll-scale-ui-only'
UI_FILES = {'src/usEmployment.tsx', 'src/styles.css', 'src/payrollScale.ts',
            'src/usEmploymentPayrollScale.test.tsx'}
WORKFLOWS = {'.github/workflows/deploy.yml', '.github/workflows/verify-macro-candidate.yml'}
IMPLEMENTATION = {SNAPSHOT, 'scripts/payroll_ui_snapshot.py', 'scripts/verify_payroll_ui_publish.py',
                  'scripts/test_payroll_ui_snapshot.py', 'scripts/test_payroll_ui_publish.py'}
EVIDENCE_KEYS = {'frontend', 'lint', 'commentsWorker', 'browser', 'independentReview', 'predecessorGate'}


def expected_workflows(base):
    result = {}
    for name in WORKFLOWS:
        raw = base[name]
        before = b"python -B -m unittest discover -s scripts -p 'test_*v3*.py' -v"
        require(raw.count(before) == 1, 'Baseline test command differs')
        raw = raw.replace(before, b"python -B -m unittest discover -s scripts -p 'test_payroll_ui*.py' -v")
        before = b'python -B scripts/verify_macro_refresh_v3_publish.py'
        require(raw.count(before) == 1, 'Baseline gate command differs')
        raw = raw.replace(before, b'python -B scripts/verify_payroll_ui_publish.py')
        if name.endswith('verify-macro-candidate.yml'):
            raw = raw.replace(b'--candidate-quality --legacy-tests\n', b'--candidate-quality --legacy-tests --dist dist\n')
        result[name] = raw
    return result


def public_files(root):
    """Only exact local build/dependency directories are ignored; no raw inputs."""
    generated = {'node_modules', 'dist', '.git', '__pycache__', 'scripts/__pycache__',
                 'comments-worker/node_modules', 'comments-worker/.wrangler'}
    files = {}
    for parent, dirs, names in os.walk(root, followlinks=False):
        for name in list(dirs):
            path = Path(parent) / name
            relative = path.relative_to(root).as_posix()
            if relative in generated:
                dirs.remove(name)
            else:
                require(not path.is_symlink() and path.resolve().is_relative_to(root.resolve()),
                        'Source path escapes root: ' + relative)
        for name in names:
            path = Path(parent) / name
            relative = path.relative_to(root).as_posix()
            if relative == '.git':
                continue
            require(not path.is_symlink() and path.resolve().is_relative_to(root.resolve()),
                    'Source path escapes root: ' + relative)
            files[relative] = path
    return files


def check_sources(root, receipt):
    root = Path(root)
    base = snapshot_files(root)
    allowed = set(base) | UI_FILES | WORKFLOWS | IMPLEMENTATION
    pins = receipt.get('sourcePins')
    require(isinstance(pins, dict) and set(pins) == allowed, 'source pin coverage differs')
    files = public_files(root)
    require(set(files) <= allowed | {RECEIPT}, 'Unapproved public file: ' + repr(sorted(set(files) - allowed - {RECEIPT})))
    require(allowed <= set(files), 'Missing approved source file')
    for name, raw in base.items():
        if name not in UI_FILES | WORKFLOWS:
            require(files[name].read_bytes() == raw, 'Frozen baseline changed: ' + name)
    for name, raw in expected_workflows(base).items():
        require(files[name].read_bytes() == raw, 'Unapproved workflow change: ' + name)
    for name in allowed:
        safe(name)
        require(sha(files[name].read_bytes()) == pins[name], 'source pin differs: ' + name)
    return base


def source_names(root=ROOT):
    return set(snapshot_files(root)) | UI_FILES | WORKFLOWS | IMPLEMENTATION


def private_scan(raw):
    text = raw.decode('utf-8')
    require(not re.search(r'(?<![A-Za-z0-9])[A-Z]:[\\/]|unicodeStart|rawLiteral|rawHorizon|typedSupport', text),
            'Current private support')
    require(not re.search(r'gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|'
                          r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|'
                          r'(?:api[_-]?key|secret|access[_-]?token)\s*[:=]\s*[\"\'][A-Za-z0-9/+_-]{20,}',
                          text, re.IGNORECASE), 'Current secret material')


def check_assets(dist, receipt, root):
    """Retain the old independent output guard, plus portable paths/secrets."""
    from verify_macro_refresh_v3_publish import verify_assets
    dist = Path(dist)
    require(dist.resolve() == dist.absolute() and not dist.is_symlink(), 'Asset root is linked')
    require(isinstance(receipt.get('distPins'), dict), 'Current asset scope differs')
    for name in receipt['distPins']:
        try:
            safe(name)
        except ValueError as exc:
            raise ValueError('Current asset scope differs: ' + str(exc)) from exc
    for path in dist.rglob('*'):
        require(not path.is_symlink() and path.resolve() == path.absolute() and
                path.resolve().is_relative_to(dist.resolve()), 'Asset escapes dist')
        if path.is_file():
            safe(path.relative_to(dist).as_posix())
            private_scan(path.read_bytes())
    count = verify_assets(dist, receipt, root)
    # The inherited cc4 and the newer 1ee public resources must be identical;
    # also bind to the actual successor baseline rather than relying on that fact.
    for name, raw in snapshot_files(root).items():
        if name.startswith('public/'):
            require((dist / name.removeprefix('public/')).read_bytes() == raw, 'Frozen public chart bytes differ')
    assets = {name for name in receipt['distPins'] if name.startswith('assets/')}
    require(len(assets) == 3 and
            sum(bool(re.fullmatch(r'assets/index-[A-Za-z0-9_-]+\.js', n)) for n in assets) == 1 and
            sum(bool(re.fullmatch(r'assets/index-[A-Za-z0-9_-]+\.css', n)) for n in assets) == 1 and
            sum(bool(re.fullmatch(r'assets/giscus-[A-Za-z0-9_-]+\.js', n)) for n in assets) == 1,
            'Current bundle scope differs')
    js = '\n'.join((dist / name).read_text(encoding='utf-8') for name in sorted(assets) if name.endswith('.js'))
    # The frozen comments source passes the production Vite env object through
    # to its origin validator. A URL elsewhere in a disabled bundle is not enough.
    enabled = re.findall(r'\bVITE_CUSTOM_COMMENTS_ENABLED\s*:\s*[`\"\']([^`\"\']+)[`\"\']', js)
    api = re.findall(r'\bVITE_COMMENTS_API\s*:\s*[`\"\']([^`\"\']+)[`\"\']', js)
    require(enabled == ['true'], 'Current production comments switch differs')
    require(api == ['https://macro-replay-comments.handizheng232.workers.dev'], 'Current production API binding differs')
    return count


def candidate_digest(receipt):
    return sha(json.dumps({k: receipt[k] for k in ('sourcePins', 'distPins')},
                          sort_keys=True, separators=(',', ':')).encode())


def make_receipt(root=ROOT, *, dist=None, publication_authorized=False, qa_complete=False, evidence=None):
    """Return only. Evidence/authorization must come from actual final QA."""
    root = Path(root)
    dist = Path(dist) if dist is not None else root / 'dist'
    return {'schemaVersion': 'payroll-ui-publication-01', 'scope': SCOPE,
            'baselineCommit': BASE_COMMIT, 'snapshotSHA256': SNAPSHOT_SHA,
            'publicationAuthorized': publication_authorized, 'pageQAComplete': qa_complete,
            'historicalResearchAuthorizationExpanded': False, 'dataRefreshAuthorized': False,
            'sourcePins': {n: sha((root / safe(n)).read_bytes()) for n in sorted(source_names(root))},
            'distPins': {p.relative_to(dist).as_posix(): sha(p.read_bytes())
                         for p in sorted(dist.rglob('*')) if p.is_file()},
            'qualityEvidence': copy.deepcopy(evidence or {})}


def verify(receipt, root=ROOT, dist=None, *, candidate=False):
    if not candidate:
        require(receipt.get('publicationAuthorized') is True and receipt.get('pageQAComplete') is True,
                'Publication authorization or QA absent')
    require(receipt.get('schemaVersion') == 'payroll-ui-publication-01' and receipt.get('scope') == SCOPE,
            'UI scope differs')
    require(receipt.get('baselineCommit') == BASE_COMMIT and receipt.get('snapshotSHA256') == SNAPSHOT_SHA,
            'UI baseline binding differs')
    require(receipt.get('historicalResearchAuthorizationExpanded') is False and
            receipt.get('dataRefreshAuthorized') is False, 'UI authorization cannot expand data/research')
    require(type(receipt.get('publicationAuthorized')) is bool and type(receipt.get('pageQAComplete')) is bool,
            'Authorization flags must be booleans')
    if not candidate:
        evidence = receipt.get('qualityEvidence')
        require(isinstance(evidence, dict) and set(evidence) == EVIDENCE_KEYS, 'Quality evidence coverage differs')
        for key, item in evidence.items():
            require(isinstance(item, dict) and set(item) == {'status', 'sha256', 'candidateSHA256'},
                    'Quality evidence schema differs: ' + key)
            require(item['status'] == 'PASS' and isinstance(item['sha256'], str) and
                    re.fullmatch('[0-9a-f]{64}', item['sha256']) is not None and
                    item['candidateSHA256'] == candidate_digest(receipt),
                    'Quality evidence is not bound to this candidate: ' + key)
    root = Path(root)
    base = check_sources(root, receipt)
    for name in UI_FILES:
        private_scan((root / name).read_bytes())
    count = check_assets(Path(dist) if dist is not None else root / 'dist', receipt, root)
    return {'status': 'PASS_PAYROLL_UI_CANDIDATE' if candidate else 'PASS_PAYROLL_UI_PUBLICATION_01',
            'publicationAuthorized': not candidate, 'baselineCommit': BASE_COMMIT,
            'candidateSHA256': candidate_digest(receipt), 'frozenBaselineFiles': len(base),
            'frozenDataJSONFiles': sum(n.startswith('src/data/') and n.endswith('.json') for n in base),
            'distFilesScanned': count, 'historicalResearchAuthorizationExpanded': False,
            'dataRefreshAuthorized': False, 'privateOriginalReadbackPerformed': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dist', type=Path, default=ROOT / 'dist')
    parser.add_argument('--candidate-quality', action='store_true', help='Never grants publication authorization')
    parser.add_argument('--legacy-tests', action='store_true', help='Replay entire immutable predecessor workflow')
    args = parser.parse_args()
    if args.candidate_quality:
        # No receipt is created or approved as a side effect of candidate CI.
        receipt = make_receipt(dist=args.dist)
    else:
        require(args.legacy_tests, 'Publication requires the complete predecessor gate (--legacy-tests)')
        require((ROOT / RECEIPT).is_file(), 'Publication receipt absent')
        receipt = json.loads((ROOT / RECEIPT).read_bytes())
    result = verify(receipt, dist=args.dist, candidate=args.candidate_quality)
    result['completePredecessorGateReplayed'] = False
    if args.legacy_tests:
        from payroll_ui_snapshot import replay_previous_gate
        result['predecessor'] = replay_previous_gate(candidate=args.candidate_quality)
        result['completePredecessorGateReplayed'] = True
    print(json.dumps(result, ensure_ascii=False))
