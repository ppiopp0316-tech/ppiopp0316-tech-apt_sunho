import ast
import re
import sys
import unittest
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from db_common import broker_building_address, group_broker_buildings

class BuildingMatches(unittest.TestCase):
    def test_road_and_unit(self):
        self.assertEqual(broker_building_address('서울 성북구 장월로 12, 101호 (장위동)', ''), ('서울특별시 성북구 장월로 12', '101호'))
        self.assertEqual(broker_building_address('서울특별시 성북구 장월로 12 102호', ''), ('서울특별시 성북구 장월로 12', '102호'))
        self.assertEqual(broker_building_address('서울 마포구 대흥로 164 근린생활시설-1(3획지)동 1층 E-103호 (염리동)', ''), ('서울특별시 마포구 대흥로 164 근린생활시설-1(3획지)동', 'E103호'))
        self.assertEqual(broker_building_address('', '서울 성북구 장위동 12-3, 103호'), ('서울특별시 성북구 장위동 12-3', '103호'))
        self.assertEqual(broker_building_address('서울 성북구 장월로 12, 1층', ''), ('', ''))
        self.assertEqual(broker_building_address('서울 성북구 장월로 12 101동 101호', ''), ('서울특별시 성북구 장월로 12 101동', '101호'))
        self.assertEqual(broker_building_address('서울 성북구 장월로 12 102동101호', ''), ('서울특별시 성북구 장월로 12 102동', '101호'))
        self.assertEqual(broker_building_address('서울 성북구 장월로 12 101호', '서울 성북구 장위동 12 102호'), ('', ''))
    def test_only_two_distinct_units_and_offices(self):
        rows = []
        for num, unit, reg in [(12, '101호', 'A'), (12, '102호', 'B'), (12, '102호', 'B'), (12, '1층', 'C'), (13, '101호', 'D'), (14, '101호', 'E'), (14, '101호', 'F'), (15, '101동 101호', 'G'), (15, '102동 102호', 'H'), (16, '101호', 'I'), (16, '102호', 'I')]:
            rows.append({'소재지도로명주소': f'서울 성북구 장월로 {num}, {unit}', '소재지지번주소':'', '개설등록번호':reg, '중개사무소명':reg, '시도':'서울특별시', '개설등록일자_dt':pd.Timestamp('2026-12-01')})
        summary, details = group_broker_buildings(pd.DataFrame(rows))
        self.assertEqual(summary['건물주소'].tolist(), ['서울특별시 성북구 장월로 12'])
        self.assertEqual(summary['서로다른호수'].tolist(), [2])
        self.assertEqual(set(details['개설등록번호']), {'A', 'B'})
        self.assertTrue(group_broker_buildings(pd.DataFrame(rows), 3)[0].empty)
    def test_empty_recent(self):
        summary, detail = group_broker_buildings(pd.DataFrame())
        self.assertTrue(summary.empty)
        self.assertTrue(detail.empty)

if __name__ == '__main__':
    unittest.main()
