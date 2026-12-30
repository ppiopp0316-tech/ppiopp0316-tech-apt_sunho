import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import refresh_broker_vworld as v

SAMPLE = {'jurirno':'41111-2026-00001','bsnmCmpnm':'예시공인중개사','registDe':'2026-12-20',
    'sttusSeCodeNm':'영업중','rdnmadr':'경기도 수원시 장안구 예시로 1','mnmadr':'경기도 수원시 장안구 예시동 1',
    'lastUpdtDt':'2026-12-22','ldCode':'41111','brkrNm':'예시'}
class BrokerTests(unittest.TestCase):
    def test_parse(self):
        for name in ('EDOffices','EBOffices'):
            self.assertEqual(v.parse_page({name:{'totalCount':'29617','field':[SAMPLE],'resultCode':''}}),(29617,[SAMPLE]))
        self.assertEqual(v.parse_page({'response':{'totalCount':'0','resultCode':''}}),(0,[]))
        with self.assertRaisesRegex(RuntimeError,'INCORRECT_KEY'):
            v.parse_page({'response':{'status':'ERROR','error':{'code':'INCORRECT_KEY'}}})
        with self.assertRaises(RuntimeError):
            v.parse_page({'error':'unauthorized'})
    def test_live_region_partition(self):
        self.assertEqual(len(v.REGIONS),16)
        self.assertIn('12',v.REGIONS)
        self.assertNotIn('29',v.REGIONS)
        self.assertNotIn('46',v.REGIONS)
    def test_normalize(self):
        other = dict(SAMPLE,sttusSeCodeNm='폐업')
        out = v.normalize([SAMPLE,other])
        self.assertEqual(len(out),1)
        self.assertEqual(out.iloc[0]['개설등록일자'],'2026-12-20')
        self.assertEqual(out.iloc[0]['소재지도로명주소'],SAMPLE['rdnmadr'])
    def test_region_validation(self):
        with patch.object(v,'request_page',return_value=(1,[SAMPLE])):
            self.assertEqual(v.fetch_region(None,'fake','41'),[SAMPLE])
            with self.assertRaises(RuntimeError):
                v.fetch_region(None,'fake','11')
    def test_incomplete(self):
        with patch.object(v,'request_page',side_effect=[(2,[SAMPLE]),(2,[])]):
            with self.assertRaises(RuntimeError):
                v.fetch_region(None,'fake','41')
    def test_enrich(self):
        out = v.normalize([SAMPLE])
        old = out.copy()
        old['전화번호']='031-000-0000'
        result = v.enrich(out,old)
        self.assertEqual(result.iloc[0]['전화번호'],'031-000-0000')
