"""Versioned Medical care services identity; original CPI contract stays immutable."""
import copy
import importlib.util
from pathlib import Path
import cpi_seasonality as legacy

ROOT = Path(__file__).resolve().parents[1]
VERSION = 'cpi-medical-services-04'
MOM = 'medical_services_mom'
YOY = 'medical_services_yoy'
WEIGHT = 'weight_medical_services'
SHELTER = 'cpi_housing_yoy'
REPLACED = (MOM, YOY, SHELTER)
IDENTITIES = {
    MOM: {'code': 'G005464084', 'name': '美国:CPI:医疗服务:医疗服务:季调:当月环比',
          'unit': '%', 'frequency': '月', 'datasource': '美国劳工局'},
    YOY: {'code': 'G005419364', 'name': '美国:CPI:医疗服务:医疗服务:当月同比',
          'unit': '%', 'frequency': '月', 'datasource': '美国劳工局'},
    WEIGHT: {'code': 'G019184786', 'name': '美国:CPI权重:医疗服务:医疗服务:当月值',
             'unit': '%', 'frequency': '月', 'datasource': '美国劳工局'},
    SHELTER: {'code': 'G005419358', 'name': '美国:CPI:房屋:住所:当月同比',
             'unit': '%', 'frequency': '月', 'datasource': '美国劳工局'},
}
CONTRACT = copy.deepcopy(legacy.CONTRACT)
CONTRACT[MOM] = copy.deepcopy(IDENTITIES[MOM])


def isolated(name):
    spec = importlib.util.spec_from_file_location('_medical_v4_' + name, ROOT / 'scripts' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def seasonality():
    module = isolated('cpi_seasonality')
    module.CONTRACT_DOCUMENT = copy.deepcopy(module.CONTRACT_DOCUMENT)
    module.CONTRACT_DOCUMENT['series'] = copy.deepcopy(CONTRACT)
    module.CONTRACT = module.CONTRACT_DOCUMENT['series']
    return module


def builder():
    module = isolated('refresh_ifind_us_inflation')
    sa = seasonality()
    module.CPI_SA_CONTRACT = sa.CONTRACT
    module.validate_cpi_metadata = sa.validate_metadata
    module.build_cpi_audit = sa.build_audit
    module.validate_cpi_dataset = sa.validate_dataset
    module.cpi_sa_source = sa.source_metadata
    for key in REPLACED:
        module.SERIES_SPEC[key] = (IDENTITIES[key]['code'], *module.SERIES_SPEC[key][1:])
    return module


import hashlib
import json
import math
import re
from datetime import datetime
from verify_comments_publish import require


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def validate_metadata(key, metadata):
    actual = {'code': metadata.get('displayid'), **{k: metadata.get(k) for k in ('name', 'unit', 'frequency', 'datasource')}}
    require(actual == IDENTITIES[key], 'medical identity differs: ' + key)


def source(key):
    identity = IDENTITIES[key]
    return {'code': identity['code'], 'name': identity['name'], 'unit': identity['unit'],
            'rawUnit': identity['unit'], 'frequency': identity['frequency'],
            'institution': identity['datasource'], 'provider': 'iFinD EDB',
            'seasonalAdjustment': 'SA' if key == MOM else 'NSA',
            'entityAlias': 'Shelter' if key == SHELTER else 'Medical care services'}


def build_dataset(raw, generated_at, raw_snapshot):
    module = builder()
    require(raw.get('__batchGeneratedAt') == generated_at, 'medical batch vintage differs')
    require(datetime.fromisoformat(generated_at).tzinfo is not None, 'medical batch timezone required')
    envelope = raw.get('__medicalServices', {})
    require(envelope.get('schemaVersion') == VERSION, 'medical acquisition version required')
    require(set(envelope.get('metadata', {})) == set(envelope.get('retrievedAt', {})) == set(IDENTITIES),
            'medical acquisition coverage differs')
    records = {}
    for key, identity in IDENTITIES.items():
        metadata = envelope['metadata'][key]
        validate_metadata(key, metadata)
        dates, values = module.fetch_response_series(raw[key], identity['code'])
        records[key] = {'metadata': copy.deepcopy(metadata), 'retrievedAt': envelope['retrievedAt'][key],
                        'observations': {'dates': dates, 'values': values},
                        'rawPayloadSHA256': digest(raw[key])}
    require(envelope['metadata'][MOM] == raw['__cpiSeasonality']['metadata'][MOM] and
            envelope['retrievedAt'][MOM] == raw['__cpiSeasonality']['retrievedAt'][MOM],
            'medical and CPI acquisition envelopes differ')
    document = module.build_dataset(raw, generated_at, raw_snapshot)
    document['dataQuality']['medicalServices'] = {'schemaVersion': VERSION, 'entityAlias': 'Medical care services',
        'baseGeneratedAt': generated_at, 'series': records,
        'historyPolicy': 'Single corrected service sources for complete available histories; preserve gaps; no parent splicing; no FRED-vintage equality claim.'}
    table = document['actual']['cpiHeatmap']
    for rows in (table['rows'], table['history']['rows']):
        row = next(r for r in rows if r['id'] == YOY)
        row['source']['yoy'] = source(YOY)
        row['source']['weight'] = source(WEIGHT)
        shelter = next(r for r in rows if r['id'] == SHELTER)
        shelter['source']['yoy'] = source(SHELTER)
    validate_dataset(document)
    return document


def validate_dataset(document):
    seasonality().validate_dataset(document)
    audit = document['dataQuality'].get('medicalServices', {})
    require(audit.get('schemaVersion') == VERSION and audit.get('entityAlias') == 'Medical care services',
            'medical audit version/entity differs')
    require(audit.get('baseGeneratedAt') == document['generatedAt'], 'medical batch vintage differs')
    require(set(audit.get('series', {})) == set(IDENTITIES), 'medical audit coverage differs')
    observations = {}
    for key, record in audit['series'].items():
        metadata = record['metadata']; validate_metadata(key, metadata)
        require(datetime.fromisoformat(record['retrievedAt']).tzinfo is not None, 'medical acquisition timezone required')
        require(isinstance(record.get('rawPayloadSHA256'), str) and re.fullmatch('[0-9a-f]{64}', record['rawPayloadSHA256']),
                'medical raw payload binding invalid')
        pairs = record['observations']; dates, values = pairs['dates'], pairs['values']
        require(len(dates) == len(values) > 0 and dates == sorted(set(dates)) and
                len(set(d[:6] for d in dates)) == len(dates), 'medical observation calendar differs')
        require(all(re.fullmatch('[0-9]{8}', d) and datetime.strptime(d, '%Y%m%d') for d in dates),
                'medical observation date invalid')
        require(all(type(v) in (int, float) and math.isfinite(v) for v in values), 'medical observation value invalid')
        require((dates[0], dates[-1]) == (metadata['sdate'], metadata['edate']), 'medical source boundaries differ')
        observations[key] = dict(zip((d[:6] for d in dates), values))
    cpi = document['dataQuality']['cpiSeasonality']['series'][MOM]
    record = audit['series'][MOM]
    dates, values = record['observations']['dates'], record['observations']['values']
    require(cpi['metadata'] == record['metadata'] and cpi['retrievedAt'] == record['retrievedAt'] and
            cpi['normalizedSeriesSHA256'] == legacy.series_digest(dates, values) and cpi['points'] == len(dates) and
            (cpi['first'], cpi['last'], cpi['latest']) == (dates[0], dates[-1], values[-1]),
            'medical CPI audit differs')
    table = document['actual']['cpiHeatmap']; weight = audit['series'][WEIGHT]['observations']
    for recent, rows, periods in ((True, table['rows'], table['periods']),
                                  (False, table['history']['rows'], table['history']['periods'])):
        row = next(r for r in rows if r['id'] == YOY)
        for repaired in (YOY, SHELTER):
            item = next(r for r in rows if r['id'] == repaired)
            mom_key = MOM if repaired == YOY else 'cpi_housing_mom'
            sa = seasonality()
            expected_source = {'provider': 'iFinD EDB', 'code': IDENTITIES[repaired]['code'],
                'yoyCode': IDENTITIES[repaired]['code'], 'momCode': sa.CONTRACT[mom_key]['code'],
                'momName': sa.CONTRACT[mom_key]['name'], 'momAdjustment': 'SA',
                'mom': sa.source_metadata(mom_key), 'yoy': source(repaired)}
            if repaired == YOY: expected_source['weight'] = source(WEIGHT)
            require(item['source'] == expected_source, 'repaired row source schema differs: ' + repaired)
        require(row['source']['code'] == row['source']['yoyCode'] == IDENTITIES[YOY]['code'] and
                row['source'].get('yoy') == source(YOY) and row['source'].get('weight') == source(WEIGHT),
                'medical row entity binding differs')
        for field, key in (('mom', MOM), ('yoy', YOY)):
            mapping = observations[key]
            require(row[field] == [round(mapping[p], 2) if p in mapping else None for p in periods],
                    'medical complete source projection differs: ' + field)
            if not recent:
                require(set(mapping) <= set(periods), 'medical available history removed: ' + field)
        require(row['weight'] == round(weight['values'][-1], 2) and
                (recent or row['weightDate'] == weight['dates'][-1]), 'medical weight observation differs')
        shelter = next(r for r in rows if r['id'] == SHELTER)
        mapping = observations[SHELTER]
        require(shelter['source']['code'] == shelter['source']['yoyCode'] == IDENTITIES[SHELTER]['code'] and
                shelter['source'].get('yoy') == source(SHELTER), 'shelter identity differs')
        require(shelter['yoy'] == [round(mapping[p], 2) if p in mapping else None for p in periods] and
                (recent or set(mapping) <= set(periods)), 'shelter complete source projection differs')
    validate_shelter_views(document)
    return {'status': 'PASS_MEDICAL_SERVICES_04', 'observations': {k: len(v) for k,v in observations.items()}}


def validate_shelter_views(document):
    module = builder()
    actual = document['actual']
    observations = document['dataQuality']['medicalServices']['series'][SHELTER]['observations']
    chart = next(s for s in actual['coreSplit']['series'] if s['id'] == SHELTER)
    expected = module.build_chart({SHELTER: (observations['dates'], observations['values'])}, [SHELTER])[0]
    expected['label'] = module.CORE_SPLIT_LABELS[SHELTER]
    require(chart == expected, 'shelter complete chart differs')
    # Recompute every derived Shelter cycle statistic using public wage data.
    parsed = {s['id']: (s['dates'], s['values']) for s in actual['coreSplit']['series'] + actual['wageAnchor']['series']}
    cycle = next((r for r in module.cycle_structure_stats(parsed) if r['id'] == SHELTER), None)
    require(next((r for r in actual['cycleStructure']['rows'] if r['id'] == SHELTER), None) == cycle,
            'shelter cycle statistics differ')
    table = actual['cpiHeatmap']; history = table['history']
    mom_row = next(r for r in history['rows'] if r['id'] == SHELTER)
    mom = [(p + '01', v) for p,v in reversed(list(zip(history['periods'], mom_row['mom']))) if v is not None]
    # Exact latest MoM day is retained by the original audit.
    record = document['dataQuality']['cpiSeasonality']['series']['cpi_housing_mom']
    if mom: mom[-1] = (record['last'], record['latest'])
    module.DETAIL_ROWS = [r for r in module.DETAIL_ROWS if r[1] == SHELTER]
    parsed[SHELTER] = (observations['dates'], observations['values'])
    parsed['cpi_housing_mom'] = ([d for d,v in mom], [v for d,v in mom])
    require(next(r for r in actual['cpiDetail']['rows'] if r['id'] == SHELTER) == module.build_detail_rows(parsed)[0],
            'shelter detail projection differs')


def legacy_projection(documents, baseline):
    """Only the already independently checked medical row/audit is substituted.

    This validation-only copy is never written/published. Old parent history is
    retained solely to exercise the immutable predecessor, not spliced into the
    corrected service observations. All unrelated rows, dates and values survive.
    """
    from verify_cpi_correction_publish import INFLATION
    result = copy.deepcopy(documents)
    doc, old = result[INFLATION], baseline[INFLATION]
    table, previous = doc['actual']['cpiHeatmap'], old['actual']['cpiHeatmap']
    prior = next(r for r in previous['history']['rows'] if r['id'] == YOY)
    for recent, rows, periods in ((True, table['rows'], table['periods']),
                                  (False, table['history']['rows'], table['history']['periods'])):
        row = next(r for r in rows if r['id'] == YOY)
        allowed = {'source', 'mom', 'yoy', 'weight', 'weightDate'}
        expected = next(r for r in (previous['rows'] if recent else previous['history']['rows']) if r['id'] == YOY)
        require({k:v for k,v in row.items() if k not in allowed} ==
                {k:v for k,v in expected.items() if k not in allowed}, 'medical row structure differs')
        row['source'] = copy.deepcopy(expected['source'])
        for field in ('mom', 'yoy'):
            values = dict(zip(previous['history']['periods'], prior[field]))
            row[field] = [values.get(p) for p in periods]
        shelter = next(r for r in rows if r['id'] == SHELTER)
        old_shelter = next(r for r in (previous['rows'] if recent else previous['history']['rows']) if r['id'] == SHELTER)
        # Leave Shelter MoM, weight and all structural fields under original checks.
        shelter['source'] = copy.deepcopy(shelter['source'])
        shelter['source']['code'] = old_shelter['source']['code']
        shelter['source']['yoyCode'] = old_shelter['source']['yoyCode']
        del shelter['source']['yoy']
        full = next(r for r in previous['history']['rows'] if r['id'] == SHELTER)
        mapping = dict(zip(previous['history']['periods'], full['yoy']))
        shelter['yoy'] = [mapping.get(p) for p in periods]
    series = next(r for r in doc['actual']['coreSplit']['series'] if r['id'] == SHELTER)
    old_series = next(r for r in old['actual']['coreSplit']['series'] if r['id'] == SHELTER)
    series.clear(); series.update(copy.deepcopy(old_series))
    for field in ('cycleStructure', 'cpiDetail'):
        row = next(r for r in doc['actual'][field]['rows'] if r['id'] == SHELTER)
        old_row = next(r for r in old['actual'][field]['rows'] if r['id'] == SHELTER)
        if field == 'cycleStructure': row['code'] = old_row['code']
        else: row['source']['code'] = old_row['source']['code']
    audit = doc['dataQuality']['cpiSeasonality']
    audit['series'][MOM] = copy.deepcopy(old['dataQuality']['cpiSeasonality']['series'][MOM])
    audit['checkedAt'] = max((r['retrievedAt'] for r in audit['series'].values()), key=datetime.fromisoformat)
    del doc['dataQuality']['medicalServices']
    return result


def validate_current(documents, baseline, old_approval, root=ROOT):
    from verify_cpi_correction_publish import INFLATION, validate_current as original
    medical = validate_dataset(documents[INFLATION])
    projected = legacy_projection(documents, baseline)
    result = original(projected, baseline, old_approval, root)
    result['medicalServices'] = medical
    result['baselineProjections'] = [{'version': VERSION, 'row': YOY,
        'fields': ['source', 'mom', 'yoy'], 'audit': MOM,
        'reason': 'validation-only parent identity/history; corrected service source validated independently in full'},
        {'version': VERSION, 'row': SHELTER, 'fields': ['yoy', 'yoySource', 'coreSplitSeries'],
         'reason': 'Housing parent replaced by complete Shelter source; unchanged Shelter MoM/weights stay under old checks'}]
    return result


AUTHORIZATION = 'release/cpi-entity-authorization-04.json'
SOURCE_EVIDENCE = {'officialComparison', 'fullHistory', 'independentSourceReview'}
REVIEWED_FILES = {'scripts/cpi_medical_v4.py', 'scripts/test_cpi_medical_v4.py',
                  'scripts/test_cpi_entity_current_v4.py',
                  'scripts/test_cpi_entity_current_archive.py',
                  'scripts/macro_refresh_v4_snapshot.py', 'scripts/test_macro_refresh_v4_snapshot.py',
                  'scripts/test_verify_macro_refresh_v4_publish.py'}


def approval_template(document, root=ROOT):
    """Return an unsigned proposal only. Parent independently audits original bytes."""
    from macro_refresh_v4_snapshot import BASE_COMMIT
    validate_dataset(document)
    return {'schemaVersion': 'cpi-entity-authorization-04', 'baselineCommit': BASE_COMMIT,
            'correctionAuthorized': False, 'sourceReviewComplete': False,
            'historicalResearchAuthorizationExpanded': False,
            'identities': copy.deepcopy(IDENTITIES), 'replacedRoles': list(REPLACED),
            'candidateInflationSHA256': digest(document),
            'completeSourceAuditSHA256': digest(document['dataQuality']['medicalServices']),
            'sourcePins': {n: hashlib.sha256((Path(root) / n).read_bytes()).hexdigest() for n in sorted(REVIEWED_FILES)},
            'evidence': {}}


def load_approval(document, root, expected_pin):
    from macro_refresh_v4_snapshot import BASE_COMMIT
    require(isinstance(expected_pin, str) and re.fullmatch('[0-9a-f]{64}', expected_pin),
            'Independent entity approval pin absent')
    raw = (Path(root) / AUTHORIZATION).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected_pin, 'Independent entity approval pin differs')
    approval = json.loads(raw)
    require(approval.get('correctionAuthorized') is True and approval.get('sourceReviewComplete') is True,
            'Entity source review incomplete')
    require(approval.get('schemaVersion') == 'cpi-entity-authorization-04' and approval.get('baselineCommit') == BASE_COMMIT
            and approval.get('historicalResearchAuthorizationExpanded') is False, 'Entity source approval scope differs')
    require(approval.get('identities') == IDENTITIES and approval.get('replacedRoles') == list(REPLACED),
            'Entity source approval identities differ')
    require(approval.get('candidateInflationSHA256') == digest(document) and
            approval.get('completeSourceAuditSHA256') == digest(document['dataQuality']['medicalServices']),
            'Entity source approval candidate binding differs')
    require(set(approval.get('sourcePins', {})) == REVIEWED_FILES, 'Entity reviewed source coverage differs')
    for name, pin in approval['sourcePins'].items():
        require(hashlib.sha256((Path(root) / name).read_bytes()).hexdigest() == pin, 'Entity reviewed source pin differs: ' + name)
    evidence = approval.get('evidence', {})
    require(set(evidence) == SOURCE_EVIDENCE and all(isinstance(v, str) and re.fullmatch('[0-9a-f]{64}', v) for v in evidence.values()),
            'Entity original-source evidence incomplete')
    return approval
