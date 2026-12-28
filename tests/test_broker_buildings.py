import ast
import re
import sys
import unittest
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from db_common import broker_building_address, group_broker_buildings, group_broker_address_clusters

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

    def test_address_clusters_all_offices(self):
        rows = []
        def add(reg, road, lot='', name=None):
            rows.append({'소재지도로명주소':road, '소재지지번주소':lot,
                         '개설등록번호':reg, '중개사무소명':name or reg,
                         '시도':'서울특별시', '개설등록일자_dt':pd.Timestamp('2026-12-01')})
        # Five offices, including one missing a room and one lot-only address.
        add('A', '서울 성북구 장월로 12 101호', '서울 성북구 장위동 3-1 101호')
        add('B', '서울특별시 성북구 장월로 12 102호')
        add('B', '서울특별시 성북구 장월로 12 102호')
        add('C', '서울 성북구 장월로 12 1층')
        add('D', '', '서울 성북구 장위동 3-1 104호')
        add('E', '서울 성북구 장월로 12 102동 102호')
        # Three offices at a different address, two in the same room.
        add('F', '서울 성북구 장월로 13 101호')
        add('G', '서울 성북구 장월로 13 101호')
        add('H', '서울 성북구 장월로 13')
        # Exactly two offices, plus an unrelated single address and incomplete road.
        add('I', '서울 성북구 장월로 14 101호')
        add('J', '서울 성북구 장월로 14 102호')
        add('K', '서울 성북구 장월로 15 101호')
        add('L', '서울 성북구 장월로')
        for reg, unit in [('M','101호'),('N','102호'),('O','103호'),('P','104호')]:
            add(reg, f'서울 성북구 장월로 16 {unit}')
        frame = pd.DataFrame(rows)
        summary, details = group_broker_address_clusters(frame)
        self.assertEqual(summary['신규업체수'].tolist(), [5, 4, 3, 2])
        self.assertEqual(len(details), 14)
        self.assertEqual(set(details['개설등록번호']), set('ABCDEFGHIJMNOP'))
        self.assertEqual(summary['호수미확인업체수'].tolist(), [1, 0, 1, 0])
        self.assertEqual(group_broker_address_clusters(frame, 3)[0]['신규업체수'].tolist(), [5, 4, 3])
        self.assertEqual(len(group_broker_address_clusters(frame, 4)[1]), 9)
        self.assertTrue(group_broker_address_clusters(frame, 6)[0].empty)

    def test_ambiguous_lot_not_merged_to_road(self):
        rows = []
        for reg, road, lot in [('A','서울 성북구 장월로 12','서울 성북구 장위동 3-1'),
                                ('B','서울 성북구 장월로 13','서울 성북구 장위동 3-1'),
                                ('C','','서울 성북구 장위동 3-1')]:
            rows.append({'소재지도로명주소':road,'소재지지번주소':lot,'개설등록번호':reg,
                         '중개사무소명':reg,'시도':'서울특별시','개설등록일자_dt':pd.Timestamp('2026-12-01')})
        self.assertTrue(group_broker_address_clusters(pd.DataFrame(rows))[0].empty)

if __name__ == '__main__':
    unittest.main()
