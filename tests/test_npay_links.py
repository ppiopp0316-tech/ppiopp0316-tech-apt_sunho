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

    def test_homepage_december_29_direct_links(self):
        ns = app_link_functions()
        cases = [["고양 장항 제일풍경채","경기도","고양시","6027306"],["수원 당수지구 D3블록(사전청약)","경기도","수원시","6026711"],["회천중앙역 로제비앙 그랜드센텀","경기도","양주시","6027928"],["힐스테이트 중외공원 2블록","광주광역시","북구","6027385"],["힐스테이트 중외공원 3블록","광주광역시","북구","6027386"],["해링턴 마레","부산광역시","남구","6027261"],["인천 연희공원 호반써밋 파크에디션","인천광역시","서구","6027111"],["군산 레이크시티 아이파크","전북특별자치도","군산시","6027236"],["익산 부송 아이파크","전북특별자치도","익산시","6027465"],["더샵 탕정인피니티시티","충청남도","아산시","6027334"],["보령 엘리체 헤리티지","충청남도","보령시","6027319"],["지제역 반도체밸리 쌍용더플래티넘","경기도","평택시","6027315"],["평택 브레인시티 5BL 대광로제비앙 그랜드센텀","경기도","평택시","6027377"],["위파크 안동 호반","경상북도","안동시","6027263"],["광주 선운2지구 예다음(사전청약)","광주광역시","광산구","170857"],["더샵 광양레이크센텀 (1회차)","전라남도","광양시","6027373"],["에코시티 더샵4차","전북특별자치도","전주시","6021800"],["신영지웰 푸르지오 테크노폴리스 센트럴","충청북도","청주시","6026971"],["청주 가경 아이파크 6단지","충청북도","청주시","6027287"]]
        for name, sido, region, expected in cases:
            with self.subTest(name=name):
                row = {'단지명': name, '시도': sido, '시군구': region, '주소': ''}
                name_url = ns['naver_apt_name_url'](row)
                broker_url = ns['naver_apt_url'](row)
                self.assertIn(expected, name_url)
                self.assertNotEqual(broker_url, NPAY_HOME)
                self.assertTrue(broker_url.startswith(('https://fin.land.naver.com/', 'https://pre.land.naver.com/')))

    def test_search_hints(self):
        self.assertEqual(naver_search_term('화성 봉담2지구 C-1블록 중흥S-클래스','경기도','화성시'), '화성 봉담2지구 중흥S-클래스')
        self.assertEqual(naver_search_term('이천 진암지구 우방 아이유쉘 메가하이브','경기도','이천시'), '이천 우방 아이유쉘 메가하이브')
        self.assertEqual(naver_search_url('미등록'), NPAY_HOME)
        self.assertEqual(naver_broker_search_url('미등록'), NPAY_HOME)

if __name__ == '__main__':
    unittest.main()
