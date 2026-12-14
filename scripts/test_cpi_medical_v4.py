"""Medical v4 unit fixtures are synthetic, never source-review authorization."""
import copy
import importlib.util
import unittest


class MedicalContractTests(unittest.TestCase):
    def test_isolated_contract_and_builder_replace_only_three_series(self):
        self.assertIsNotNone(importlib.util.find_spec('cpi_medical_v4'), 'Missing versioned medical contract')
        import cpi_medical_v4 as m
        import cpi_seasonality as old
        import refresh_ifind_us_inflation as legacy
        original = copy.deepcopy(old.CONTRACT)
        builder = m.builder()
        self.assertEqual(builder.SERIES_SPEC['medical_services_mom'][0], 'G005464084')
        self.assertEqual(builder.SERIES_SPEC['medical_services_yoy'][0], 'G005419364')
        self.assertEqual(builder.SERIES_SPEC['weight_medical_services'][0], 'G019184786')
        self.assertEqual({k for k in legacy.SERIES_SPEC if legacy.SERIES_SPEC[k] != builder.SERIES_SPEC[k]},
                         {'medical_services_mom', 'medical_services_yoy', 'cpi_housing_yoy'})
        self.assertEqual(len(builder.SERIES_SPEC), len(legacy.SERIES_SPEC))
        self.assertEqual(old.CONTRACT, original)
        self.assertEqual({k for k in old.CONTRACT if old.CONTRACT[k] != m.CONTRACT[k]}, {'medical_services_mom'})
        for key in old.CONTRACT:
            self.assertEqual(m.seasonality().adjustment_for(key), old.adjustment_for(key))
        self.assertEqual(m.CONTRACT['medical_services_mom']['name'], '美国:CPI:医疗服务:医疗服务:季调:当月环比')

    def test_shelter_yoy_is_corrected_without_touching_shelter_mom_or_weight(self):
        import cpi_medical_v4 as m
        import refresh_ifind_us_inflation as legacy
        current = m.builder()
        self.assertEqual(current.SERIES_SPEC['cpi_housing_yoy'][0], 'G005419358', 'Housing parent is not Shelter')
        self.assertEqual(current.SERIES_SPEC['cpi_housing_mom'], legacy.SERIES_SPEC['cpi_housing_mom'])
        self.assertEqual(current.SERIES_SPEC['weight_shelter'], legacy.SERIES_SPEC['weight_shelter'])
        self.assertEqual(m.IDENTITIES['cpi_housing_yoy']['name'], '美国:CPI:房屋:住所:当月同比')

    def raw_fixture(self):
        # Synthetic values test mechanics only; never actual approval/evidence.
        import cpi_medical_v4 as m
        from test_pce_distribution import synthetic_ifind
        raw = synthetic_ifind()
        envelope = {'schemaVersion': m.VERSION, 'metadata': {}, 'retrievedAt': {}}
        for key, identity in m.IDENTITIES.items():
            table = raw[key]['data']['tables'][0]
            table.update(displayid=identity['code'], id=identity['code'][1:].lstrip('0'))
            metadata = {'displayid': identity['code'], **{k:v for k,v in identity.items() if k != 'code'},
                        'sdate': min(table['time']), 'edate': max(table['time'])}
            envelope['metadata'][key] = metadata
            envelope['retrievedAt'][key] = raw['__batchGeneratedAt']
            if key == m.MOM:
                raw['__cpiSeasonality']['metadata'][key] = copy.deepcopy(metadata)
                raw['__cpiSeasonality']['retrievedAt'][key] = envelope['retrievedAt'][key]
        raw['__medicalServices'] = envelope
        return raw

    def test_current_builder_retains_complete_medical_sources(self):
        import cpi_medical_v4 as m
        self.assertTrue(hasattr(m, 'build_dataset'), 'Missing audited medical builder')
        raw = self.raw_fixture(); original = copy.deepcopy(raw)
        data = m.build_dataset(raw, raw['__batchGeneratedAt'], 'unit-fixture-only.json')
        m.validate_dataset(data)
        audit = data['dataQuality']['medicalServices']
        self.assertEqual(audit['schemaVersion'], m.VERSION)
        for key, identity in m.IDENTITIES.items():
            dates, values = m.builder().fetch_response_series(raw[key], identity['code'])
            self.assertEqual(audit['series'][key]['observations'], {'dates': dates, 'values': values})
            self.assertEqual(audit['series'][key]['metadata'], raw['__medicalServices']['metadata'][key])
        self.assertEqual(raw, original)
        rows = data['actual']['cpiHeatmap']['history']['rows']
        row = next(r for r in rows if r['id'] == m.YOY)
        self.assertEqual(row['source']['code'], m.IDENTITIES[m.YOY]['code'])
        self.assertEqual(row['source']['weight']['code'], m.IDENTITIES[m.WEIGHT]['code'])
        for key in m.IDENTITIES:
            for field, value in [('displayid','G002600370'), ('name','Medical care'), ('unit','index'),
                                  ('frequency','季'), ('datasource','other')]:
                wrong = copy.deepcopy(raw); wrong['__medicalServices']['metadata'][key][field] = value
                with self.subTest(key=key,field=field), self.assertRaisesRegex(ValueError, 'medical identity'):
                    m.build_dataset(wrong, raw['__batchGeneratedAt'], 'unit-fixture-only.json')

    def current_fixture(self):
        import json
        import cpi_medical_v4 as m
        import verify_cpi_correction_publish as old_gate
        from macro_refresh_v4_snapshot import snapshot_files
        baseline = {name: json.loads(raw) for name, raw in snapshot_files().items() if name in old_gate.DATA_FILES}
        documents = copy.deepcopy(baseline)
        data = documents[old_gate.INFLATION]
        raw = self.raw_fixture()
        # Use an intentionally sparse full service history: old parent observations
        # must NOT be pasted into the corrected source's absent months.
        for key in m.IDENTITIES:
            table = raw[key]['data']['tables'][0]
            table['time'] = ['20260128', '20261028']
            table['value'] = [1.23456789, 2.5]
            if key == m.SHELTER:
                chart = next(s for s in data['actual']['coreSplit']['series'] if s['id'] == m.SHELTER)
                table['time'], table['value'] = chart['dates'], chart['values']
            raw['__medicalServices']['metadata'][key].update(sdate='20260128', edate='20261028')
            raw['__medicalServices']['metadata'][key].update(sdate=table['time'][0], edate=table['time'][-1])
        raw['__cpiSeasonality']['metadata'][m.MOM] = copy.deepcopy(raw['__medicalServices']['metadata'][m.MOM])
        corrected = m.build_dataset(raw, raw['__batchGeneratedAt'], 'unit-fixture-only.json')
        data['dataQuality']['medicalServices'] = corrected['dataQuality']['medicalServices']
        data['dataQuality']['medicalServices']['baseGeneratedAt'] = data['generatedAt']
        record = corrected['dataQuality']['cpiSeasonality']['series'][m.MOM]
        data['dataQuality']['cpiSeasonality']['series'][m.MOM] = record
        audit = data['dataQuality']['cpiSeasonality']
        from datetime import datetime
        audit['checkedAt'] = max((r['retrievedAt'] for r in audit['series'].values()), key=datetime.fromisoformat)
        table = data['actual']['cpiHeatmap']
        for rows, periods, recent in ((table['rows'], table['periods'], True),
                                     (table['history']['rows'], table['history']['periods'], False)):
            row = next(r for r in rows if r['id'] == m.YOY)
            corrected_row = next(r for r in corrected['actual']['cpiHeatmap']['rows'] if r['id'] == m.YOY)
            row['source'] = copy.deepcopy(corrected_row['source'])
            row['weight'] = 2.5
            if not recent: row['weightDate'] = '20261028'
            for field in ('mom', 'yoy'):
                row[field] = [1.23 if p == '202601' else 2.5 if p == '202610' else None for p in periods]
            shelter = next(r for r in rows if r['id'] == m.SHELTER)
            shelter['source'].update(code=m.IDENTITIES[m.SHELTER]['code'], yoyCode=m.IDENTITIES[m.SHELTER]['code'], yoy=m.source(m.SHELTER))
        next(s for s in data['actual']['coreSplit']['series'] if s['id'] == m.SHELTER)['source']['code'] = m.IDENTITIES[m.SHELTER]['code']
        next(s for s in data['actual']['cycleStructure']['rows'] if s['id'] == m.SHELTER)['code'] = m.IDENTITIES[m.SHELTER]['code']
        next(s for s in data['actual']['cpiDetail']['rows'] if s['id'] == m.SHELTER)['source']['code'] = m.IDENTITIES[m.SHELTER]['code']
        return documents, baseline

    def test_medical_projection_is_narrow_immutable_and_runs_full_old_gate(self):
        import cpi_medical_v4 as m
        self.assertTrue(hasattr(m, 'validate_current'), 'Missing versioned current validator')
        import verify_cpi_correction_publish as old
        docs, baseline = self.current_fixture()
        approval, _ = old.load_authorization()
        original, previous = copy.deepcopy(docs), copy.deepcopy(baseline)
        report = m.validate_current(docs, baseline, approval)
        self.assertGreater(report['datedSeries'], 0)
        self.assertEqual(report['independentMomSources'], {'total':24, 'SA':22, 'NSA':2})
        self.assertEqual(docs, original); self.assertEqual(baseline, previous)
        for kind, reason in [('other-null','previous historical table observations became missing'),
                             ('other-identity','canonical source identity'),
                             ('medical-label','medical row structure'),
                             ('core','CPI core'), ('pce','PCE')]:
            wrong = copy.deepcopy(docs); data = wrong[old.INFLATION]
            if kind == 'other-null':
                # YoY not covered by CPI SA digest; old full-history gate must still reject.
                row = data['actual']['cpiHeatmap']['history']['rows'][1]
                index = next(i for i,v in enumerate(row['yoy']) if i > 12 and v is not None)
                row['yoy'][index] = None
            elif kind == 'other-identity': data['actual']['cpiHeatmap']['history']['rows'][1]['source']['mom']['name'] = 'wrong'
            elif kind == 'medical-label': next(r for r in data['actual']['cpiHeatmap']['history']['rows'] if r['id'] == m.YOY)['label'] = 'wrong'
            elif kind == 'core': data['dataQuality']['cpiSeasonality']['series']['core_cpi_mom']['observations']['values'][0] += 1
            else: data['actual']['pceDistribution']['buckets'][0]['values'][0] += 1
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, reason):
                m.validate_current(wrong, baseline, approval)

    def test_builder_shared_source_objects_do_not_break_projection(self):
        import cpi_medical_v4 as m
        import verify_cpi_correction_publish as old
        docs, baseline = self.current_fixture()
        table = docs[old.INFLATION]['actual']['cpiHeatmap']
        recent = next(r for r in table['rows'] if r['id'] == m.SHELTER)
        history = next(r for r in table['history']['rows'] if r['id'] == m.SHELTER)
        history['source'] = recent['source']
        approval,_ = old.load_authorization()
        original = copy.deepcopy(docs)
        self.assertGreater(m.validate_current(docs, baseline, approval)['datedSeries'], 0)
        self.assertEqual(docs, original)

    def test_medical_source_projection_does_not_hide_extra_identity_fields(self):
        import cpi_medical_v4 as m
        docs,_ = self.current_fixture(); doc = docs['src/data/usInflationData.json']
        m.validate_dataset(doc)
        for key in (m.YOY, m.SHELTER):
            wrong = copy.deepcopy(doc)
            for rows in (wrong['actual']['cpiHeatmap']['rows'], wrong['actual']['cpiHeatmap']['history']['rows']):
                next(r for r in rows if r['id'] == key)['source']['unapprovedEntity'] = 'Medical care parent'
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'row source schema'):
                m.validate_dataset(wrong)

    def test_source_approval_defaults_closed_and_binds_complete_candidate(self):
        import cpi_medical_v4 as m
        self.assertTrue(hasattr(m, 'approval_template'), 'Missing independent source approval')
        from pathlib import Path
        import tempfile, json
        docs, _ = self.current_fixture()
        document = docs['src/data/usInflationData.json']
        proposal = m.approval_template(document)
        self.assertIs(proposal['correctionAuthorized'], False)
        self.assertIs(proposal['sourceReviewComplete'], False)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in m.REVIEWED_FILES:
                path = root / name; path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((m.ROOT / name).read_bytes())
            path = root / m.AUTHORIZATION; path.parent.mkdir(parents=True, exist_ok=True)
            def save(approval):
                raw = m.canonical(approval); path.write_bytes(raw)
                import hashlib
                return hashlib.sha256(raw).hexdigest()
            pin = save(proposal)
            with self.assertRaisesRegex(ValueError, 'review incomplete'):
                m.load_approval(document, root, pin)
            # UNIT TEST ONLY: these tokens are not actual authorization/evidence.
            proposal.update(correctionAuthorized=True, sourceReviewComplete=True)
            proposal['evidence'] = {k:'a'*64 for k in m.SOURCE_EVIDENCE}
            pin = save(proposal)
            self.assertEqual(m.load_approval(document, root, pin), proposal)
            with self.assertRaisesRegex(ValueError, 'approval pin'):
                m.load_approval(document, root, None)
            changed = copy.deepcopy(document)
            changed['dataQuality']['medicalServices']['series'][m.YOY]['observations']['values'][0] += 0.00001
            with self.assertRaisesRegex(ValueError, 'candidate binding'):
                m.load_approval(changed, root, pin)
            changed = copy.deepcopy(proposal); changed['sourcePins']['scripts/unapproved.py'] = '0'*64
            with self.assertRaisesRegex(ValueError, 'reviewed source coverage'):
                m.load_approval(document, root, save(changed))


if __name__ == '__main__':
    unittest.main()
