"""Limited publication of the reviewed Dec-Feb chapter. Restore, never re-sign, predecessor gates."""
import argparse
import base64
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import zlib

from macro_refresh_v3_snapshot import dependencies, execute
from payroll_ui_snapshot import safe, sha
from verify_comments_publish import require, public_commands
from verify_payroll_ui_publish import check_assets, public_files, private_scan

ROOT = Path(__file__).resolve().parents[1]
DATA = 'src/data/historyReplaySlowingHikesReviewed.json'
BASE = '67db76553dfc6dbaf129705683fe0fb9644df846'
SNAPSHOT = 'release/snapshots/slowing-hikes-base-67db765.json'
DIGEST = '924e2033d51e44958d25a130d49b758410f5f06bccf38fc35e9ff3531a413617'
REVIEW = '7404a0725388168a08fbaaf1b99bc641a6e59c098a96f068a74c9f62f1106fed'
RECEIPT = 'release/slowing-hikes-publication-01.json'
TOOLS = {SNAPSHOT, 'scripts/verify_slowing_release.py', 'scripts/test_slowing_release.py'}


def snapshot():
    raw = (ROOT / SNAPSHOT).read_bytes()
    require(sha(raw) == DIGEST, 'Snapshot binding differs')
    index = json.loads(raw)
    require(index['commit'] == BASE and len(index['pins']) == 347, 'Prior tree differs')
    require(set(index['revert']) == set(index['approved']) & set(index['pins']), 'Inverse scope')
    return index


@contextmanager
def predecessor():
    index = snapshot()
    with tempfile.TemporaryDirectory(prefix='slowing-prior-') as tmp:
        target = Path(tmp)
        for name, expected in index['pins'].items():
            path = safe(name)
            raw = (zlib.decompress(base64.b64decode(index['revert'][name], validate=True))
                   if name in index['revert'] else (ROOT / path).read_bytes())
            require(sha(raw) == expected, 'Baseline differs: ' + name)
            out = target / path
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw)
        yield target


def check_text(raw):
    private_scan(raw)
    data = json.loads(raw)
    limited = data['localReview']
    review = data['reviewProjection']
    require(data['publicationAuthorized'] is True and review['publicationAuthorized'] is True
            and limited['publicReleaseAllowed'] is True, 'Missing authorization')
    require(limited['fullStageReady'] is False and limited['strictHistoricalEligible'] is False
            and review['fullStageReady'] is False, 'Eligibility widened')
    current = '阶段性已发布 · 重点号覆盖不足'
    require(review['statusOverlay'] == data['localPresentation']['researchStatus'] == current, 'Disclosure')
    original = raw.decode().replace(current, '本机补充审阅稿 · 重点号覆盖不足，未发布')
    for key in ('publicationAuthorized', 'publicReleaseAllowed'):
        original = original.replace('"' + key + '": true', '"' + key + '": false')
    require(sha(original.encode()) == REVIEW, 'Not the approved research bytes')
    require(len(data['sources']) == len({s['id'] for s in data['sources']}) == 162, 'Bibliography')
    rows = data['wechatReview35']['monthly']
    works = [s for s in data['sources'] if s['kind'] == 'wechat']
    for row in rows:
        month = [s for s in works if s['publicationMonth'] == row['month']]
        require(row['admit'] == len(month) and row['used'] == sum(s['status'].startswith('用于具名观点比较') for s in month), 'Monthly use')
    require([[r['admit'], r['used'], r['priority'], r['gap']] for r in rows] ==
            [[36, 27, 6, 2], [35, 30, 5, 3], [35, 31, 5, 3]], 'Coverage changed')
    require(len(data['wechatReview35']['accounts']) == 14 and len(works) == 106, 'Scope changed')
    return [r['used'] for r in rows]


def verify(receipt, dist):
    index = snapshot()
    require(receipt['publicationAuthorized'] is True and receipt['fullStageReady'] is False
            and receipt['strictEligible'] is False and receipt['breadthPass'] is False
            and receipt['reviewSHA256'] == REVIEW and receipt['baseline'] == BASE, 'Scope not authorized')
    allowed = set(index['pins']) | set(index['approved']) | TOOLS
    require(set(public_files(ROOT)) == allowed | {RECEIPT}, 'Unexpected source file')
    require(set(receipt['sourcePins']) == allowed, 'Source pin coverage')
    for name, pin in receipt['sourcePins'].items():
        raw = (ROOT / safe(name)).read_bytes()
        require(sha(raw) == pin, 'Source pin: ' + name)
        if name not in TOOLS:
            require(pin == (index['approved'][name] if name in index['approved'] else index['pins'][name]),
                    'Unapproved change: ' + name)
    use = check_text((ROOT / DATA).read_bytes())
    require(receipt['distPins'], 'Missing verified assets')
    checked = check_assets(dist, receipt, ROOT)
    bundle = ''.join(p.read_text(encoding='utf8') for p in dist.glob('assets/index-*.js'))
    require(all(t in bundle for t in ('slowing-hikes-terminal-rate', '阶段性已发布 · 重点号覆盖不足', '公众号逐篇用途')), 'Chapter missing')
    return {'used': use, 'checkedAssets': checked, 'approvedProjection': True, 'fullStageReady': False}


def replay(candidate):
    with predecessor() as prior, dependencies(prior, ROOT) as source:
        workflow = 'verify-macro-candidate.yml' if candidate else 'deploy.yml'
        original = (prior / '.github/workflows' / workflow).read_text(encoding='utf8')
        cmds = public_commands(original.replace('- name: Public successor', '- name: Verify public successor'))
        require(len(cmds) == 2 and 'unittest' in cmds[0] and '--legacy-tests' in cmds[1], 'Predecessor commands')
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
        env.pop('VITE_CUSTOM_COMMENTS_ENABLED', None)
        env.pop('VITE_COMMENTS_API', None)
        build = dict(env, VITE_CUSTOM_COMMENTS_ENABLED='true', VITE_COMMENTS_API='https://macro-replay-comments.handizheng232.workers.dev')
        execute(['node', str(source / 'vite/bin/vite.js'), 'build'], prior, build)
        for cmd in cmds:
            output = execute([sys.executable, *cmd[1:]], prior, env)
            require(not re.search(r'\bskipped=|\.\.\. skipped|_FailedTest|expected failure|unexpected success|^FAILED', output, re.M), 'Inherited tests')
            if 'unittest' in cmd:
                require(re.search(r'Ran [1-9][0-9]* tests?', output) and 'OK' in output, 'Missing old tests')
            else:
                reports = [json.loads(line) for line in output.splitlines()
                           if line.startswith('{') and '"completePredecessorGateReplayed"' in line]
                require(reports and reports[-1]['completePredecessorGateReplayed'] is True, 'Incomplete predecessor')
        return cmds


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate-quality', action='store_true')
    parser.add_argument('--legacy-tests', action='store_true', required=True)
    parser.add_argument('--dist', type=Path, required=True)
    args = parser.parse_args()
    report = verify(json.loads((ROOT / RECEIPT).read_bytes()), args.dist)
    report['predecessor'] = replay(args.candidate_quality)
    report['completePredecessorGateReplayed'] = True
    print(json.dumps(report))
