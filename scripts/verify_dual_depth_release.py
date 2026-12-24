"""Publish the accepted bank and slowing chapters without changing the prior gate."""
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
BASE = '7dfb459dc9806b8c19786b15ceef3fbab0672fe9'
PRIOR = 'release/long-end-publication-01.json'
PRIOR_SHA = 'b888f9d0c057fd555d44e51e4118a923a48b1fe18c743f250ca5600263c84bf9'
SNAP = 'release/snapshots/dual-depth-base-7dfb459.json'
SNAP_SHA = '6708893258f5bd5ebdf759e21c82d2644a6a1e4a767f1ae60f80aaf76277f616'
RECEIPT = 'release/dual-depth-publication-01.json'
ASSETS = '63858af4e31e1a3829626cde1e5ea1eca35111bd5549109ed366097c488bf902'
TOOLS = {SNAP, 'scripts/verify_dual_depth_release.py', 'scripts/test_dual_depth_release.py'}
ARTICLES = {'bank': 'src/data/historyReplayBankStress.json',
            'slow': 'src/data/historyReplaySlowingViews36.json'}
REVIEWS = {'bank': '767eebe1e52a288ce7f3c1e3cf6b5ad83a20411b7b3f1ed8ea560b8f9232c26c',
           'slow': '248c044210a66a4c8f00753d4b92c54eccd74505e10fe1926b2b5b6928429f20'}
STATUS = {'bank': '2023年3月至6月 · 阶段总结与现实深化 · 阶段性已发布',
          'slow': '阶段总结与现实深化 · 阶段性已发布 · 重点号覆盖不足'}
QUOTAS = {'bank': [('2023-03', 12, 36), ('2023-04', 12, 35), ('2023-05', 12, 40), ('2023-06', 11, 36)],
          'slow': [('2022-12', 5, 36), ('2023-01', 6, 35), ('2023-02', 9, 35)]}
# Visible paragraphs, citations, bibliography, summaries, reality (excluding leads), ex-ante.
COUNTS = {'bank': (356, 911, 220, 40, 125, 67), 'slow': (304, 1014, 162, 40, 104, 67)}


def encoded(doc):
    return (json.dumps(doc, ensure_ascii=False, indent=2) + '\n').encode()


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


def restore_article(raw, changes):
    """Inverse only the approved fields; recover old mirrors from the old summaries."""
    doc = json.loads(raw)
    for path, digest, original in changes:
        target = doc
        for part in path[:-1]:
            target = target[part]
        key = path[-1]
        require(sha(encoded(target[key])) == digest, 'Inverse field: ' + str(path))
        target[key] = original
    for section, mirror in zip(doc['marketAnalysis']['sections'], doc['reviewProjection']['monthlyProgress'], strict=True):
        require(section['id'] == mirror['topicId'], 'Inverse mirror order')
        mirror['paragraphs'] = section['periodSummary']['reviewedParagraphs']
    return encoded(doc)


@contextmanager
def previous():
    snap = snapshot()
    inverse, approved = snap['inverse'], snap['approved']
    with tempfile.TemporaryDirectory(prefix='dual-prior-') as tmp:
        prior = Path(tmp).resolve()
        for name, digest in previous_pins().items():
            raw = (ROOT / safe(name)).read_bytes()
            if name in ARTICLES.values():
                require(sha(raw) == approved[name], 'Unapproved article for inverse')
                raw = restore_article(raw, inverse[name])
            elif name in inverse:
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


def check_article(name, doc):
    data = copy.deepcopy(doc)
    review, local, ui = data['reviewProjection'], data['localReview'], data['localPresentation']
    require(data['publicationAuthorized'] is True and review['publicationAuthorized'] is True
            and local['publicReleaseAllowed'] is True and ui['researchStatus'] == STATUS[name]
            and local['notice'].startswith('阶段性已发布。'), 'Authorization or status')
    require(local['fullStageReady'] is False and review['fullStageReady'] is False
            and local['strictHistoricalEligible'] is False and all(
                s['historicalAsOfEligible'] is False and s['firstAvailableDate'] is None
                for s in data['sources']), 'Eligibility changed')
    coverage = local['verifiedCoverage']
    require(coverage['windQuotaExceptionAccepted'] is True and [
        (x['month'], x['Wind']['accepted'], x['WeChat']['accepted']) for x in coverage['rows']
    ] == QUOTAS[name], 'Quota mismatch')
    sections = data['marketAnalysis']['sections']
    require([s['id'] for s in sections] == ['policy', 'inflation', 'growth', 'bonds', 'dollar'], 'Topics')
    for s, mirror in zip(sections, review['monthlyProgress'], strict=True):
        require(mirror == {'topicId': s['id'], 'paragraphs': s['periodSummary']['reviewedParagraphs']},
                'Mirror mismatch')

    # Reconstruct the two signed-off local byte streams, never the earlier published editions.
    data['publicationAuthorized'] = review['publicationAuthorized'] = local['publicReleaseAllowed'] = False
    local['notice'] = '本地修订，未发布。' + local['notice'].removeprefix('阶段性已发布。')
    ui['researchStatus'] = STATUS[name].replace('阶段性已发布', '本地审阅')
    if name == 'slow':
        require(review['statusOverlay'] == STATUS[name], 'Authorization overlay')
        review['statusOverlay'] = ui['researchStatus']
    require(sha(encoded(data)) == REVIEWS[name], 'Review mismatch: ' + name)

    sources = {s['id'] for s in data['sources']}
    rows = list(review['conclusion'])
    summaries = reality = expectations = 0
    for s in sections:
        summary = s['periodSummary']['reviewedParagraphs']
        summaries += len(summary)
        rows.extend(summary)
        rows.extend(s['aspectSummaries'].values())
        for field, blocks in s['deepDive'].items():
            if field in ('realityTimeline', 'expectationTimeline'):
                require(list(dict.fromkeys(b['month'] for b in blocks)) == [x[0] for x in QUOTAS[name]], 'Months')
            for block in blocks:
                # Older non-timeline columns can contain a paragraph directly.
                children = block.get('reviewedParagraphs', [block])
                rows.extend(children)
                if field == 'realityTimeline':
                    reality += len(children)
                if field == 'expectationTimeline':
                    expectations += len(children)
    require(len(sources) == len(data['sources']) and all(r['sourceIds'] and set(r['sourceIds']) <= sources
            for r in rows), 'Citation coverage')
    result = len(rows), sum(len(r['sourceIds']) for r in rows), len(sources), summaries, reality, expectations
    require(result == COUNTS[name], 'Article coverage')
    return result


def verify(receipt, dist):
    require(receipt['publicationAuthorized'] is True and receipt['fullStageReady'] is False
            and receipt['strictEligible'] is False and receipt['baseline'] == BASE
            and receipt['reviews'] == REVIEWS, 'Scope not authorized')
    expected = {**previous_pins(), **snapshot()['approved']}
    files = public_files(ROOT)
    require(set(files) == set(expected) | TOOLS | {RECEIPT}, 'Source inventory')
    pins = receipt['sourcePins']
    require(set(pins) == set(expected) | TOOLS, 'Source coverage')
    for name, digest in pins.items():
        require(sha(files[name].read_bytes()) == digest and (name in TOOLS or expected[name] == digest),
                'Source differs: ' + name)
    require(sha(json.dumps(receipt['distPins'], sort_keys=True).encode()) == ASSETS, 'Build differs')
    articles = {}
    for key, path in ARTICLES.items():
        raw = files[path].read_bytes()
        private_scan(raw)
        articles[key] = check_article(key, json.loads(raw))
    count = check_assets(dist, receipt, ROOT)
    bundle = next(Path(dist).glob('assets/index-*.js')).read_text(encoding='utf8')
    require(all(value in bundle for value in (*STATUS.values(), 'BS-D-policy-31', 'SL-D-growth-100',
            'bank-stress-tightening', 'slowing-hikes-terminal-rate', 'higher-for-longer',
            '2023年7月至10月 · 三大主题深化 · 阶段性已发布')) and
            '阶段总结与现实深化 · 本地审阅' not in bundle, 'Article bundle mismatch')
    return {'articles': articles, 'assets': count, 'reviews': REVIEWS}


def replay(candidate):
    with previous() as prior, dependencies(prior, ROOT) as modules:
        name = 'verify-macro-candidate.yml' if candidate else 'deploy.yml'
        workflow = (prior / '.github/workflows' / name).read_text(encoding='utf8')
        commands = public_commands(workflow.replace('- name: Public successor', '- name: Verify public successor'))
        require(len(commands) == 2 and 'unittest' in commands[0] and '--legacy-tests' in commands[1]
                and 'scripts/verify_long_end_release.py' in commands[1], 'Predecessor command set')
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
