"""Publish the approved June-November 2022 replay and run its exact predecessor."""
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
BASE = '4aa4a2efd6cabb827cd838637b321b9316d19653'
PRIOR = 'release/dual-depth-publication-01.json'
PRIOR_SHA = '19b798a1d31032fece413bfe159f1a6f8203b08d19a794adfd9f02324de12e6c'
SNAP = 'release/snapshots/aggressive-depth-base-4aa4a2e.json'
SNAP_SHA = '8b1827c6659f95c2441960657dabbffa319ad08acd236dcfb53541d49d356782'
RECEIPT = 'release/aggressive-depth-publication-01.json'
TOOLS = {SNAP, 'scripts/verify_aggressive_depth_release.py', 'scripts/test_aggressive_depth_release.py'}
ARTICLE = 'src/data/historyReplayAggressiveHikesQt.json'
REVIEW = 'f281f96f00d786a1947befc132abf07e40069f0e74cf8f71935312f727a20f07'
OVERVIEW = 'src/inflationOverview.ts'
CARD_REVIEW = '95a154f1fab4b5128c80f272b4b1242bcb4b4ab28216da741a64a83739a14956'
ASSETS = 'fabd03bd843162ea522c3918c9ac304bfe8a994150347f1b492ed6f2a9618104'
DRAFT = '五主题深化 · 本地审阅'
STATUS = '五主题深化 · 阶段性已发布'
MONTHS = [f'2022-{n:02d}' for n in range(6, 12)]
# Paragraphs, citation links, works, summary, ex ante, reality, separate monthly mirrors.
COUNTS = (390, 1082, 129, 58, 101, 132, 48)


def encoded(doc):
    # This article and both public fixtures are exact-byte CRLF JSON.
    return (json.dumps(doc, ensure_ascii=False, indent=2) + '\n').replace('\n', '\r\n').encode()


def previous_pins():
    raw = (ROOT / PRIOR).read_bytes()
    require(sha(raw) == PRIOR_SHA, 'Prior release differs')
    return {**json.loads(raw)['sourcePins'], PRIOR: PRIOR_SHA}


def snapshot():
    raw = (ROOT / SNAP).read_bytes()
    require(sha(raw) == SNAP_SHA, 'Inverse digest')
    data = json.loads(raw)
    changed = set(data['approved']) & set(previous_pins())
    require(data['commit'] == BASE and set(data['inverse']) | {ARTICLE} == changed
            and ARTICLE not in data['inverse'], 'Inverse scope')
    return data


def prior_article(intro):
    # The two public fixtures already hold the old article minus one introduction.
    # Bind their input bytes and the complete reconstructed result to the preceding receipt.
    pins = previous_pins()

    def fixture(name):
        path = 'src/data/policyReality' + name + '.fixture.json'
        raw = (ROOT / path).read_bytes()
        require(sha(raw) == pins[path], 'Previous fixture')
        return json.loads(raw)

    base, policy = fixture('Legacy'), fixture('Expected')
    first = base['marketAnalysis']['sections'][0]
    first['reality'] = intro['text']
    first['aspectSummaries']['realityTimeline'] = intro
    first['deepDive']['realityTimeline'] = policy['months']
    more = [key for month in policy['months'] for key in month['sourceIds']]
    first['sourceIds'] = list(dict.fromkeys(first['sourceIds'] + more))
    base['sources'].extend(policy['sources'])
    raw = encoded(base)
    require(sha(raw) == pins[ARTICLE], 'Previous article')
    return raw


@contextmanager
def previous():
    snap = snapshot()
    with tempfile.TemporaryDirectory(prefix='qt-prior-') as tmp:
        prior = Path(tmp).resolve()
        for name, digest in previous_pins().items():
            path = safe(name)
            raw = (ROOT / path).read_bytes()
            if name in snap['approved']:
                require(sha(raw) == snap['approved'][name], 'Unapproved inverse input: ' + name)
                if name == ARTICLE:
                    raw = prior_article(snap['previousPolicyIntro'])
                else:
                    lines = raw.decode().splitlines(True)
                    for pos, after, before in reversed(snap['inverse'][name]):
                        require(lines[pos:pos + len(after)] == after, 'Inverse hunk: ' + name)
                        lines[pos:pos + len(after)] = before
                    raw = ''.join(lines).encode()
            require(sha(raw) == digest, 'Previous bytes differ: ' + name)
            (prior / path).parent.mkdir(parents=True, exist_ok=True)
            (prior / path).write_bytes(raw)
        yield prior


def check_article(doc):
    data = copy.deepcopy(doc)
    local, review, ui = data['localReview'], data['reviewProjection'], data['localPresentation']
    require(review['publicationAuthorized'] is True and local['publicReleaseAllowed'] is True
            and ui['researchStatus'] == STATUS and local['notice'].startswith(STATUS + '。'),
            'Publication state')
    require(local['strictHistoricalEligible'] is False and local['fullStageReady'] is False
            and review['fullStageReady'] is False and all(
                row['historicalAsOfEligible'] is False and row['firstAvailableDate'] is None
                and row['retrospectiveOnly'] is True for row in data['sources']), 'Eligibility changed')
    coverage = local['verifiedCoverage']
    require(coverage['windQuotaExceptionAccepted'] is True and coverage['star'] == {
        'obtained': None, 'historicalAvailability': 'unconfirmed'} and [
        (r['month'], r['Wind']['accepted'], r['WeChat']['accepted']) for r in coverage['rows']
    ] == list(zip(MONTHS, [11, 12, 10, 12, 11, 13], [15, 15, 15, 24, 15, 17])), 'Quota changed')
    require(data['startDate'] == '2022-06-01' and data['endDate'] == data['asOf'] == '2022-11-30'
            and review['schema'] == 'aggressive-qt-monthly-depth-v1', 'Scope changed')
    sections = data['marketAnalysis']['sections']
    require([s['title'] for s in sections] == ['货币政策', '通胀', '增长与就业', '美债收益率曲线', '美元'],
            'Topics changed')
    rows = list(review['conclusion'])
    summaries = views = reality = mirrors = 0
    for section, mirror in zip(sections, review['monthlyProgress'], strict=True):
        summary = section['periodSummary']['reviewedParagraphs']
        monthly = [p for p in summary if p['month']]
        require(mirror == {'topicId': section['id'], 'paragraphs': monthly}, 'Mirror mismatch')
        require(list(dict.fromkeys(r['month'] for r in monthly)) == MONTHS, 'Months missing')
        summaries += len(summary)
        mirrors += len(monthly)
        rows.extend(summary)
        rows.extend(section['aspectSummaries'].values())
        for field, blocks in section['deepDive'].items():
            if field in ('expectationTimeline', 'realityTimeline'):
                require([b['month'] for b in blocks] == MONTHS, 'Months out of order')
            for block in blocks:
                children = block.get('reviewedParagraphs', [block])
                rows.extend(children)
                if field == 'expectationTimeline':
                    views += len(children)
                if field == 'realityTimeline':
                    reality += len(children)
    ids = {s['id'] for s in data['sources']}
    links = [k for r in rows for k in r['sourceIds']]
    require(len(ids) == len(data['sources']) and set(links) == ids and all(
        r['sourceIds'] and len(set(r['sourceIds'])) == len(r['sourceIds']) for r in rows), 'Citation coverage')
    result = len(rows), len(links), len(ids), summaries, views, reality, mirrors
    require(result == COUNTS, 'Article coverage')
    # Undo exactly two booleans and two status strings, then compare every reviewed byte.
    local['publicReleaseAllowed'] = review['publicationAuthorized'] = False
    ui['researchStatus'] = DRAFT
    local['notice'] = DRAFT + '，尚未替换线上稿。' + local['notice'].removeprefix(STATUS + '。')
    require(sha(encoded(data)) == REVIEW, 'Review bytes differ')
    return result


def verify(receipt, dist):
    require(receipt['publicationAuthorized'] is True and receipt['review'] == REVIEW
            and receipt['fullStageReady'] is False and receipt['strictEligible'] is False
            and receipt['baseline'] == BASE, 'Scope not authorized')
    expected = {**previous_pins(), **snapshot()['approved']}
    files = public_files(ROOT)
    require(set(files) == set(expected) | TOOLS | {RECEIPT}, 'Source inventory')
    pins = receipt['sourcePins']
    require(set(pins) == set(expected) | TOOLS, 'Source coverage')
    for name, digest in pins.items():
        require(sha(files[name].read_bytes()) == digest and (name in TOOLS or expected[name] == digest),
                'Source differs: ' + name)
    require(sha(json.dumps(receipt['distPins'], sort_keys=True).encode()) == ASSETS, 'Build differs')
    card = files[OVERVIEW].read_bytes()
    require(card.count(STATUS.encode()) == 1 and sha(card.replace(STATUS.encode(), DRAFT.encode())) == CARD_REVIEW,
            'Unapproved overview')
    raw = files[ARTICLE].read_bytes()
    private_scan(raw)
    article = check_article(json.loads(raw))
    count = check_assets(dist, receipt, ROOT)
    bundle = next(Path(dist).glob('assets/index-*.js')).read_text(encoding='utf8')
    require(all(marker in bundle for marker in (STATUS, 'AQ-OPEN-01', 'AQ1-R10-01', 'aggressive-hikes-qt',
            'BS-D-policy-31', 'SL-D-growth-100', 'higher-for-longer')) and DRAFT not in bundle,
            'Article bundle mismatch')
    return {'article': article, 'assets': count, 'review': REVIEW}


def replay(candidate):
    with previous() as prior, dependencies(prior, ROOT) as modules:
        name = 'verify-macro-candidate.yml' if candidate else 'deploy.yml'
        workflow = (prior / '.github/workflows' / name).read_text(encoding='utf8')
        commands = public_commands(workflow.replace('- name: Public successor', '- name: Verify public successor'))
        require(len(commands) == 2 and 'unittest' in commands[0] and '--legacy-tests' in commands[1]
                and 'scripts/verify_dual_depth_release.py' in commands[1], 'Predecessor command set')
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