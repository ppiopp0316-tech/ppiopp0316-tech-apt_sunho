import unittest

from ad_review_rules import review


class AdReviewRuleRegressionTests(unittest.TestCase):
    def _rows(self, title, body, kind="자동", incomplete=False):
        rows, issues, missing, detected = review(title, body, kind, incomplete)
        return {row["항목"]: row for row in rows}, issues, missing, detected

    def test_combined_area_floor_and_room_rows_are_recognized(self):
        body = """
중개대상물 종류: 아파트
거래형태: 월세
가격: 1000/80
소재지: 서울시 마포구 합정동
공급/전용 면적: 84.92㎡ / 59.97㎡
해당층/총층: 중층 / 15층
방 수/욕실 수: 3 / 2
입주가능일: 즉시
사용승인일: 2024.03.15
총 주차대수: 120대
방향: 남향
방향 기준: 거실
관리비: 15만원
관리비 포함 항목: 수도, 공용
관리비 기준: 월평균
해당동: 101동
매물 특징: 역세권 채광 좋음
대표자: 김민수
등록번호: 12345-2024-12345
중개사무소 주소: 서울시 마포구 월드컵로
행복공인중개사사무소
연락처: 02-123-4567
"""
        rows, issues, missing, detected = self._rows("합정 아파트 월세", body)
        self.assertEqual(detected, "주거")
        for key in ("공급면적", "전용면적", "해당층", "총층", "방 수", "욕실 수"):
            self.assertEqual(rows[key]["결과"], "기재 확인", key)
        self.assertNotIn("공급면적", missing)
        self.assertNotIn("전용면적", missing)

    def test_context_price_and_direction_are_not_false_missing(self):
        body = """
중개대상물 종류: 아파트
소재지: 서울시 서대문구 북가좌동
월세 1000/80
공급/전용 면적: 84/59
해당층/총층: 8/15
입주가능일: 협의
사용승인일: 2020-03-01
총 주차대수: 80대
거실 기준 남향
방 수/욕실 수: 3/2
해당동: 101동
관리비: 10만원
관리비 포함 항목: 수도
관리비 기준: 정액
매물 특징: 채광 좋음
대표자: 김민수
등록번호: 12345-2024-12345
중개사무소 주소: 서울시 서대문구 응암로
행복공인중개사사무소
연락처: 010-1234-5678
"""
        rows, issues, missing, detected = self._rows("북가좌 아파트 월세", body)
        self.assertEqual(rows["가격"]["결과"], "기재 확인")
        self.assertEqual(rows["거래형태"]["결과"], "기재 확인")
        self.assertEqual(rows["방향"]["결과"], "기재 확인")
        self.assertEqual(rows["방향 기준"]["결과"], "기재 확인")
        self.assertNotIn("가격", missing)
        self.assertNotIn("거래형태", missing)

    def test_label_with_unreadable_value_is_review_needed_not_missing(self):
        body = """
중개대상물 종류: 아파트
거래형태: 매매
가격: 3억
소재지: 서울시 강서구
공급면적: OCR깨짐
전용면적: 59㎡
"""
        rows, issues, missing, detected = self._rows("강서 아파트 매매", body)
        self.assertEqual(rows["공급면적"]["결과"], "값 확인 필요")
        self.assertTrue(any(x.startswith("값 확인 필요:") for x in issues))
        self.assertNotIn("공급면적", missing)

    def test_incomplete_ocr_never_turns_unseen_field_into_hard_missing(self):
        rows, issues, missing, detected = self._rows(
            "아파트 월세",
            "중개대상물 종류: 아파트\n거래형태: 월세\n가격: 1000/80",
            incomplete=True,
        )
        unseen = [row for row in rows.values() if not row["기재값"] and row["결과"] != "값 확인 필요"]
        self.assertTrue(unseen)
        self.assertTrue(all(row["결과"] == "확인 필요" for row in unseen))


    def test_thesongdo_blog_formats_are_recognized(self):
        body = """
중개대상물 종류: 아파트
거래형태: 분양
분양가: 7억 4200만원
소재지: 인천 연수구 송도동
분양 면적: 182.1706m2
전용 면적: 84.8680m2
해당층: 탑층
총층: 42층
입주가능일: 12월 17일
준공일: 2017.11
주차 수: 1229대
방향: 남
방 수: 4
욕실 수: 2
해당동: 2205동
관리비: 20만원
관리비 포함 항목: 공용
관리비 기준: 월평균
매물 특징: 탁트인 조망
대표: 배희수
등록번호: 가3340-3440호
중개사무소 주소: 인천 연수구 인천타워대로251
더송도공인중개사사무소
TEL: 032-851-1472
"""
        rows, issues, missing, detected = self._rows("송도 아파트 분양", body)
        for key in ("가격", "공급면적", "전용면적", "해당층", "입주가능일",
                    "총 주차대수", "방향", "등록번호"):
            self.assertEqual(rows[key]["결과"], "기재 확인", key)
        self.assertEqual(rows["거래형태"]["기재값"], "분양")
        self.assertNotIn("가격", missing)

    def test_real_consistency_errors_remain_hard_errors(self):
        body = """
중개대상물 종류: 아파트
거래형태: 매매
가격: 3억
소재지: 서울시 강남구
공급/전용 면적: 59/84
해당층/총층: 20/15
"""
        rows, issues, missing, detected = self._rows("강남 아파트 매매", body)
        self.assertIn("면적 확인: 전용면적이 공급면적보다 큼", issues)
        self.assertIn("층수 확인: 해당층이 총층보다 큼", issues)


if __name__ == "__main__":
    unittest.main()
