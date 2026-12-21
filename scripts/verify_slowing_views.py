"""Publish only the approved expectation revision over the immutable CPI release."""
import argparse
from contextlib import contextmanager
import copy
import json
import os
from pathlib import Path
import sys
import tempfile

from macro_refresh_v4_snapshot import (dependencies, discover_ids, execute, execution_report,
                                       public_commands, require, safe, sha)
from verify_payroll_ui_publish import check_assets, private_scan, public_files

ROOT = Path(__file__).resolve().parents[1]
BASE = '3871f1a13e62ad231428a8c27d3d33c51bbb979d'
PRIOR = 'release/macro-refresh-publication-04.json'
PRIOR_SHA = '3f764c908fa0f7c66851875f357669cba3b65bb5a77997a381ee936f6e33c3dc'
SNAP = 'release/snapshots/slowing-views-base-3871f1a.json'
SNAP_SHA = '004fadca48854f14eb05ddb0ca8dadcdea38eef3009901fb9169f272551a8d7a'
REVIEW = '66325a6427cd6c772857a5a5fd2bef3004c72cf9a8d5d243d2fe7a722e1aa81c'
DATA = 'src/data/historyReplaySlowingViews36.json'
RECEIPT = 'release/slowing-views-publication-01.json'
TOOLS = {SNAP, 'scripts/verify_slowing_views.py', 'scripts/test_slowing_views.py'}
STATUS = '事前预期增订 · 阶段性已发布 · 重点号覆盖不足'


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
            and local['publicReleaseAllowed'] is True and review['statusOverlay'] == ui['researchStatus'] == STATUS,
            'Authorization or status')
    require(local['fullStageReady'] is False and review['fullStageReady'] is False
            and local['strictHistoricalEligible'] is False, 'Eligibility widened')
    review['statusOverlay'] = ui['researchStatus'] = '事前预期增订 · 本地审阅 · 重点号覆盖不足'
    data['publicationAuthorized'] = review['publicationAuthorized'] = local['publicReleaseAllowed'] = False
    require(sha((json.dumps(data, indent=2, ensure_ascii=False) + '\n').encode()) == REVIEW, 'Review mismatch')
    sources = {s['id']: s for s in data['sources']}
    previous_data = json.loads((ROOT / 'src/data/historyReplaySlowingHikesReviewed.json').read_bytes())
    require(previous_data['sources'] == data['sources'] and previous_data['marketPaths'] == data['marketPaths'],
            'Research scope changed')
    entries, works = set(), set()
    for old, section in zip(previous_data['marketAnalysis']['sections'], data['marketAnalysis']['sections'], strict=True):
        for prior in old['deepDive']['expectationTimeline']:
            ids = set()
            for item in section['deepDive']['expectationTimeline']:
                if item['month'] != prior['month']:
                    continue
                require(item['id'] not in entries and item['sourceIds'] == item['citationAliases']
                        and item['reviewedParagraphs'] == [{k: v for k, v in item.items() if k != 'reviewedParagraphs'}],
                        'Paragraph binding')
                entries.add(item['id'])
                ids.update(item['sourceIds'])
            require(set(prior['sourceIds']) <= ids <= set(sources), 'Missing citation')
            works.update(k for k in ids if sources[k]['kind'] == 'wechat')
    require((len(entries), len(works)) == (67, 81), 'Unexpected section coverage')
    return len(entries), len(works)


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
    count = check_assets(dist, receipt, ROOT)
    bundle = next(Path(dist).glob('assets/index-*.js')).read_text(encoding='utf8')
    require(STATUS in bundle and '事前预期增订 · 本地审阅' not in bundle and 'EX36-dollar-2023-02-04' in bundle,
            'Wrong article bundle')
    return {'article': article, 'assets': count, 'review': REVIEW}


def replay(candidate):
    with previous() as prior, dependencies(prior, ROOT) as modules:
        name = 'verify-macro-candidate.yml' if candidate else 'deploy.yml'
        workflow = (prior / '.github/workflows' / name).read_text(encoding='utf8')
        commands = public_commands(workflow.replace('- name: Public successor', '- name: Verify public successor'))
        require(len(commands) == 2 and 'unittest' in commands[0] and '--legacy-tests' in commands[1]
                and 'scripts/verify_macro_refresh_v4_publish.py' in commands[1], 'Predecessor command set')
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
