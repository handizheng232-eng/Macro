"""Publish the reviewed long-end chapter. Replay the unchanged bank and older gates."""
import argparse
import copy
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sys
import tempfile

from macro_refresh_v4_snapshot import (dependencies, discover_ids, execute, execution_report,
                                       public_commands, require, safe, sha)
from verify_payroll_ui_publish import check_assets, private_scan, public_files

ROOT = Path(__file__).resolve().parents[1]
BASE = 'e3af539d36c93995cfe24e879ade22d3af4cea0d'
PRIOR = 'release/bank-stress-publication-01.json'
PRIOR_SHA = 'd849333398f8c34694d47e117166a0e13b30b48263877bea753e90f88219ac9d'
SNAP = 'release/snapshots/long-end-base-e3af539.json'
SNAP_SHA = '6331386e665864195cba2be9deb56a367b6f93615cff93ec947f3a0552418141'
REVIEW = 'a3553b7f172aa7fa50829b983496215e1aa9c265befe8ae5b1c7ee85e7d556aa'
DATA = 'src/data/historyReplayLongEnd.json'
RECEIPT = 'release/long-end-publication-01.json'
STATUS = '2023年7月至10月 · 三大主题深化 · 阶段性已发布'
NOTICE = '阶段性已发布 · 2023年7月至10月。机构判断按发表时点回看，不代表市场共识。'
ASSETS = '96d84a979ea2aa6c787fe1c6fee99c2fee088e7e2225fb89cc040a1d7c33dd5b'
TOOLS = {SNAP, 'scripts/verify_long_end_release.py', 'scripts/test_long_end_release.py'}


def previous_pins():
    raw = (ROOT / PRIOR).read_bytes()
    require(sha(raw) == PRIOR_SHA, 'Prior release differs')
    return {**json.loads(raw)['sourcePins'], PRIOR: PRIOR_SHA}


def snapshot():
    raw = (ROOT / SNAP).read_bytes()
    require(sha(raw) == SNAP_SHA, 'Inverse digest')
    data = json.loads(raw)
    require(data['commit'] == BASE and set(data['inverse']) == set(data['approved']) & set(previous_pins()),
            'Inverse scope')
    return data


@contextmanager
def previous():
    inverse = snapshot()['inverse']
    with tempfile.TemporaryDirectory(prefix='views-prior-') as tmp:
        prior = Path(tmp).resolve()
        for name, digest in previous_pins().items():
            raw = (ROOT / safe(name)).read_bytes()
            if name in inverse:
                lines = raw.decode().splitlines(True)
                for pos, after, before in reversed(inverse[name]):
                    require(lines[pos:pos + len(after)] == after, 'Inverse hunk: ' + name)
                    lines[pos:pos + len(after)] = before
                raw = ''.join(lines).encode()
            require(sha(raw) == digest, 'Previous bytes differ: ' + name)
            path = prior / safe(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        yield prior


def check_article(doc):
    data = copy.deepcopy(doc)
    review, local, ui = data['reviewProjection'], data['localReview'], data['localPresentation']
    require(data['publicationAuthorized'] is True and review['publicationAuthorized'] is True
            and local['publicReleaseAllowed'] is True and ui['researchStatus'] == STATUS
            and local['notice'] == NOTICE, 'Authorization or status')
    require(local['fullStageReady'] is False and review['fullStageReady'] is False
            and local['strictHistoricalEligible'] is False, 'Eligibility widened')
    coverage = local['verifiedCoverage']
    require(coverage['windQuotaExceptionAccepted'] is True and [
        (x['month'], x['Wind']['accepted'], x['WeChat']['accepted']) for x in coverage['rows']
    ] == [('2023-07', 0, 35), ('2023-08', 0, 35), ('2023-09', 0, 35), ('2023-10', 1, 36)], 'Quota')
    ui['researchStatus'] = '2023年7月至10月 · 本地审阅，未发布'
    local['notice'] = '本地审阅版 · 2023年7月至10月。机构判断按发表时点回看，不代表市场共识。'
    data['publicationAuthorized'] = review['publicationAuthorized'] = local['publicReleaseAllowed'] = False
    require(sha((json.dumps(data, indent=2, ensure_ascii=False) + '\n').encode()) == REVIEW, 'Review mismatch')
    ids = {x['id'] for x in data['sources']}
    require(len(ids) == len(data['sources']) and all(
        x['url'].startswith('https://') and x['historicalAsOfEligible'] is False
        and x['firstAvailableDate'] is None and 'Wind' not in x['kind'] for x in data['sources']), 'Eligibility or links')
    entries = list(review['conclusion'])
    works = set()
    for s, mirror in zip(data['marketAnalysis']['sections'], review['monthlyProgress'], strict=True):
        summary = s['periodSummary']['reviewedParagraphs']
        require(s['id'] == mirror['topicId'] and summary == mirror['paragraphs'], 'Summary mirror')
        entries.extend(summary)
        entries.extend(s['aspectSummaries'].values())
        for field, blocks in s['deepDive'].items():
            if field in ('realityTimeline', 'expectationTimeline'):
                require({b['month'] for b in blocks} == {x['month'] for x in coverage['rows']}, 'Missing month')
            for block in blocks:
                entries.extend(block['reviewedParagraphs'])
                if field == 'expectationTimeline':
                    works.update(k for k in block['sourceIds'] if k.startswith('WX-'))
    require(len(set(e['id'] for e in entries)) == len(entries) and len(works) == 116 and
            all(e['sourceIds'] and set(e['sourceIds']) <= ids for e in entries), 'Paragraph binding')
    return len(entries), sum(len(e['sourceIds']) for e in entries), len(ids)


def verify(receipt, dist):
    require(receipt['publicationAuthorized'] is True and receipt['fullStageReady'] is False
            and receipt['strictEligible'] is False and receipt['baseline'] == BASE
            and receipt['reviewSHA256'] == REVIEW, 'Scope not authorized')
    expected = {**previous_pins(), **snapshot()['approved']}
    files = public_files(ROOT)
    require(set(files) == set(expected) | TOOLS | {RECEIPT}, 'Source inventory')
    pins = receipt['sourcePins']
    require(set(pins) == set(expected) | TOOLS, 'Source coverage')
    for name, digest in pins.items():
        require(sha(files[name].read_bytes()) == digest and (name in TOOLS or expected[name] == digest),
                'Source differs: ' + name)
    require(receipt['distPins'], 'Asset inventory empty')
    raw = (ROOT / DATA).read_bytes()
    private_scan(raw)
    article = check_article(json.loads(raw))
    require(article == (334, 1021, 181), 'Reviewed coverage')
    require(sha(json.dumps(receipt['distPins'], sort_keys=True).encode()) == ASSETS, 'Build differs')
    count = check_assets(dist, receipt, ROOT)
    bundle = next(Path(dist).glob('assets/index-*.js')).read_text(encoding='utf8')
    require(STATUS in bundle and NOTICE in bundle and '阶段性已发布 · Wind数量例外' in bundle
            and '本地审阅版 · 2023年7月至10月' not in bundle and 'higher-for-longer' in bundle
            and 'BS-dollar-expectationTimeline-view-fx-feedback' in bundle
            and 'EX36-dollar-2023-02-04' in bundle, 'Wrong article bundle')
    return {'article': article, 'assets': count, 'review': REVIEW}


def replay(candidate):
    with previous() as prior, dependencies(prior, ROOT) as modules:
        name = 'verify-macro-candidate.yml' if candidate else 'deploy.yml'
        workflow = (prior / '.github/workflows' / name).read_text(encoding='utf8')
        commands = public_commands(workflow.replace('- name: Public successor', '- name: Verify public successor'))
        require(len(commands) == 2 and 'unittest' in commands[0] and '--legacy-tests' in commands[1]
                and 'scripts/verify_bank_stress_release.py' in commands[1], 'Predecessor command set')
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
        env.pop('VITE_COMMENTS_API', None)
        env.pop('VITE_CUSTOM_COMMENTS_ENABLED', None)
        build = dict(env, VITE_CUSTOM_COMMENTS_ENABLED='true',
                     VITE_COMMENTS_API='https://macro-replay-comments.handizheng232.workers.dev')
        execute(['node', str(modules / 'vite/bin/vite.js'), 'build'], prior, build)
        suite, gate = commands
        ids = discover_ids(prior, suite[suite.index('-p') + 1], env)
        report = execution_report(execute([sys.executable, *suite[1:]], prior, env), ids)
        output = execute([sys.executable, *gate[1:]], prior, env)
        result = json.loads(output.strip().splitlines()[-1])
        require(ids and result['completePredecessorGateReplayed'] is True, 'Incomplete predecessor gate')
        return {'commands': commands, 'tests': report['run'], 'baseline': BASE}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dist', type=Path, required=True)
    parser.add_argument('--candidate-quality', action='store_true')
    parser.add_argument('--legacy-tests', action='store_true', required=True)
    args = parser.parse_args()
    result = verify(json.loads((ROOT / RECEIPT).read_bytes()), args.dist)
    result['predecessor'] = replay(args.candidate_quality)
    result['completePredecessorGateReplayed'] = True
    print(json.dumps(result))
