"""Ordinary five-document refresh over immutable policy-reality cc4 approval."""
import argparse
import calendar
import copy
import json
from pathlib import Path
import re
from macro_refresh_v3_snapshot import (ROOT, BASE_COMMIT, SNAPSHOT, SNAPSHOT_SHA, sha, snapshot_files,
                                       replay_previous_gate, run_history)
from verify_comments_publish import require, safe
from verify_cpi_correction_publish import (DATA_FILES, AUTHORIZATION, CORRECTED_REFERENCE,
                                          load_authorization, validate_current)

RECEIPT = 'release/macro-refresh-publication-03.json'
SCOPE = 'ordinary-five-macro-snapshots-over-policy-reality-v3'
EVIDENCE_KEYS = {'sourceAudit', 'frontend', 'data', 'browser'}
# Reviewed one-observation range repair; no runtime artifact or caller can
# widen these source permissions. The predecessor snapshots remain unchanged.
SOURCE_REPAIR_PINS = {
    'scripts/pce_distribution.py': '66504913966c91cbcbbf8203e56cf571071617cd6bdc0e97acc3b921ac8dc1d7',
    'scripts/test_pce_history_retention.py': 'deac13eef24bc64185a715ac917dd79b360fbcb0e6c02f8983dc542a35008b8b',
    'scripts/refresh_ifind_us_late_modules.py': '1da2066ccffe0fd5c59aa2b75b286ce05f3e7ad2d74cf4cad5676d35c3a754db',
    'scripts/test_macro_range_exceptions.py': '7af8753d84027b2e0ea8988039ed9715e97077854a60eb275241285ee228b9fd',
    'scripts/fixtures/macro_range_exceptions.json': '8c466a2ebce98b5d5f6828b47689fee5c63d6863f599196513b9102fed96933d',
}
INFRASTRUCTURE = {'scripts/run_data_tests.py', '.github/workflows/deploy.yml',
                  '.github/workflows/verify-macro-candidate.yml'}
IMPLEMENTATION = {SNAPSHOT, 'scripts/macro_refresh_v3_snapshot.py',
                  'scripts/test_macro_refresh_v3_snapshot.py',
                  'scripts/verify_macro_refresh_v3_publish.py',
                  'scripts/test_verify_macro_refresh_v3_publish.py'}


def expected_infrastructure(base):
    """Only the final production gate and necessary read-only CI adaptation."""
    runner = base['scripts/run_data_tests.py'].replace(
        b'from cpi_correction_snapshot import split_history, run_history',
        b'from macro_refresh_v3_snapshot import split_history, run_history')
    deploy = base['.github/workflows/deploy.yml'].replace(
        b"python -B -m unittest discover -s scripts -p 'test_verify_policy_reality_publish.py' -v",
        b"python -B -m unittest discover -s scripts -p 'test_*v3*.py' -v").replace(
        b'python -B scripts/verify_policy_reality_publish.py --legacy-tests --dist dist',
        b'python -B scripts/verify_macro_refresh_v3_publish.py --legacy-tests --dist dist')
    candidate = base['.github/workflows/verify-macro-candidate.yml'].replace(
        b'      - name: Install locked dependencies\n        run: npm ci\n',
        b"      - name: Install locked dependencies\n        run: |\n          npm ci\n          npm ci --prefix comments-worker\n"
        b"      - name: Setup Python\n        uses: actions/setup-python@v5\n        with:\n          python-version: '3.12'\n"
        b'      - name: Install public test dependencies\n        run: python -m pip install -r scripts/requirements-data-tests.txt\n')
    candidate = candidate.replace(
        b'      - name: Build exact candidate\n        run: npm run build\n',
        b'      - name: Test isolated comments backend (no secrets)\n        run: npm test --prefix comments-worker\n'
        b'      - name: Build exact candidate\n        env:\n          VITE_CUSTOM_COMMENTS_ENABLED: "true"\n'
        b'          VITE_COMMENTS_API: https://macro-replay-comments.handizheng232.workers.dev\n        run: npm run build\n')
    candidate = candidate.replace(
        b'      - name: Public successor contract unit tests\n        run: |\n'
        b"          python -B -m unittest discover -s scripts -p 'test_macro_refresh_v2_snapshot.py' -v\n"
        b"          python -S -B -m unittest discover -s scripts -p 'test_cpi_correction_snapshot.py' -v\n"
        b"          python -S -B -m unittest discover -s scripts -p 'test_verify_cpi_correction_publish.py' -v\n",
        b'      - name: Public successor and complete immutable predecessor chain\n        run: |\n'
        b"          python -B -m unittest discover -s scripts -p 'test_*v3*.py' -v\n"
        b'          python -B scripts/verify_macro_refresh_v3_publish.py --candidate-quality --legacy-tests\n')
    candidate = candidate.replace(b'| tee frontend-ci.log', b'| tee "$RUNNER_TEMP/frontend-ci.log"').replace(
        b'            frontend-ci.log\n', b'            ${{ runner.temp }}/frontend-ci.log\n')
    return {'scripts/run_data_tests.py': runner, '.github/workflows/deploy.yml': deploy,
            '.github/workflows/verify-macro-candidate.yml': candidate}


def check_scope(root, base):
    for name, expected in SOURCE_REPAIR_PINS.items():
        path = root / safe(name)
        require(path.is_file(), 'Missing reviewed source repair: ' + name)
        require(sha(path.read_bytes()) == expected, 'Reviewed source repair pin differs: ' + name)
    mutable = DATA_FILES | INFRASTRUCTURE | set(SOURCE_REPAIR_PINS)
    for name, raw in base.items():
        require((root / safe(name)).is_file(), 'Missing baseline file: ' + name)
        if name not in mutable:
            require((root / name).read_bytes() == raw, 'immutable research/source changed: ' + name)
    allowed = set(base) | IMPLEMENTATION | set(SOURCE_REPAIR_PINS) | {RECEIPT}
    # Exact local generated locations, not arbitrary matching path components.
    generated = ('node_modules/', 'dist/', '.git/', '__pycache__/',
                 'scripts/__pycache__/', 'comments-worker/node_modules/',
                 'comments-worker/.wrangler/')
    for path in root.rglob('*'):
        relative = path.relative_to(root)
        name = relative.as_posix()
        # Private provider inputs are local only, never publication inventory.
        if name.startswith('data/raw/'):
            continue
        if name == '.git' or name.startswith(generated):
            continue
        if path.is_file():
            require(path.resolve().is_relative_to(root.resolve()) and relative.as_posix() in allowed,
                    'Unapproved public file: ' + relative.as_posix())


def project_target_range_baseline(documents, baseline):
    """Project only the terminal monthly sample of two pinned FRED ranges.

    No input document or frozen baseline is mutated. All old values and all
    other dates survive for the unchanged validator's non-null/history checks.
    Independent raw-observation/month-end reconstruction is a source audit,
    not claimed by this public-data projection.
    """
    name = 'src/data/usLateModulesData.json'
    projected = copy.deepcopy(baseline)
    details = []
    for index, identity, code, side, english in (
            (2, 'fed_target_lower', 'DFEDTARL', '下限', 'Lower'),
            (3, 'fed_target_upper', 'DFEDTARU', '上限', 'Upper')):
        path = ('modules', 'fed', 'sections', 0, 'charts', 0, 'series', index)
        old, current, target = baseline[name], documents[name], projected[name]
        try:
            for key in path:
                old, current, target = old[key], current[key], target[key]
        except (KeyError, IndexError, TypeError):
            raise ValueError('Fed target projection path differs') from None
        require(isinstance(current.get('dates'), list) and isinstance(current.get('values'), list)
                and len(current['dates']) == len(current['values']) > 0,
                'series date/value lengths differ')
        require(all(isinstance(d, str) for d in current['dates']), 'non-text series date')
        removed = set(old['dates']) - set(current['dates'])
        if not removed:
            continue
        transform = '官方日频区间' + side + '保留制度首日并取各月最后有效值'
        expected = {'id': identity, 'unit': '%', 'frequency': '月', 'transformLabel': transform}
        source = {'provider': 'Federal Reserve Economic Data (FRED)',
                  'institution': 'Federal Reserve Board', 'code': code,
                  'name': 'Federal Funds Target Range - ' + english + ' Limit',
                  'rawUnit': '%', 'url': 'https://fred.stlouisfed.org/series/' + code}
        require(all(current.get(k) == old.get(k) == value for k, value in expected.items())
                and all(current.get('source', {}).get(k) == old.get('source', {}).get(k) == value
                        for k, value in source.items()), 'Fed target projection identity differs')
        last = old['dates'][-1]
        require(removed == {last}, 'Fed target projection removed nonterminal history')
        same_month = [(d, value) for d, value in zip(current['dates'], current['values'])
                      if d[:6] == last[:6]]
        require(len(same_month) == 1 and len(same_month[0][0]) == 8 and same_month[0][0] > last,
                'Fed target projection needs one same-month forward sample')
        replacement, value = same_month[0]
        month_end = last[:6] + str(calendar.monthrange(int(last[:4]), int(last[4:6]))[1])
        require(replacement == month_end, 'Fed target projection replacement is not month-end')
        require(value is not None, 'Fed target projection replacement is missing')
        target['dates'][-1] = replacement
        details.append({'file': name, 'path': [str(k) for k in path], 'id': identity, 'code': code,
                        'frequency': '月', 'transformLabel': transform, 'oldDate': last,
                        'replacementDate': replacement, 'oldBaselineValue': old['values'][-1],
                        'replacementValue': value})
    return projected, details


def candidate_quality(root=ROOT):
    root = Path(root)
    base = snapshot_files(root)
    check_scope(root, base)
    for name, expected in expected_infrastructure(base).items():
        require((root / name).read_bytes() == expected, 'Unapproved infrastructure change: ' + name)
    approval, _corrected = load_authorization(root)
    # The fixed corrected reference/source approval remains independently read
    # and verified. History retention compares to the NEWER cc4 public vintage,
    # never to an older correction reference that could permit truncation.
    documents = {n: json.loads((root / n).read_bytes()) for n in DATA_FILES}
    baseline = {n: json.loads(base[n]) for n in DATA_FILES}
    baseline, projections = project_target_range_baseline(documents, baseline)
    result = validate_current(documents, baseline, approval, root)
    result['baselineProjections'] = projections
    return result


def verify_assets(dist, receipt, root):
    dist = Path(dist)
    files = {p.relative_to(dist).as_posix(): p for p in dist.rglob('*') if p.is_file()}
    require(files and set(files) == set(receipt.get('distPins', {})), 'Current asset scope differs')
    public = {n.removeprefix('public/'): raw for n, raw in snapshot_files(root).items()
              if n.startswith('public/')}
    require({n for n in files if not n.startswith('assets/')} == set(public) | {'index.html'},
            'Current non-assets scope differs from frozen public resources')
    for name, path in files.items():
        safe(name)
        require(path.resolve().is_relative_to(dist.resolve()), 'Asset escapes dist')
        raw = path.read_bytes()
        require(sha(raw) == receipt['distPins'][name], 'Current asset pin differs: ' + name)
        require(path.suffix in {'.html', '.js', '.css', '.svg'}, 'Unapproved private asset type')
        require(not re.search(r'(?<![A-Za-z0-9])[A-Z]:[\\/]|unicodeStart|rawLiteral|rawHorizon|typedSupport', raw.decode()),
                'Current private support in dist')
        if name in public:
            require(raw == public[name], 'Current chart bytes differ')
    require('index.html' in files, 'Missing current HTML')
    html = files['index.html'].read_text(encoding='utf-8')
    linked = {n.removeprefix('/Macro/') for n in re.findall(r'(?:src|href)="(/Macro/assets/[^"]+)"', html)}
    require(len(linked) == 2 and linked <= set(files), 'Current HTML asset coverage differs')
    lazy = {n for n in files if n.startswith('assets/')} - linked
    require(len(lazy) == 1 and all(re.fullmatch(r'assets/giscus-[A-Za-z0-9_-]+\.js', n) for n in lazy),
            'Current lazy asset scope differs')
    entry = next((n for n in linked if n.endswith('.js')), None)
    require(entry is not None and all(('./' + Path(n).name).encode() in files[entry].read_bytes() for n in lazy),
            'Current lazy reference absent')
    require(b'https://macro-replay-comments.handizheng232.workers.dev' in
            b''.join(p.read_bytes() for p in files.values() if p.suffix == '.js'), 'Current production API absent')
    return len(files)


def make_receipt(root=ROOT, *, publication_authorized=False, qa_complete=False, evidence=None, dist=None):
    """Return only; never approve or write a real publication as a side effect."""
    root = Path(root)
    dist = Path(dist) if dist is not None else root / 'dist'
    return {'schemaVersion': 'macro-refresh-publication-03', 'scope': SCOPE,
            'baselineCommit': BASE_COMMIT, 'snapshotSHA256': SNAPSHOT_SHA,
            'publicationAuthorized': publication_authorized, 'pageQAComplete': qa_complete,
            'historicalResearchAuthorizationExpanded': False,
            **{key: {n: sha((root / n).read_bytes()) for n in sorted(names)} for key, names in (
                ('dataPins', DATA_FILES), ('infrastructurePins', INFRASTRUCTURE),
                ('implementationPins', IMPLEMENTATION), ('approvalPins', {AUTHORIZATION, CORRECTED_REFERENCE}))},
            'vintages': {n: json.loads((root / n).read_bytes())['generatedAt'] for n in sorted(DATA_FILES)},
            'qualityEvidence': copy.deepcopy(evidence or {}),
            'distPins': {p.relative_to(dist).as_posix(): sha(p.read_bytes())
                         for p in sorted(dist.rglob('*')) if p.is_file()}}


def verify(receipt, root=ROOT, dist=None):
    require(receipt.get('publicationAuthorized') is True and receipt.get('pageQAComplete') is True,
            'Publication authorization or QA absent')
    require(receipt.get('schemaVersion') == 'macro-refresh-publication-03' and receipt.get('scope') == SCOPE,
            'Refresh scope differs')
    require(receipt.get('baselineCommit') == BASE_COMMIT and receipt.get('snapshotSHA256') == SNAPSHOT_SHA,
            'Refresh baseline binding differs')
    require(receipt.get('historicalResearchAuthorizationExpanded') is False, 'Historical research cannot expand')
    for key, names in (('dataPins', DATA_FILES), ('infrastructurePins', INFRASTRUCTURE),
                       ('implementationPins', IMPLEMENTATION), ('vintages', DATA_FILES),
                       ('approvalPins', {AUTHORIZATION, CORRECTED_REFERENCE}), ('qualityEvidence', EVIDENCE_KEYS)):
        require(isinstance(receipt.get(key), dict) and set(receipt[key]) == names, key + ' coverage differs')
    for key, item in receipt['qualityEvidence'].items():
        require(isinstance(item, dict) and set(item) == {'status', 'sha256', 'dataPins'},
                'Quality evidence schema differs: ' + key)
        require(item['status'] == 'PASS' and isinstance(item['sha256'], str)
                and re.fullmatch('[0-9a-f]{64}', item['sha256']) is not None
                and item['dataPins'] == receipt['dataPins'], 'Quality evidence is not bound to this candidate: ' + key)
    root = Path(root)
    quality = candidate_quality(root)
    for key in ('dataPins', 'infrastructurePins', 'implementationPins', 'approvalPins'):
        for name, expected in receipt[key].items():
            require(sha((root / safe(name)).read_bytes()) == expected, 'Approved file changed: ' + name)
    for name in DATA_FILES:
        require(json.loads((root / name).read_bytes())['generatedAt'] == receipt['vintages'][name],
                'Vintage binding differs')
    result = {'status': 'PASS_ORDINARY_MACRO_REFRESH_03', 'macroFiles': len(DATA_FILES),
            'baselineCommit': BASE_COMMIT, 'currentDataQuality': quality,
            'historicalResearchAuthorizationExpanded': False, 'privateOriginalReadbackPerformed': False}
    if dist is not None:
        result['distFilesScanned'] = verify_assets(dist, receipt, root)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dist', type=Path)
    parser.add_argument('--legacy-tests', action='store_true')
    parser.add_argument('--candidate-quality', action='store_true', help='No publication authorization; read-only quality check')
    parser.add_argument('--history-tests', action='store_true', help='Versioned historical shard ledger, not authorization')
    args = parser.parse_args()
    if args.history_tests:
        result = run_history()
    elif args.candidate_quality:
        result = {'publicationAuthorized': False, 'currentDataQuality': candidate_quality()}
    else:
        result = verify(json.loads((ROOT / RECEIPT).read_bytes()), dist=args.dist)
    if args.legacy_tests:
        result['predecessor'] = replay_previous_gate()
    print(json.dumps(result, ensure_ascii=False))