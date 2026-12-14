"""Full current raw replay: mandatory in test:data, not public-only CI.

The raw archives remain ignored/private. All five unchanged replay semantics
run in the complete local suite; public v4 tests verify this coverage partition.
"""
import json
from pathlib import Path
import unittest
import cpi_medical_v4 as entity

ROOT = Path(__file__).resolve().parents[1]


class CurrentArchiveReplayTests(__import__('test_heatmap_history').ArchivedReplayTests):
    """Five old archive semantics on actual current inputs, not the 3143 copy.

    The three unchanged employment/wage tests are inherited verbatim, including
    their one-industry missing-month mutation and Decimal consecutive deltas.
    CPI uses the versioned builder; whole-document equality is strengthened to
    include every history cell and the complete independently fetched PCE data.
    """
    @classmethod
    def setUpClass(cls):
        from macro_refresh_v4_snapshot import macro_raw_references, macro_raw_path
        from verify_cpi_correction_publish import DATA_FILES
        from scripts import refresh_ifind_us_employment as employment
        documents = {n:json.loads((ROOT/n).read_bytes()) for n in DATA_FILES}
        references = macro_raw_references(documents)
        originals = {name:documents['src/data/'+name+'.json'] for name in ('usInflationData','usEmploymentData')}
        def load(ref):
            if ref not in references: raise ValueError('Unreferenced current macro raw')
            return json.loads(macro_raw_path(ROOT,ref).read_bytes())
        inflation = originals['usInflationData']; jobs = originals['usEmploymentData']
        if 'medicalServices' not in inflation.get('dataQuality',{}):
            raise ValueError('CURRENT archive replay requires corrected entity candidate')
        raw = load(inflation['rawSnapshots']['ifind'])
        if '__pceDistribution' not in raw:
            raise ValueError('CURRENT archive replay requires original PCE bundle')
        cls.originals = originals
        cls.current_inflation_raw = raw
        refs = jobs['rawSnapshots']
        cls.rebuilt = {
            'usInflationData':entity.build_dataset(raw,inflation['generatedAt'],inflation['rawSnapshots']['ifind']),
            'usEmploymentData':employment.build_dataset(load(refs['ifind']),jobs['generatedAt'],refs['ifind'],
                load(refs['blsSectorWages']),refs['blsSectorWages'],load(refs['blsSectorEmployment']),refs['blsSectorEmployment'])}

    def test_all_cpi_history_cells_and_weight_dates_equal_original_payload(self):
        builder = entity.builder()
        parsed = {key:builder.fetch_response_series(self.current_inflation_raw[key],spec[0])
                  for key,spec in builder.SERIES_SPEC.items()}
        history = self.rebuilt['usInflationData']['actual']['cpiHeatmap']['history']
        self.assertEqual(len(history['rows']),len(builder.HEATMAP_ROWS))
        for row,(_,_,yoy,mom,weight,_) in zip(history['rows'],builder.HEATMAP_ROWS):
            self.assertEqual(row['id'],yoy)
            for field,key in (('yoy',yoy),('mom',mom)):
                values = {d[:6]:v for d,v in zip(*parsed[key])}
                self.assertEqual(row[field],[round(values[p],2) if p in values else None for p in history['periods']])
            self.assertEqual(row['weightDate'],parsed[weight][0][-1] if weight else None)
            self.assertEqual(row['weight'],round(parsed[weight][1][-1],2) if weight else 100)

    def test_same_snapshot_replay_preserves_every_existing_field(self):
        for name,rebuilt in self.rebuilt.items():
            with self.subTest(document=name):
                self.assertEqual(rebuilt,self.originals[name])  # No strip_history exemption.
        from pce_distribution import build_distribution
        self.assertEqual(build_distribution(self.current_inflation_raw['__pceDistribution']),
                         self.originals['usInflationData']['actual']['pceDistribution'])


if __name__ == '__main__':
    unittest.main()
