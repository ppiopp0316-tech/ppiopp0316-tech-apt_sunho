import sys
import unittest
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from db_common import broker_related_building_names

class BrokerRelatedNameTests(unittest.TestCase):
    def test_exact_catalog_and_source_names(self):
        details = pd.DataFrame([
            ['서울특별시 성북구 장월로 12', '서울 성북구 장월로 12 101호', '서울 성북구 장위동 12-3'],
            ['서울특별시 성북구 장월로 12', '서울 성북구 장월로 12 102호', ''],
            ['경기도 안양시 동안구 흥안대로 77', '경기 안양시 동안구 흥안대로 77 201호', ''],
            ['서울특별시 마포구 대흥로 164', '서울 마포구 대흥로 164 101호 (염리동, 마포프레스티지자이)', ''],
            ['서울특별시 마포구 대흥로 164', '서울 마포구 대흥로 164 102호', ''],
            ['서울특별시 성북구 장월로 13', '서울 성북구 장월로 13 101호', ''],
        ], columns=['건물주소','소재지도로명주소','소재지지번주소'])
        apt = pd.DataFrame([{'단지명':'테스트 아파트', '주소':'서울 성북구 장위동 12-3번지'}])
        kic = pd.DataFrame([{'센터명':'테스트 지식산업센터', '주소':'경기도 안양시 동안구 흥안대로 77'}])
        labels = broker_related_building_names(details, [apt,kic])
        self.assertEqual(labels['서울특별시 성북구 장월로 12'], '테스트 아파트')
        self.assertEqual(labels['경기도 안양시 동안구 흥안대로 77'], '테스트 지식산업센터')
        self.assertEqual(labels['서울특별시 마포구 대흥로 164'], '마포프레스티지자이')
        self.assertEqual(labels['서울특별시 성북구 장월로 13'], '관련 단지 미확인')

    def test_ambiguity_and_verified_override(self):
        address = '서울특별시 성북구 장월로 12'
        details = pd.DataFrame([{'건물주소':address, '소재지도로명주소':address}])
        catalog = pd.DataFrame([{'단지명':name, '주소':address} for name in ['A 아파트','B 아파트']])
        self.assertEqual(broker_related_building_names(details, [catalog])[address], '관련 단지 미확인')
        self.assertEqual(broker_related_building_names(details, [catalog], {address:'확인된 단지'})[address], '확인된 단지')

if __name__ == '__main__':
    unittest.main()
