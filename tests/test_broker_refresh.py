import unittest
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from refresh_broker import latest_date, make_session, validate_snapshot


class BrokerRefreshTests(unittest.TestCase):
    def frame(self, registered, source):
        return pd.DataFrame({'개설등록일자': registered, '데이터기준일자': source})

    def test_future_and_invalid_dates_are_not_latest(self):
        f = self.frame(['20261220', '2026-12-21', '9999-01-01', 'bad'], [''] * 4)
        self.assertEqual(latest_date(f, '개설등록일자', pd.Timestamp('2026-12-29')), '2026-12-21')

    def test_reject_backward_or_missing_dates(self):
        prev = self.frame(['2026-11-20'], ['2026-11-24'])
        for new in [self.frame(['2026-11-19'], ['2026-11-25']),
                    self.frame(['2026-11-21'], ['2026-11-23']),
                    self.frame([''], ['2026-11-25'])]:
            with self.assertRaises(RuntimeError):
                validate_snapshot(prev, new)

    def test_keep_equal_or_newer_snapshot(self):
        prev = self.frame(['2026-11-20'], ['2026-11-24'])
        validate_snapshot(prev, prev)
        validate_snapshot(prev, self.frame(['2026-11-21'], ['2026-11-25']))

    def test_retries_are_bounded(self):
        retry = make_session().get_adapter('https://').max_retries
        self.assertEqual(retry.total, 3)
        self.assertIn(503, retry.status_forcelist)
        self.assertIn(429, retry.status_forcelist)


if __name__ == '__main__':
    unittest.main()
