import unittest
from pathlib import Path
import pandas as pd
from db_common import prepare_kic
from kic_sources import registry_frame, merge_registry, parse_response, APIError, EXTRA

class Reply:
    status_code = 200
    def __init__(self, payload): self.payload = payload
    def json(self): return self.payload

class RegistryTests(unittest.TestCase):
    def test_snapshot(self):
        root = Path(__file__).resolve().parents[1]
        raw = pd.read_csv(root / 'knowledge_industry_factoryon.csv.gz', dtype=str).fillna('')
        registry = registry_frame(raw)
        self.assertEqual(len(registry), 1549)
        self.assertEqual(sum(registry['영업우선순위'] < 9), 320)
        self.assertTrue(registry['입주시작일'].eq('미확인').all())
        curated = pd.concat([pd.read_csv(root / f, dtype=str).fillna('') for f in ['knowledge_industry_centers.csv','knowledge_industry_candidates.csv']])
        merged = merge_registry(curated, registry)
        self.assertEqual(len(merged), 1551)
        self.assertEqual(merged.iloc[0]['준공예정일'], '2027-03')
        frame = prepare_kic(merged).join(merged[EXTRA])
        frame.loc[frame['영업우선순위'].eq(9), '구분'] = '기간 외·완료'
        self.assertEqual(sum(frame['구분'].ne('기간 외·완료')), 324)

    def test_strict_pandas_string_columns(self):
        # Reproduce the production pandas 3 failure with explicit string dtype,
        # including an exact source/curated match whose numeric priority is 2.
        curated = pd.DataFrame({'센터명': ['테스트', '검증센터'], '시도': ['서울특별시'] * 2,
                                '주소': ['서울특별시 강남구 테스트로 1', '서울특별시 강남구 테스트로 2']}, dtype='string')
        curated['영업우선순위'] = pd.Series(['', ''], dtype='string')
        raw = pd.DataFrame({'센터명': ['테스트', '별도후보'], '시도': ['서울특별시'] * 2,
                            '주소': ['서울특별시 강남구 테스트로 1', '서울특별시 강남구 테스트로 3']}, dtype='string')
        for c in EXTRA:
            raw[c] = pd.Series(['', ''], dtype='string')
        raw['등록회사명'] = pd.Series(['회사명', '별도회사'], dtype='string')
        raw['영업우선순위'] = pd.Series([2, 9], dtype='int64')
        merged = merge_registry(curated, raw)
        self.assertEqual(merged['영업우선순위'].tolist(), [0, 0, 9])
        self.assertTrue(pd.api.types.is_integer_dtype(merged['영업우선순위']))
        self.assertEqual(merged.iloc[0]['등록회사명'], '회사명')

    def test_api_errors_and_success(self):
        self.assertEqual(parse_response(Reply({'response':{'header':{'resultCode':'00'},'body':{'items':{'item':{'cmpnyNm':'test'}}, 'totalCount':1}}})), ([{'cmpnyNm':'test'}],1))
        with self.assertRaises(APIError):
            parse_response(Reply({'response':{'header':{'resultCode':'30'}}}))
        with self.assertRaises(APIError):
            parse_response(Reply({'something':'else'}))
