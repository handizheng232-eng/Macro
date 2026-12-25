"""Gate the reviewed December vintage separately from the historical research approvals."""
import argparse
import json
from pathlib import Path
import re
from typing import Any

import macro_refresh_v5_quality as quality
import macro_refresh_v5_snapshot as snapshot
from macro_refresh_v5_snapshot import (ROOT, BASE, ADDITIONS, INFRA, DATA_FILES, require, sha)
from verify_macro_refresh_v4_publish import public_files
from verify_payroll_ui_publish import private_scan, check_assets

RECEIPT = 'release/macro-refresh-publication-05.json'
EVIDENCE = {'sourceAudit', 'data', 'frontend', 'browser', 'independentReview', 'predecessorGate'}


def infrastructure(base):
    result = {}
    for name in INFRA:
        raw = base[name]
        if name == snapshot.RUNNER:
            replacements = [(b'from macro_refresh_v4_snapshot import split_history, run_history',
                             b'from macro_refresh_v5_snapshot import split_history, run_history')]
        else:
            replacements = [(b'test_aggressive_depth_release*.py', b'test_macro_refresh_v5.py'),
                            (b'verify_aggressive_depth_release.py', b'verify_macro_refresh_v5_publish.py')]
            if name == snapshot.DEPLOY:
                replacements.append((b'Verify aggressive hikes and QT replay and complete publication history',
                                     b'Verify nine-module data and complete publication history'))
        for old, new in replacements:
            require(raw.count(old) == 1, 'Previous command mismatch')
            raw = raw.replace(old, new)
        result[name] = raw
    return result


def make_receipt(root=ROOT) -> dict[str, Any]:
    """Build a provisional binding only. The reviewed build pins are NOT proof of a build."""
    base = snapshot.snapshot_files(root)
    files = public_files(root)
    names = set(base) | ADDITIONS
    require(set(files) - {RECEIPT} == names, 'Public inventory differs')
    for name, raw in infrastructure(base).items():
        require(files[name].read_bytes() == raw, 'Command boundary differs: ' + name)
    reviewed = quality.sources(root)
    pins = {n: sha(files[n].read_bytes()) for n in sorted(names)}
    for name in DATA_FILES:
        require(pins[name] == reviewed['dataPins'][name], 'Outside reviewed data: ' + name)
        require(json.loads(files[name].read_bytes())['generatedAt'] == reviewed['vintages'][name],
                'Acquisition time differs: ' + name)
    for name in DATA_FILES | ADDITIONS | INFRA:
        private_scan(files[name].read_bytes())
    return {'schemaVersion': 'macro-refresh-05', 'scope': 'nine-modules-20261225', 'baselineCommit': BASE,
            'historicalResearchAuthorizationExpanded': False, 'publicationAuthorized': False,
            'pageQAComplete': False, 'sourcePins': pins, 'qualityEvidence': {},
            **{k: reviewed[k] for k in ('dataPins', 'vintages', 'distPins')}}


def candidate_digest(receipt):
    immutable = {k: v for k, v in receipt.items() if k not in {'publicationAuthorized', 'pageQAComplete', 'qualityEvidence'}}
    return sha(json.dumps(immutable, sort_keys=True, separators=(',', ':'), allow_nan=False).encode())


def validate_receipt(receipt, *, candidate, root=ROOT):
    require(candidate_digest(receipt) == candidate_digest(make_receipt(root)), 'Source / release binding differs')
    flags = (receipt.get('publicationAuthorized'), receipt.get('pageQAComplete'))
    require(all(type(x) is bool for x in flags), 'Invalid authorization fields')
    if candidate:
        return False
    require(all(flags), 'Publication authorization missing')
    evidence = receipt.get('qualityEvidence')
    require(isinstance(evidence, dict) and set(evidence) == EVIDENCE, 'Incomplete evidence')
    for item in evidence.values():
        require(isinstance(item, dict) and set(item) == {'status', 'sha256', 'candidateSHA256'} and
                item['status'] == 'PASS' and item['candidateSHA256'] == candidate_digest(receipt) and
                isinstance(item['sha256'], str) and re.fullmatch('[0-9a-f]{64}', item['sha256']),
                'Unbound evidence')
    return True


def verify(receipt, dist, *, candidate=False, root=ROOT):
    authorized = validate_receipt(receipt, candidate=candidate, root=root)
    prior = snapshot.snapshot_files(root)
    docs = {k: json.loads((root / k).read_bytes()) for k in DATA_FILES}
    checks = quality.validate(docs, {k: json.loads(prior[k]) for k in DATA_FILES}, root)
    count = check_assets(Path(dist).absolute(), receipt, root)
    js = next(Path(dist).glob('assets/index-*.js')).read_text(encoding='utf8')
    require(all(v in js for v in receipt['vintages'].values()) and all(x in js for x in (
        'AQ-OPEN-01', 'AQ1-R10-01', 'aggressive-hikes-qt', 'BS-D-policy-31', 'SL-D-growth-100',
        'higher-for-longer', '由2022=100季调指数计算12个月同比')) and '由2017=100季调指数计算12个月同比' not in js,
        'Current bundle differs from approved data and research')
    return {'status': 'PASS_NINE_MODULES_05' if authorized else 'PASS_CANDIDATE_05',
            'publicationAuthorized': authorized, 'historicalResearchAuthorizationExpanded': False,
            'candidateSHA256': candidate_digest(receipt), 'assets': count, 'quality': checks,
            'completePredecessorGateReplayed': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dist', type=Path, required=True)
    parser.add_argument('--legacy-tests', action='store_true', required=True)
    parser.add_argument('--candidate-quality', action='store_true')
    args = parser.parse_args()
    record = make_receipt() if args.candidate_quality else json.loads((ROOT / RECEIPT).read_bytes())
    report = verify(record, args.dist, candidate=args.candidate_quality)
    report['predecessor'] = snapshot.replay(candidate=args.candidate_quality)
    report['completePredecessorGateReplayed'] = report['predecessor']['completePredecessorGateReplayed']
    print(json.dumps(report))
