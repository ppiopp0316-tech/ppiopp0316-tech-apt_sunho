import csv
import datetime as dt
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse, unquote

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
from db_common import (KIC_COLUMNS, add_months, classify_kic, date_bounds,
                       filter_apartments, prepare_kic, naver_search_url, naver_broker_search_url,
                       naver_broker_map_url, build_broker_coordinate_index, exact_broker_map_url)
from validate_kic import check


class RegressionTests(unittest.TestCase):
    def setUp(self):
        self.today = dt.date(2026, 10, 27)
        self.row = dict.fromkeys(KIC_COLUMNS, '미확인')
        self.row.update({'센터명': '센터A', '주소': '경기도 안양시 주소', '시도': '경기도',
                         '사업상태': '공사 중', '준공예정일': '2027-03',
                         '공식출처': '시행사 공시', '출처URL': 'https://example.gov.kr/source',
                         '최근확인': '2026-10-27', '검증상태': '준공예정 공식 확인 · 입주시작일 미확인'})

    def test_month_precision_is_not_a_fake_day(self):
        self.assertEqual(date_bounds('2026-10'), (dt.date(2026, 10, 1), dt.date(2026, 10, 31)))
        self.row['준공예정일'] = '2026-10'
        self.assertEqual(classify_kic(self.row, self.today), '준공 예정 · 입주일 미확인')

    def test_invalid_date(self):
        for value in ('2027-13', '2027-02-29', '2027.03', '2027-3'):
            with self.assertRaises(ValueError):
                date_bounds(value)

    def test_calendar_horizon(self):
        self.assertEqual(add_months(dt.date(2024, 2, 29), 12), dt.date(2025, 2, 28))
        self.assertEqual(add_months(self.today, 12), dt.date(2027, 10, 27))

    def test_occupancy_and_completion_are_distinct(self):
        self.assertEqual(classify_kic(self.row, self.today), '준공 예정 · 입주일 미확인')
        self.row['입주시작일'] = '2027-04-15'
        self.assertEqual(classify_kic(self.row, self.today), '입주 예정')

    def test_outside_horizon_not_unknown_candidate(self):
        self.row['준공예정일'] = '2028-01'
        self.assertEqual(classify_kic(self.row, self.today), '기간 외·완료')

    def test_unknown_and_past_completion(self):
        self.row['준공예정일'] = '미확인'
        self.assertEqual(classify_kic(self.row, self.today), '공사 중 · 일정 미확인')
        self.row['사용승인일'] = '2025-01-01'
        self.assertEqual(classify_kic(self.row, self.today), '기간 외·완료')

    def test_completed_with_official_future_movein(self):
        self.row.update({'사업상태': '준공완료', '사용승인일': '2026-09-30', '입주시작일': '2026-11-01'})
        self.assertEqual(classify_kic(self.row, self.today), '입주 예정')

    def test_real_csv_schema_and_month_validation(self):
        rows, errors = check(ROOT / 'knowledge_industry_centers.csv', dt.date(2026, 12, 28))
        self.assertFalse(errors, errors)
        self.assertEqual(list(rows[0]), KIC_COLUMNS)

    def test_mixed_date_precision(self):
        a, b = self.row.copy(), self.row.copy()
        b['센터명'], b['주소'], b['준공예정일'] = '센터B', '주소B', '2027-04-15'
        frame = prepare_kic(pd.DataFrame([a, b]), self.today)
        self.assertTrue(frame['준공예정일_dt'].notna().all())

    def test_apartment_filters_combine_and_literal_keywords(self):
        frame = pd.DataFrame([
            {'시도':'경기','입주예정월':'2027-03','세대수':1000,'단지명':'테스트[1]','주소':'안양','시공사':'DL'},
            {'시도':'서울특별시','입주예정월':'2027-03','세대수':500,'단지명':'테스트','주소':'서울','시공사':'DL'},
            {'시도':'경기도','입주예정월':'2027-04','세대수':100,'단지명':'소규모','주소':'경기','시공사':'DL'}])
        result = filter_apartments(frame, '경기도', '2027', '03', 900, '[1]')
        self.assertEqual(result['단지명'].tolist(), ['테스트[1]'])
        self.assertTrue(filter_apartments(frame, keyword='없는값').empty)

    def test_private_apartment_list_excludes_public_national_and_rental(self):
        base = {'세대수': 600, '시도':'경기도', '입주예정월':'2027-01', '주소':'', '시공사':''}
        cases = [{"단지명":"인천계양지구 A-2블록 공공분양주택(본청약)"},{"단지명":"국민 주택 A단지"},{"단지명":"공공 주택 A단지"},{"단지명":"행복주택"},{"단지명":"민간 임대 아파트"},{"단지명":"이름만 있는 공고","원공고단지명":"이름만 있는 공고 (국민)"},{"단지명":"브랜드 아파트","주택유형":"국민"},{"단지명":"브랜드 아파트","HOUSE_DTL_SECD_NM":"국민"},{"단지명":"브랜드 아파트","분양구분":"임대"},{"단지명":"인천검단 AA19","출처":"LH청약플러스"},{"단지명":"신혼희망타운"},{"단지명":"분양전환 후 잔여세대"},{"단지명":"뉴:홈 A1"},{"단지명":"화성 봉담2지구 중흥S-클래스","주소":"공공택지","주택유형":"민영"},{"단지명":"민간 분양 브랜드 2차","출처":"청약홈","주택유형":"민영"}]
        frame = pd.DataFrame([{**base, **row} for row in cases])
        self.assertEqual(filter_apartments(frame)['단지명'].tolist(), [cases[-2]['단지명'], cases[-1]['단지명']])

    def test_search_uses_region_and_name_not_broken_land_redirect(self):
        url = urlparse(naver_search_url('테스트 & 단지', '경기도', '안양시'))
        self.assertEqual(url.fragment, '')
        self.assertEqual(url.netloc, 'map.naver.com')
        self.assertEqual(unquote(url.path), '/p/search/경기도 안양시 테스트 & 단지')
        self.assertEqual(unquote(urlparse(naver_search_url('', '경기도', '안양시')).path),
                         '/p/search/경기도 안양시')
        self.assertNotEqual(naver_search_url('같은 이름', '경기도', '파주시'),
                            naver_search_url('같은 이름', '강원특별자치도', '영월군'))

    def test_search_removes_block_codes_but_keeps_apartment_names(self):
        for block in ('C-1블록', 'A-5블록', '5BL', 'A10BL', '2블록', '(A-1 블럭)', '[B2 BL]', 'C - 1 block'):
            with self.subTest(block=block):
                url = naver_search_url(f'화성 봉담2지구 {block} 중흥S-클래스', '경기도', '화성시')
                self.assertEqual(unquote(urlparse(url).path), '/p/search/화성 봉담2지구 중흥S-클래스')
        self.assertEqual(unquote(urlparse(naver_search_url('청주 가경 아이파크 6단지 2차', '충청북도', '청주시')).path),
                         '/p/search/청주 가경 아이파크 6단지 2차')
        self.assertIn('경기도 광주시', unquote(naver_search_url('광주 센트럴', '경기도', '광주시')))

    def test_broker_map_uses_only_exact_numbered_address(self):
        rows = [
            {'소재지도로명주소': '강원특별자치도 강릉시 강릉대로 1', '위도': '37.7441410', '경도': '128.8890616'},
            {'소재지도로명주소': '경기도 화성시 봉담읍 봉담로 10', '위도': '37.2', '경도': '126.9'},
            {'소재지도로명주소': '경기도 화성시 봉담읍 봉담로 10', '위도': '37.7', '경도': '127.5'},
        ]
        index = build_broker_coordinate_index(rows)
        url = exact_broker_map_url('강원도 강릉시 강릉대로 1', index)
        self.assertIn('center=3AzQGQ-2ATv7c', url)
        self.assertIn('showRealtors=true', url)
        self.assertEqual(exact_broker_map_url('강원도 강릉시 강릉대로 10', index), '')
        self.assertEqual(exact_broker_map_url('경기도 화성시 봉담읍 봉담로 10', index), '')
        self.assertEqual(naver_broker_map_url(0, 0), '')
        self.assertTrue(unquote(naver_broker_search_url('화성 봉담2지구 C-1블록 중흥S-클래스', '경기도', '화성시')).endswith('화성 봉담2지구 중흥S-클래스 부동산'))

    def test_apartment_name_link_does_not_search_brokers(self):
        name = '이천 진암지구 우방 아이유쉘 메가하이브'
        self.assertEqual(unquote(urlparse(naver_search_url(name, '경기도', '이천시')).path),
                         '/p/search/이천 우방 아이유쉘 메가하이브')
        self.assertEqual(unquote(urlparse(naver_broker_search_url(name, '경기도', '이천시')).path),
                         '/p/search/이천 우방 아이유쉘 메가하이브 부동산')

    def test_publisher_merges_instead_of_deleting_existing(self):
        with tempfile.TemporaryDirectory() as directory:
            target, reviewed = Path(directory) / 'target.csv', Path(directory) / 'reviewed.csv'
            old = self.row.copy()
            old['센터명'], old['주소'] = '보존할 과거 센터', '보존주소'
            fresh = self.row.copy()
            fresh['준공예정일'] = '2027-03'
            for path, rows in ((target, [old]), (reviewed, [fresh])):
                with path.open('w', encoding='utf-8-sig', newline='') as stream:
                    writer = csv.DictWriter(stream, KIC_COLUMNS)
                    writer.writeheader(); writer.writerows(rows)
            process = subprocess.run([sys.executable, str(ROOT / 'scripts/publish_verified_kic.py'), '--reviewed', str(reviewed), '--target', str(target)], capture_output=True, text=True)
            self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
            with target.open(encoding='utf-8-sig') as stream:
                self.assertEqual(len(list(csv.DictReader(stream))), 2)
            before = target.read_bytes()
            reviewed.write_text(','.join(KIC_COLUMNS) + '\n', encoding='utf-8-sig')
            process = subprocess.run([sys.executable, str(ROOT / 'scripts/publish_verified_kic.py'), '--reviewed', str(reviewed), '--target', str(target)], capture_output=True)
            self.assertNotEqual(process.returncode, 0)
            self.assertEqual(before, target.read_bytes())

    def test_active_source_data_and_retired_data(self):
        for name in ('knowledge_industry_centers.csv', 'broker_offices.csv.gz',
                     'apartment_snapshot.csv', 'supplemental_verified.csv'):
            self.assertTrue((ROOT / name).is_file(), name)
        self.assertFalse((ROOT / 'managed_offices.csv').exists())
        self.assertFalse((ROOT / 'naver_rankings.json').exists())
        self.assertFalse(list(ROOT.glob('naver_rank_extension_*.json')))

    def test_retired_navigation_and_writer_removed(self):
        import ast
        app = ast.parse((ROOT / 'streamlit_app.py').read_text(encoding='utf-8'))
        pages = next(n for n in app.body if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == 'PAGES' for t in n.targets))
        self.assertEqual(ast.literal_eval(pages.value),
                         ['홈', '아파트 입주 DB', '신규 부동산 DB', '지식산업센터 DB'])
        names = {n.name for n in app.body if isinstance(n, ast.FunctionDef)}
        self.assertNotIn('render_managed_offices', names)
        for path in ('writer_app.py', 'writer_submit.py', 'blog_checker.py', 'ad_review_rules.py', 'Dockerfile.writer'):
            self.assertFalse((ROOT / path).exists(), path)
        self.assertNotIn('adplanning-blog-check', (ROOT / 'render.yaml').read_text())



if __name__ == '__main__':
    unittest.main()
