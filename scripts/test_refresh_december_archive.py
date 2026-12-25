"""Private-only original replay, deliberately outside the public CI glob."""
import json
import unittest
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import macro_refresh_v5_quality as quality
from macro_refresh_v4_snapshot import macro_raw_path, sha
from verify_cpi_correction_publish import DATA_FILES
from scripts import refresh_ifind_us_late_modules as late
from scripts import refresh_ifind_us_consumption as consumption
from scripts import refresh_ifind_us_gdp as gdp

ROOT = Path(__file__).resolve().parents[1]


class DecemberOriginals(unittest.TestCase):
    def test_current_raw_and_complete_growth_consumption_late_replay(self):
        doc = {n: json.loads((ROOT / n).read_bytes()) for n in DATA_FILES}
        pins = quality.sources()['archiveHashes']
        originals = {}
        for ref, pin in pins.items():
            raw = macro_raw_path(ROOT, ref).read_bytes()
            self.assertEqual(sha(raw), pin)
            originals[ref] = json.loads(raw)
        for name in (quality.GDP, 'src/data/usConsumptionData.json', quality.LATE):
            ref = doc[name]['rawSnapshots']['ifind']
            raw = originals[ref]
            if name == quality.LATE:
                rebuilt = late.build_dataset(raw['ifind'], ref, raw['fred'])
                source = raw['ifind']['korea_exports']
                self.assertEqual(source['metadata']['displayid'], 'G012203163')
                dates, values = late.fetch_response_series(source['payload'], 'G012203163')
                self.assertEqual(dates[-1], '20261130')
                self.assertEqual(Decimal(str(values[-1])).quantize(Decimal('.1'), rounding=ROUND_HALF_UP),
                                 Decimal('100.3'))
                entry, = source['rangeVerification']
                self.assertEqual(entry['evidenceSHA256'], quality.sources()['evidence']['official/korea-0-direct.html'])
                self.assertFalse(entry['provisional'])
            else:
                rebuilt = (gdp if name == quality.GDP else consumption).build_dataset(raw, ref)
            # These three original builders stamp wall time, not acquisition time.
            rebuilt['generatedAt'] = quality.sources()['vintages'][name]
            if name in (quality.GDP, quality.LATE):
                series = quality.ip({name: rebuilt}, name)
                self.assertEqual(series['source']['code'], 'G006598549')
                self.assertEqual(series['source']['rawUnit'], '2017年=100')
                series['source']['rawUnit'] = '2022年=100'
                if name == quality.LATE:
                    self.assertEqual(series['transformLabel'], '由2017=100季调指数计算12个月同比')
                    series['transformLabel'] = '由2022=100季调指数计算12个月同比'
            self.assertEqual(doc[name], rebuilt, name)
