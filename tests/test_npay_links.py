"""Regression tests: every apartment link stays in Npay, including fallback."""
import ast
import html
import re
import unittest
from pathlib import Path
from db_common import NPAY_HOME, naver_search_term, naver_search_url, naver_broker_search_url

ROOT = Path(__file__).resolve().parents[1]

def app_link_functions():
    source = ast.parse((ROOT / 'streamlit_app.py').read_text(encoding='utf-8'))
    functions = {'clean_apt_name', 'nname', 'verified_naver_apt_detail', 'naver_apt_name_url', 'naver_apt_url', 'naver_apt_search_hint'}
    assignments = {'NAVER_DETAIL_OVERRIDES', 'NAVER_MAP_OVERRIDES', 'NAVER_COMPLEX_OVERRIDES'}
    nodes = [x for x in source.body if (
        isinstance(x, ast.FunctionDef) and x.name in functions
        or isinstance(x, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id in assignments for t in x.targets
        )
    )]
    namespace = {'re': re, 'html': html, 'NPAY_HOME': NPAY_HOME,
                 'naver_search_term': naver_search_term,
                 'apartment_address_broker_url': lambda _: ''}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), 'links', 'exec'), namespace)
    return namespace

class NpayLinks(unittest.TestCase):
    def test_verified_and_unverified_links(self):
        ns = app_link_functions()
        cases = [
            ('강릉자이 파인베뉴', '강릉시', '138788'),
            ('이천 진암지구 우방 아이유쉘 메가하이브', '이천시', '141523'),
            ('화성 봉담2지구 C-1블록 중흥S-클래스', '화성시', '138268'),
            ('운정신도시 제일풍경채 그랑퍼스트', '파주시', '136423'),
            ('운정신도시 제일풍경채 그랑퍼스트', '영월군', None),
            ('새로운 미등록 단지', '수원시', None),
        ]
        for name, region, expected in cases:
            with self.subTest(name=name, region=region):
                row = {'단지명': name, '시군구': region, '주소': ''}
                name_url = ns['naver_apt_name_url'](row)
                broker_url = ns['naver_apt_url'](row)
                self.assertTrue(name_url.startswith('https://fin.land.naver.com/'))
                self.assertTrue(broker_url.startswith('https://fin.land.naver.com/'))
                if expected:
                    self.assertIn(expected, name_url)
                else:
                    self.assertEqual(name_url, NPAY_HOME)
                    self.assertEqual(broker_url, NPAY_HOME)

    def test_exact_location(self):
        ns = app_link_functions()
        url = 'https://fin.land.naver.com/map?center=example&showRealtors=true'
        ns['apartment_address_broker_url'] = lambda _: url
        row = {'단지명': '미등록 아파트', '주소': '검증된 주소'}
        self.assertEqual(ns['naver_apt_name_url'](row), url.replace('true', 'false'))
        self.assertEqual(ns['naver_apt_url'](row), url)

    def test_search_hints(self):
        self.assertEqual(naver_search_term('화성 봉담2지구 C-1블록 중흥S-클래스','경기도','화성시'), '화성 봉담2지구 중흥S-클래스')
        self.assertEqual(naver_search_term('이천 진암지구 우방 아이유쉘 메가하이브','경기도','이천시'), '이천 우방 아이유쉘 메가하이브')
        self.assertEqual(naver_search_url('미등록'), NPAY_HOME)
        self.assertEqual(naver_broker_search_url('미등록'), NPAY_HOME)

if __name__ == '__main__':
    unittest.main()
