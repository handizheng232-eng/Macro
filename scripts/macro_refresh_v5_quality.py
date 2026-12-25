"""A single audited nine-module vintage. Never relabel the original vendor response."""
import copy
from decimal import Decimal, ROUND_HALF_UP
import json

import cpi_medical_v4 as entity
import macro_refresh_v4_snapshot as v4
from macro_refresh_v2_quality import validate_documents
from macro_refresh_v5_snapshot import BASE, ROOT, require, sha
from verify_cpi_correction_publish import DATA_FILES, load_authorization

SOURCES = 'release/macro-refresh-sources-05.json'
SOURCE_SHA = 'f33fe2341ea398f78d5e6a480e78f8f0f1e2d28e8c12e8584bd820eb3f81a545'
GDP = 'src/data/usGdpData.json'
LATE = 'src/data/usLateModulesData.json'


def sources(root=ROOT):
    raw = (root / SOURCES).read_bytes()
    require(sha(raw) == SOURCE_SHA, 'Reviewed source record differs')
    doc = json.loads(raw)
    require(doc['baseline'] == BASE and set(doc['dataPins']) == DATA_FILES, 'Wrong batch scope')
    return doc


def ip(docs, name):
    if name == GDP:
        return docs[GDP]['sections']['cycleTracking']['charts'][1]['series'][3]
    return docs[LATE]['modules']['pmi']['sections'][0]['charts'][0]['series'][1]


def korea(docs):
    return docs[LATE]['modules']['pmi']['sections'][3]['charts'][0]['series'][0]


def targets(docs):
    return docs[LATE]['modules']['fed']['sections'][0]['charts'][0]['series']


def series_hash(row):
    return sha(json.dumps([row['dates'], row['values']], separators=(',', ':'), allow_nan=False).encode())


def project(docs, baseline, root=ROOT):
    """Change three unit/transform fields and two partial-month dates in a copy only."""
    ref = copy.deepcopy(baseline)
    proof = sources(root)
    pins = proof['seriesHashes']
    for name, key in [(GDP, 'industrial_production'), (LATE, 'industrial_production_yoy')]:
        before, current = ip(ref, name), ip(docs, name)
        require(before['id'] == current['id'] == key and
                before['source']['code'] == current['source']['code'] == 'G006598549' and
                before['source']['rawUnit'] == '2017年=100' and current['source']['rawUnit'] == '2022年=100'
                and series_hash(current) == pins[key], 'IP identity or observations differ')
        before['source']['rawUnit'] = '2022年=100'
        if name == LATE:
            require(before['transformLabel'] == '由2017=100季调指数计算12个月同比' and
                    current['transformLabel'] == '由2022=100季调指数计算12个月同比', 'IP transform differs')
            before['transformLabel'] = current['transformLabel']
    row = korea(docs)
    require(row['id'] == 'korea_exports' and row['source']['code'] == 'G012203163'
            and row['unit'] == '%' and row['frequency'] == '月' and row['dates'][-1] == '20261130'
            and Decimal(str(row['values'][-1])).quantize(Decimal('.1'), rounding=ROUND_HALF_UP) == Decimal('100.3')
            and series_hash(row) == pins['korea_exports'], 'Korea Customs final vintage differs')
    for item in proof['endpointChanges']:
        key = item['id']
        if key in ('fed_target_lower', 'fed_target_upper'):
            pos = 2 if key == 'fed_target_lower' else 3
            old, new = targets(ref)[pos], targets(docs)[pos]
        else:
            section, chart = (0, 1) if key == 'reserve_rate' else (2, 2)
            old, new = [d[LATE]['modules']['fed']['sections'][section]['charts'][chart]['series'][1]
                        for d in (ref, docs)]
        require(old['id'] == new['id'] == key and old['source']['code'] == new['source']['code'] == item['code']
                and series_hash(new) == pins[key] and old['dates'][-1] == item['old'] < item['new']
                and item['old'][:6] == item['new'][:6] == item['period']
                and set(old['dates']) - set(new['dates']) == {item['old']}
                and [d for d in new['dates'] if d.startswith(item['period'])] == [item['new']]
                and new['values'][new['dates'].index(item['new'])] is not None, 'Monthly policy sample differs')
        if key in ('fed_target_lower', 'fed_target_upper'):
            old['dates'][-1] = item['new']
    return ref


def validate(docs, baseline, root=ROOT):
    require(set(docs) == set(baseline) == DATA_FILES, 'Five files required')
    result = validate_documents(docs, project(docs, baseline, root))
    # Retain corrected CPI assertions on the real batch; only the immutable
    # legacy identity checker uses its original, pre-correction reference.
    legacy = {n: json.loads(raw) for n, raw in v4.snapshot_files(root).items() if n in DATA_FILES}
    approval, _ = load_authorization(root)
    result['cpi'] = entity.validate_current(docs, project(docs, legacy, root), approval, root)
    require(v4.macro_raw_references(docs) == set(sources(root)['archiveHashes']), 'Raw reference set differs')
    return result
