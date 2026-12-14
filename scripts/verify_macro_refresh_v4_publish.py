"""Inflation only; Medical/Shelter parent-entity repair; other four JSONs frozen."""
import copy
import json
import os
from pathlib import Path
from macro_refresh_v4_snapshot import ROOT, BASE_COMMIT, SNAPSHOT, SNAPSHOT_SHA, snapshot_files, sha, safe
from verify_comments_publish import require
import re
from verify_cpi_correction_publish import (DATA_FILES, AUTHORIZATION, CORRECTED_REFERENCE,
                                          load_authorization, validate_current)
from verify_payroll_ui_publish import check_assets as previous_assets
import cpi_medical_v4 as entity

# Set only after parent/independent source review of the real candidate. A fresh
# publication receipt or a rehashed source cannot supply this trust anchor.
ENTITY_APPROVAL_SHA256 = '8f32f825978f62fd5936284b359d092383a0f46d0abc8411f0c73de4dc60338a'

EVIDENCE_KEYS = {'sourceAudit', 'frontend', 'data', 'browser', 'independentReview', 'predecessorGate'}

RECEIPT = 'release/macro-refresh-publication-04.json'
SCOPE = 'inflation-only-medical-correction'
INFLATION = 'src/data/usInflationData.json'
INFRASTRUCTURE = {'scripts/run_data_tests.py', '.github/workflows/deploy.yml',
                  '.github/workflows/verify-macro-candidate.yml'}
IMPLEMENTATION = {SNAPSHOT, 'scripts/macro_refresh_v4_snapshot.py', 'scripts/verify_macro_refresh_v4_publish.py',
                  'scripts/test_macro_refresh_v4_snapshot.py', 'scripts/test_verify_macro_refresh_v4_publish.py',
                  'scripts/cpi_medical_v4.py', 'scripts/test_cpi_medical_v4.py', 'scripts/test_cpi_entity_current_v4.py',
                  'scripts/test_cpi_entity_current_archive.py'}


def expected_infrastructure(base):
    result = {}
    for name in INFRASTRUCTURE:
        raw = base[name]
        replacements = [(b'from macro_refresh_v3_snapshot import split_history, run_history',
                         b'from macro_refresh_v4_snapshot import split_history, run_history')] if name.endswith('.py') else [
            (b"-p 'test_slowing_release*.py'", b"-p 'test_*v4*.py'"),
            (b'python -B scripts/verify_slowing_release.py', b'python -B scripts/verify_macro_refresh_v4_publish.py')]
        for before, after in replacements:
            require(raw.count(before) == 1, 'Original infrastructure entry differs')
            raw = raw.replace(before, after)
        result[name] = raw
    return result


def source_names(root=ROOT):
    return set(snapshot_files(root)) | IMPLEMENTATION | entity_approval_files(root)


def entity_approval_files(root):
    return {entity.AUTHORIZATION} if (Path(root) / entity.AUTHORIZATION).is_file() else set()


def public_files(root):
    root = Path(root)
    require(root.absolute() == root.resolve(), 'Source root is linked')
    generated = {'node_modules', 'dist', '.git', '__pycache__', 'scripts/__pycache__',
                 'comments-worker/node_modules', 'comments-worker/.wrangler', 'data/raw'}
    files = {}
    for parent, dirs, names in os.walk(root, followlinks=False):
        for name in list(dirs):
            path = Path(parent) / name; relative = path.relative_to(root).as_posix()
            if relative in generated:
                dirs.remove(name)
            else:
                require(not path.is_symlink() and path.absolute() == path.resolve(), 'Source path is linked: ' + relative)
        for name in names:
            path = Path(parent) / name; relative = path.relative_to(root).as_posix()
            if relative == '.git':
                continue
            require(not path.is_symlink() and path.absolute() == path.resolve(), 'Source path is linked: ' + relative)
            files[relative] = path
    return files


def make_receipt(root=ROOT, *, dist=None, publication_authorized=False, qa_complete=False, evidence=None):
    """Return only; never writes or approves a release."""
    root = Path(root); dist = Path(dist) if dist is not None else root / 'dist'
    return {'schemaVersion': 'macro-refresh-publication-04', 'scope': SCOPE,
            'baselineCommit': BASE_COMMIT, 'snapshotSHA256': SNAPSHOT_SHA,
            'publicationAuthorized': publication_authorized, 'pageQAComplete': qa_complete,
            'historicalResearchAuthorizationExpanded': False,
            **{key: {n: sha((root / safe(n)).read_bytes()) for n in sorted(names)} for key, names in (
                ('sourcePins', source_names(root)), ('dataPins', DATA_FILES),
                ('approvalPins', {AUTHORIZATION, CORRECTED_REFERENCE} | entity_approval_files(root)))},
            'vintages': {n: json.loads((root / n).read_bytes())['generatedAt'] for n in sorted(DATA_FILES)},
            'distPins': {p.relative_to(dist).as_posix(): sha(p.read_bytes())
                         for p in sorted(dist.rglob('*')) if p.is_file()},
            'qualityEvidence': copy.deepcopy(evidence or {})}


def check_sources(root, receipt):
    root = Path(root); base = snapshot_files(root); allowed = set(base) | IMPLEMENTATION | entity_approval_files(root)
    for key, names in (('sourcePins', allowed), ('dataPins', DATA_FILES), ('vintages', DATA_FILES),
                       ('approvalPins', {AUTHORIZATION, CORRECTED_REFERENCE} | entity_approval_files(root))):
        require(isinstance(receipt.get(key), dict) and set(receipt[key]) == names, key + ' coverage differs')
    files = public_files(root)
    require(set(files) <= allowed | {RECEIPT}, 'Unapproved public file: ' + repr(sorted(set(files) - allowed - {RECEIPT})))
    require(allowed <= set(files), 'Missing approved source file')
    for name, raw in base.items():
        if name not in {INFLATION} | INFRASTRUCTURE:
            require(files[name].read_bytes() == raw, 'Frozen baseline changed: ' + name)
    for name, raw in expected_infrastructure(base).items():
        require(files[name].read_bytes() == raw, 'Unapproved infrastructure change: ' + name)
    for key in ('sourcePins', 'dataPins', 'approvalPins'):
        for name, pin in receipt[key].items():
            require(sha(files[name].read_bytes()) == pin, key + ' pin differs: ' + name)
    for name in DATA_FILES:
        require(json.loads(files[name].read_bytes())['generatedAt'] == receipt['vintages'][name], 'Vintage binding differs')
    return base


def candidate_digest(receipt):
    return sha(json.dumps({k: receipt[k] for k in ('sourcePins', 'distPins')},
                          sort_keys=True, separators=(',', ':')).encode())


def candidate_quality(root=ROOT, *, base=None):
    root = Path(root)
    if base is None:
        base = check_sources(root, make_receipt(root))
    approval, _reference = load_authorization(root)
    documents = {n: json.loads((root / n).read_bytes()) for n in DATA_FILES}
    baseline = {n: json.loads(base[n]) for n in DATA_FILES}
    if 'medicalServices' in documents[INFLATION].get('dataQuality', {}):
        entity.load_approval(documents[INFLATION], root, ENTITY_APPROVAL_SHA256)
        return entity.validate_current(documents, baseline, approval, root)
    require((root / INFLATION).read_bytes() == base[INFLATION],
            'Refresh requires versioned entity correction, not an unapproved old-source update')
    result = validate_current(documents, baseline, approval, root)
    result['baselineProjections'] = []
    return result


def check_assets(dist, receipt, root):
    count = previous_assets(dist, receipt, root)
    for name, raw in snapshot_files(root).items():
        if name.startswith('public/'):
            require((Path(dist) / name.removeprefix('public/')).read_bytes() == raw,
                    'Frozen 3143 public chart bytes differ')
    return count


def verify(receipt, root=ROOT, dist=None, *, candidate=False):
    if not candidate:
        require(receipt.get('publicationAuthorized') is True and receipt.get('pageQAComplete') is True,
                'Publication authorization or QA absent')
    require(receipt.get('schemaVersion') == 'macro-refresh-publication-04' and receipt.get('scope') == SCOPE,
            'Refresh scope differs')
    require(receipt.get('baselineCommit') == BASE_COMMIT and receipt.get('snapshotSHA256') == SNAPSHOT_SHA,
            'Refresh baseline binding differs')
    require(receipt.get('historicalResearchAuthorizationExpanded') is False, 'Historical research cannot expand')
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
    quality = candidate_quality(root, base=base)
    if not candidate:
        require('medicalServices' in quality, 'Publication corrected entity candidate required')
    count = check_assets(Path(dist) if dist is not None else root / 'dist', receipt, root)
    return {'status': 'PASS_MACRO_V4_CANDIDATE' if candidate else 'PASS_INFLATION_ENTITY_REFRESH_04',
            'publicationAuthorized': not candidate, 'baselineCommit': BASE_COMMIT,
            'macroFiles': len(DATA_FILES), 'currentDataQuality': quality,
            'candidateSHA256': candidate_digest(receipt), 'distFilesScanned': count,
            'historicalResearchAuthorizationExpanded': False, 'privateOriginalReadbackPerformed': False}


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dist', type=Path, default=ROOT / 'dist')
    parser.add_argument('--candidate-quality', action='store_true', help='Read-only; never authorizes publication')
    parser.add_argument('--legacy-tests', action='store_true')
    args = parser.parse_args()
    if args.candidate_quality:
        receipt = make_receipt(dist=args.dist)
    else:
        require(args.legacy_tests, 'Publication requires the complete predecessor gate (--legacy-tests)')
        require((ROOT / RECEIPT).is_file(), 'Publication receipt absent')
        receipt = json.loads((ROOT / RECEIPT).read_bytes())
    result = verify(receipt, dist=args.dist, candidate=args.candidate_quality)
    result['completePredecessorGateReplayed'] = False
    if args.legacy_tests:
        from macro_refresh_v4_snapshot import replay_previous_gate
        result['predecessor'] = replay_previous_gate(candidate=args.candidate_quality)
        result['completePredecessorGateReplayed'] = True
    print(json.dumps(result, ensure_ascii=False))
