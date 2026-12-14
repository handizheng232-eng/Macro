"""Current equivalents of six frozen parent-identity tests; always read candidate.

Old tests/contract remain byte-exact and run on 3143. This suite exercises the
actual current document, with dynamic dates (no hardcoded 202610 negative).
"""
import copy
import json
from pathlib import Path
import unittest
import cpi_seasonality as legacy
import cpi_medical_v4 as entity

ROOT = Path(__file__).resolve().parents[1]


class CurrentEntityTests(unittest.TestCase):
    def candidate(self):
        data = json.loads((ROOT / 'src/data/usInflationData.json').read_bytes())
        check = entity.validate_dataset if 'medicalServices' in data['dataQuality'] else legacy.validate_dataset
        check(data)  # Every negative has the same passing real-candidate control.
        return data, check

    def test_current_all_heatmap_latest_bindings(self):
        data, check = self.candidate()
        for key in legacy.CONTRACT:
            if key == 'core_cpi_mom': continue
            wrong = copy.deepcopy(data)
            wrong['dataQuality']['cpiSeasonality']['series'][key]['latest'] += 9.1234
            if key == 'cpi_mom': wrong['actual']['releaseStatus']['cpiMom'] += 9.1234
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'CPI row latest observation mismatch'):
                check(wrong)

    def test_current_all_heatmap_original_boundary_bindings(self):
        data, check = self.candidate()
        for key in legacy.CONTRACT:
            if key == 'core_cpi_mom': continue
            for field, meta, date in [('first','sdate','19000131'), ('last','edate','20991231')]:
                wrong = copy.deepcopy(data)
                record = wrong['dataQuality']['cpiSeasonality']['series'][key]
                record[field] = record['metadata'][meta] = date
                with self.subTest(key=key,field=field), self.assertRaisesRegex(ValueError, 'CPI row observation boundary mismatch'):
                    check(wrong)

    def test_current_core_complete_unrounded_observations(self):
        data, check = self.candidate()
        for kind, reason in [('missing','observations required'), ('empty','count/calendar'),
                             ('length','count/calendar'), ('count','count/calendar'), ('reordered','count/calendar'),
                             ('digest','audited source values'), ('value','audited source values'),
                             ('first','boundary'), ('last-day','boundary'), ('future-status','boundary'),
                             ('latest-status','latest observation'), ('unrounded-latest','latest observation')]:
            wrong = copy.deepcopy(data)
            record = wrong['dataQuality']['cpiSeasonality']['series']['core_cpi_mom']
            obs = record['observations']
            if kind == 'missing': del record['observations']
            elif kind == 'empty': obs.update(dates=[],values=[])
            elif kind == 'length': obs['values'].pop()
            elif kind == 'count': record['points'] -= 1
            elif kind == 'reordered': obs['dates'][1],obs['dates'][2] = obs['dates'][2],obs['dates'][1]
            elif kind == 'digest': record['normalizedSeriesSHA256'] = '0'*64
            elif kind == 'value': obs['values'][10] += 1
            elif kind == 'first': record['first'] = record['metadata']['sdate'] = '19000131'
            elif kind in ('last-day','future-status'):
                record['last'] = record['metadata']['edate'] = '20991231'
                if kind == 'future-status': wrong['actual']['releaseStatus'].update(period='209912',cpiMom=None)
            else:
                record['latest'] += 0.00001 if kind == 'unrounded-latest' else 9.9
                wrong['actual']['releaseStatus']['coreCpiMom'] = record['latest']
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, 'CPI core .*' + reason):
                check(wrong)

    def test_current_residual_is_diagnostic_only(self):
        data, check = self.candidate()
        for value in (False,1,'true',None):
            wrong = copy.deepcopy(data)
            residual = next(r for r in wrong['actual']['cpiContributions']['series'] if r['id'] == 'contribution_residual')
            if value is None: del residual['diagnosticOnly']
            else: residual['diagnosticOnly'] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'diagnostic-only'):
                check(wrong)

    def test_current_gate_rejects_headline_latest_and_future_reproductions(self):
        import verify_cpi_correction_publish as old
        from macro_refresh_v4_snapshot import snapshot_files
        docs = {n:json.loads((ROOT / n).read_bytes()) for n in old.DATA_FILES}
        baseline = {n:json.loads(raw) for n,raw in snapshot_files().items() if n in old.DATA_FILES}
        approval,_ = old.load_authorization(ROOT)
        check = entity.validate_current if 'medicalServices' in docs[old.INFLATION]['dataQuality'] else old.validate_current
        check(docs, baseline, approval, ROOT)
        for key,name in [('cpi_mom','cpiMom'), ('core_cpi_mom','coreCpiMom')]:
            for kind in ('latest','future'):
                wrong = copy.deepcopy(docs)
                record = wrong[old.INFLATION]['dataQuality']['cpiSeasonality']['series'][key]
                status = wrong[old.INFLATION]['actual']['releaseStatus']
                if kind == 'latest': record['latest'] = status[name] = record['latest'] + 9.9
                else:
                    record['last'] = record['metadata']['edate'] = '20991231'
                    status.update(period='209912',missingYoyReason='not-available-for-period')
                reason = ('CPI row ' if key == 'cpi_mom' else 'CPI core ') + ('latest observation' if kind == 'latest' else 'observation boundary')
                with self.subTest(key=key,kind=kind), self.assertRaisesRegex(ValueError, reason):
                    check(wrong, baseline, approval, ROOT)

    def test_current_mixed_sources_values_vintage_and_status_fail(self):
        data, check = self.candidate()
        for kind, reason in [('code','adjustment identity'), ('name','identity mismatch'), ('value','audited source values'),
                             ('yoy','YoY status'), ('vintage','base batch vintage'), ('status','latest available')]:
            wrong = copy.deepcopy(data)
            if kind == 'code': wrong['actual']['cpiHeatmap']['history']['rows'][0]['source']['momCode'] = 'G002600387'
            elif kind == 'name': wrong['dataQuality']['cpiSeasonality']['series']['cpi_mom']['metadata']['name'] = 'wrong'
            elif kind == 'value':
                row = wrong['actual']['cpiHeatmap']['history']['rows'][0]
                row['mom'][0] = (row['mom'][0] or 0) + 1
            elif kind == 'yoy': wrong['actual']['releaseStatus']['cpiYoy'] = 999
            elif kind == 'vintage': wrong['generatedAt'] = '2000-01-01T00:00:00+00:00'
            else: wrong['actual']['releaseStatus']['period'] = '190001'
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, reason):
                check(wrong)

    def test_current_classifications_and_two_nsa_entity_exceptions(self):
        data, check = self.candidate()
        audit = data['dataQuality']['cpiSeasonality']
        self.assertEqual(audit['classificationCounts'], {'total':24,'SA':22,'NSA':2})
        self.assertEqual(audit['heatmapCounts'], {'total':23,'SA':21,'NSA':2})
        for key in legacy.CONTRACT:
            for field,value in [('seasonalAdjustment','unsupported'), ('classification','unregistered')]:
                wrong = copy.deepcopy(data); wrong['dataQuality']['cpiSeasonality']['series'][key][field] = value
                with self.subTest(key=key,field=field), self.assertRaisesRegex(ValueError, 'classification mismatch'):
                    check(wrong)
        for key in legacy.NSA_EXCEPTIONS:
            row = next(r for r in data['actual']['cpiHeatmap']['history']['rows'] if r['id'] == key.replace('_mom','_yoy'))
            self.assertEqual(row['source']['mom'], legacy.source_metadata(key))

    def test_current_shelter_and_oer_weights_keep_baseline_identity_and_date(self):
        from macro_refresh_v4_snapshot import snapshot_files
        data,_ = self.candidate()
        baseline = json.loads(snapshot_files()['src/data/usInflationData.json'])
        for key in ('cpi_housing_yoy', 'oer_yoy'):
            current = next(r for r in data['actual']['cpiHeatmap']['history']['rows'] if r['id'] == key)
            old = next(r for r in baseline['actual']['cpiHeatmap']['history']['rows'] if r['id'] == key)
            self.assertEqual((current['weight'],current['weightDate']), (old['weight'],old['weightDate']))


if __name__ == '__main__':
    unittest.main()
