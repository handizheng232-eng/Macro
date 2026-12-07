import unittest
from unittest.mock import patch
from scripts import refresh_ifind_us_late_modules as m


class ReviewedRangeExceptionTests(unittest.TestCase):
    def fetch(self, value, date='20261130', key='korea_exports'):
        spec = m.SERIES_SPEC[key]
        meta = {'displayid': spec[0], 'name': spec[1], 'unit': spec[3],
                'frequency': spec[4], 'datasource': spec[5], 'sdate': date}
        with patch.dict(m.SERIES_SPEC, {key: spec}, clear=True), \
             patch.object(m, 'search_indicator', return_value=[meta]), \
             patch.object(m, 'fetch_indicator', return_value={'testOnly': True}), \
             patch.object(m, 'fetch_response_series', return_value=([date], [value])):
            return m.fetch_all('synthetic-test-session')

    def test_officially_confirmed_november_observation_is_not_capped(self):
        result = self.fetch(100.219447333)
        self.assertEqual(result['korea_exports']['rangeVerification'][0]['officialRoundedValue'], '100.2')
        self.assertEqual(m.SERIES_SPEC['korea_exports'][7], (-80, 100))

    def test_normal_values_keep_original_bounds_and_no_exception(self):
        self.assertNotIn('rangeVerification', self.fetch(20.0)['korea_exports'])
        with self.assertRaisesRegex(ValueError, 'official precision mismatch'):
            self.fetch(-81.0)

    def test_exception_is_not_reused_in_another_month(self):
        for date in ['20261031', '20261231', '20251130']:
            with self.subTest(date=date), self.assertRaisesRegex(ValueError, 'no reviewed exception'):
                self.fetch(100.219447333, date)

    def test_exception_is_not_reused_for_another_entity(self):
        with self.assertRaisesRegex(ValueError, 'no reviewed exception'):
            self.fetch(100.219447333, key='philly_fed')

    def test_official_rounding_cell_is_explicit(self):
        for value in [100.15, 100.249999]:
            self.assertIn('rangeVerification', self.fetch(value)['korea_exports'])
        for value in [100.149999, 100.25, 101.0]:
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'official precision mismatch'):
                self.fetch(value)

    def test_nonfinite_and_shape_errors_fail(self):
        for value in [float('nan'), float('inf'), -float('inf')]:
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'non-finite'):
                self.fetch(value)
        with self.assertRaisesRegex(ValueError, 'shape'):
            m.validate_ifind_range('G012203163', ['20261130'], [], (-80, 100))

    def test_name_unit_frequency_are_part_of_exception_identity(self):
        for index, wrong in [(1, '韩国:出口数量:当月同比'), (3, '倍'), (4, '季')]:
            spec = list(m.SERIES_SPEC['korea_exports'])
            spec[index] = wrong
            with patch.dict(m.SERIES_SPEC, {'korea_exports': tuple(spec)}), \
                 self.assertRaisesRegex(ValueError, 'no reviewed exception'):
                self.fetch(100.219447333)


if __name__ == '__main__':
    unittest.main()
