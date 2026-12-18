# Internal editorial checklist, not a legal determination.
import re
import unicodedata

# The checker intentionally distinguishes:
# 1) no usable evidence -> "누락 의심"
# 2) label/evidence exists but value is ambiguous -> "값 확인 필요"
# 3) recognized value -> "기재 확인"

FIELD_SPECS = {
    "소재지": {
        "labels": r"소재지|매물\s*주소|물건\s*주소|위치",
        "value": r"(?:서울|부산|대구|인천|광주|대전|울산|세종|제주|경기|강원|충북|충남|전북|전남|경북|경남|[가-힣]+(?:특별시|광역시|특별자치시|특별자치도|도|시|군|구|동|읍|면|리|로|길))",
    },
    "공급면적": {
        "labels": r"공급\s*(?:면적)?|계약\s*면적|분양\s*면적",
        "value": r"\d+(?:\.\d+)?\s*(?:㎡|m2|m²|평)?",
    },
    "전용면적": {
        "labels": r"전용\s*(?:면적)?",
        "value": r"\d+(?:\.\d+)?\s*(?:㎡|m2|m²|평)?",
    },
    "가격": {
        "labels": r"가격|거래\s*금액|매매가?|전세가?|보증금|월세|분양가?|분양\s*가격",
        "value": r"(?:\d[\d,.]*\s*(?:억|천|백|만|원)?(?:\s*\d[\d,.]*\s*(?:만|원))?|\d[\d,.]*\s*[/／]\s*\d[\d,.]*)",
    },
    "중개대상물 종류": {
        "labels": r"중개대상물\s*(?:종류|유형)|매물\s*(?:종류|유형)|용도",
        "value": r"공동주택|아파트|오피스텔|상가|공장|업무시설|근린생활시설|지식산업센터|주택|빌라|다가구|다세대|토지|사무실|분양권",
    },
    "거래형태": {
        "labels": r"거래\s*(?:형태|유형)|계약\s*(?:형태|유형)",
        "value": r"매매|전세|월세|임대|분양",
    },
    "관리비": {
        "labels": r"관리비(?!\s*(?:기준|포함|항목))",
        "value": r"\d[\d,.]*\s*(?:만|원)?|없음|미부과|무|실비|별도",
    },
    "관리비 포함 항목": {
        "labels": r"관리비\s*(?:포함\s*)?(?:항목|내역)|포함\s*항목",
        "value": r"공용|전기|수도|가스|난방|인터넷|TV|티비|기타|없음|별도|포함",
    },
    "관리비 기준": {
        "labels": r"관리비\s*(?:산정\s*)?기준",
        "value": r"월\s*평균|월평균|실비|정액|관리규약|부과|해당|없음|별도",
    },
    "해당층": {
        "labels": r"해당\s*층|소재\s*층|층수",
        "value": r"\d+\s*층?|고층|중층|저층|탑층|최상층|지하\s*\d*층?",
    },
    "총층": {
        "labels": r"총\s*층|전체\s*층",
        "value": r"\d+\s*층?",
    },
    "입주가능일": {
        "labels": r"입주\s*(?:가능\s*)?(?:일|시기)|입주일",
        "value": r"즉시(?:입주)?|협의|가능|\d{4}\s*[.\-/년]\s*\d{1,2}(?:\s*[.\-/월]\s*\d{1,2})?|\d{1,2}\s*월\s*(?:\d{1,2}\s*일|초|중순|말)?|\d{2,4}\s*년\s*\d{1,2}\s*월\s*(?:초|중순|말|\d{1,2}\s*일)?",
    },
    "사용승인일": {
        "labels": r"사용\s*승인\s*(?:일|일자)?|행정기관\s*승인\s*일자|준공\s*(?:일|일자)?",
        "value": r"\d{4}\s*[.\-/년]\s*\d{1,2}(?:\s*[.\-/월]\s*\d{1,2})?",
    },
    "총 주차대수": {
        "labels": r"총\s*주차\s*(?:대수)?|주차\s*대수|주차\s*수",
        "value": r"\d[\d,]*\s*대?",
    },
    "방향": {
        "labels": r"방향|향",
        "value": r"(?:남서|남동|북서|북동|동|서|남|북)\s*향?",
    },
    "방향 기준": {
        "labels": r"방향\s*기준|향\s*기준|기준",
        "value": r"거실|주된\s*출입구|주\s*출입구|현관|출입문|안방",
    },
    "방 수": {
        "labels": r"방\s*(?:수|개수)?",
        "value": r"\d+\s*(?:개|실)?",
    },
    "욕실 수": {
        "labels": r"욕실\s*(?:수|개수)?|화장실\s*(?:수|개수)?",
        "value": r"\d+\s*(?:개|실)?",
    },
    "주차 가능 여부": {
        "labels": r"주차\s*(?:가능\s*)?(?:여부)?",
        "value": r"가능|불가|없음|가능함|불가능",
    },
    "해당동": {
        "labels": r"해당\s*동|동",
        "value": r"\d+\s*동|[A-Z]\s*동|없음|해당\s*없음",
    },
    "매물 특징": {
        "labels": r"매물\s*(?:특징|설명)|특징",
        "value": r"[가-힣A-Za-z0-9]{2,}",
    },
    "대표자": {
        "labels": r"대표(?:자)?|개업공인중개사",
        "value": r"[가-힣]{2,5}",
    },
    "등록번호": {
        "labels": r"(?:중개사무소\s*)?등록\s*번호|개설\s*등록\s*번호",
        "value": r"(?:가\s*)?\d{3,6}\s*-\s*\d{3,6}(?:\s*호)?|\d{4,6}\s*-\s*\d{4}\s*-\s*\d{4,6}|\d{5,20}",
    },
    "중개사 주소": {
        "labels": r"중개사무소\s*주소|사무소\s*주소|사업장\s*주소",
        "value": r"[가-힣0-9]+(?:시|군|구|동|읍|면|길|로)",
    },
}

RESIDENTIAL_ONLY = {"방 수", "욕실 수", "해당동"}
NONRESIDENTIAL_ONLY = {"주차 가능 여부"}

# 블로그 매물 광고 검수 필수항목: 하나라도 없으면 누락 의심.
REQUIRED_BLOG_FIELDS = [
    "건물명",
    "소재지",
    "중개대상물 종류",
    "거래형태",
    "가격",
    "해당동",
    "해당층",
    "총층",
    "공급면적",
    "전용면적",
    "방 수",
    "욕실 수",
    "방향",
    "입주가능일",
    "관리비",
    "주차 가능 여부",
    "총 주차대수",
    "사용승인일",
    "매물 특징",
]

DISPLAY_NAMES = {
    "건물명": "단지명",
    "소재지": "주소",
    "가격": "거래금액",
    "방 수": "방수",
    "욕실 수": "욕실수",
    "주차 가능 여부": "주차가능여부",
    "총 주차대수": "총주차대수",
    "사용승인일": "사용승인일",
    "매물 특징": "매물특징",
}


def _normalize(text):
    text = unicodedata.normalize("NFKC", text or "")
    text = text.replace("m²", "㎡").replace("m2", "㎡")
    text = re.sub(r"[\u00a0\t]+", " ", text)
    text = re.sub(r" *[:：] *", ": ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text


def _all_label_pattern():
    labels = [f"(?:{spec['labels']})" for spec in FIELD_SPECS.values()]
    labels += [
        r"연락처|전화|휴대폰|건물\s*명|단지\s*명",
        r"공급\s*[/／]\s*전용\s*(?:면적)?",
        r"해당\s*층\s*[/／]\s*총\s*층",
        r"방\s*(?:수)?\s*[/／]\s*(?:욕실|화장실)\s*(?:수)?",
    ]
    return "|".join(labels)


def _labeled_value(body, label_pattern, value_pattern):
    """Return (value, label_seen).

    Search every matching label occurrence. A stray early match must not hide a
    valid later row (for example 주소의 '동' before '해당동: 101동').
    """
    boundary_pattern = _all_label_pattern()
    label_seen = False
    for match in re.finditer(label_pattern, body, re.I):
        label_seen = True
        tail = body[match.end():].lstrip(" :：\t")
        parts = tail.splitlines()
        candidate = "\n".join(parts[:3])
        boundary = re.search(boundary_pattern, candidate, re.I)
        if boundary and boundary.start() == 0:
            candidate = ""
        elif boundary:
            candidate = candidate[:boundary.start()]
        value_match = re.search(value_pattern, candidate, re.I)
        if value_match:
            return value_match.group(0).strip(), True
        # Same-line combined text sometimes puts the value before a slash.
        same_line = parts[0] if parts else ""
        value_match = re.search(value_pattern, same_line, re.I)
        if value_match:
            return value_match.group(0).strip(), True
        # Do not stop at a false/ambiguous early label. Keep scanning.
    return "", label_seen


def _apply_combined_rows(body, values, seen):
    # 공급/전용면적: 84.92㎡ / 59.97㎡
    m = re.search(
        r"공급\s*(?:면적)?\s*[/／]\s*전용\s*(?:면적)?\s*[:：]?\s*"
        r"([\d.]+)\s*(?:㎡|평)?\s*[/／]\s*([\d.]+)\s*(?:㎡|평)?",
        body,
        re.I,
    )
    if m:
        values["공급면적"], values["전용면적"] = m.group(1), m.group(2)
        seen["공급면적"] = seen["전용면적"] = True

    # 해당층/총층: 중층 / 15층 or 8 / 15
    m = re.search(
        r"해당\s*층\s*[/／]\s*총\s*층\s*[:：]?\s*"
        r"(\d+|고층?|중층?|저층?|지하\s*\d*)\s*(?:층)?\s*[/／]\s*(\d+)\s*층?",
        body,
        re.I,
    )
    if m:
        values["해당층"], values["총층"] = m.group(1), m.group(2)
        seen["해당층"] = seen["총층"] = True

    # 방/욕실: 3 / 2
    m = re.search(
        r"방\s*(?:수)?\s*[/／]\s*(?:욕실|화장실)\s*(?:수)?\s*[:：]?\s*"
        r"(\d+)\s*(?:개)?\s*[/／]\s*(\d+)\s*(?:개)?",
        body,
        re.I,
    )
    if m:
        values["방 수"], values["욕실 수"] = m.group(1), m.group(2)
        seen["방 수"] = seen["욕실 수"] = True


def _apply_context_inference(title, body, values, seen):
    whole = f"{title}\n{body}"

    # 거래형태가 제목이나 본문에 명확히 한 종류만 있으면 인정.
    deal_types = set(re.findall(r"매매|전세|월세|분양", whole))
    if not values["거래형태"] and len(deal_types) == 1:
        values["거래형태"] = next(iter(deal_types))

    # 가격 표기: "월세 1000/80", "매매 3억 8천", "전세 4억".
    if not values["가격"]:
        m = re.search(
            r"(?:매매|전세|월세|보증금|분양가?|분양\s*가격)\s*[:：]?\s*"
            r"(\d[\d,.]*(?:\s*억)?(?:\s*\d[\d,.]*\s*만?)?|\d[\d,.]*\s*[/／]\s*\d[\d,.]*)",
            whole,
        )
        if m:
            values["가격"] = m.group(1)

    # 방향과 기준이 같은 문장에 섞여 있는 경우.
    if not values["방향"]:
        m = re.search(r"(?:거실|현관|출입문|주된\s*출입구)?\s*(?:기준)?\s*((?:남서|남동|북서|북동|동|서|남|북)\s*향)", body)
        if m:
            values["방향"] = m.group(1)
    if not values["방향 기준"]:
        m = re.search(r"(거실|현관|출입문|주된\s*출입구|주\s*출입구|안방)\s*(?:기준)?\s*(?:남서|남동|북서|북동|동|서|남|북)\s*향", body)
        if m:
            values["방향 기준"] = m.group(1)

    # 총주차가 1대 이상 적혀 있으면 주차 가능 표기의 보조 근거로 사용.
    if not values["주차 가능 여부"] and values["총 주차대수"]:
        digits = re.sub(r"\D", "", values["총 주차대수"])
        if digits and int(digits) > 0:
            values["주차 가능 여부"] = "가능(총 주차대수 기준)"

    # 건물명은 제목에서도 자주 제공됨.
    building = ""
    m = re.search(r"(?:건물\s*명|단지\s*명)\s*[:：]?\s*([^\n|]{2,60})", body)
    if m:
        building = m.group(1).strip()
    if not building:
        m = re.search(r"([가-힣A-Za-z0-9·\- ]{2,40}(?:아파트|오피스텔|주상복합|빌라|타워|밸리|센터|더스카이))", title)
        if m:
            building = m.group(1).strip()
    values["건물명"] = building

    office = ""
    for pattern in (
        r"([가-힣A-Za-z0-9&·\- ]{2,45}공인중개사사무소)",
        r"([가-힣A-Za-z0-9&·\- ]{2,45}부동산(?:중개)?(?:사무소)?)",
    ):
        m = re.search(pattern, body)
        if m:
            office = m.group(1).strip()
            break
    values["중개사 상호"] = office

    phone = re.search(r"0\d{1,2}[- .]?\d{3,4}[- .]?\d{4}", body)
    values["연락처"] = phone.group(0) if phone else ""

    # Context-inferred values count as valid evidence even without a literal label.
    for key in ("거래형태", "가격", "방향", "방향 기준", "주차 가능 여부"):
        if values.get(key):
            seen[key] = True


def review(title, body, kind="자동", incomplete=False):
    body = _normalize(body)
    title = _normalize(title)

    if kind == "자동":
        combined = f"{title} {body}"
        if re.search(r"아파트|공동주택|빌라|주상복합|오피스텔|다가구|다세대", combined):
            kind = "주거"
        elif re.search(r"공장|상가|지식산업센터|업무시설|사무실|근린생활시설|토지", combined):
            kind = "비주거"
        else:
            kind = "미확정"

    values = {}
    seen = {}
    for key, spec in FIELD_SPECS.items():
        value, label_seen = _labeled_value(body, spec["labels"], spec["value"])
        values[key] = value
        seen[key] = label_seen

    _apply_combined_rows(body, values, seen)
    _apply_context_inference(title, body, values, seen)

    # 블로그 광고 검수에서는 매물 유형과 관계없이 아래 필수항목을 모두 확인한다.
    # 사용자가 지정한 항목 중 하나라도 확인되지 않으면 누락 의심으로 처리한다.
    required = list(REQUIRED_BLOG_FIELDS)

    rows = []
    for key in required:
        value = values.get(key, "")
        if value:
            result = "기재 확인"
        elif seen.get(key):
            result = "값 확인 필요"
        else:
            result = "확인 필요" if incomplete else "누락 의심"
        rows.append({"항목": DISPLAY_NAMES.get(key, key), "기재값": value, "결과": result, "_key": key})

    issues = []

    # Internal consistency checks only when both sides are reliable enough.
    deal = values.get("거래형태", "")
    title_deals = set(re.findall(r"매매|전세|월세|분양", title))
    if deal and len(title_deals) == 1 and deal not in title_deals:
        issues.append(f"거래형태 확인: 본문 {deal} / 제목 {next(iter(title_deals))}")

    # 면적 역전.
    def _num(value):
        m = re.search(r"\d+(?:\.\d+)?", value or "")
        return float(m.group(0)) if m else None

    supply = _num(values.get("공급면적"))
    exclusive = _num(values.get("전용면적"))
    if supply is not None and exclusive is not None and exclusive > supply:
        issues.append("면적 확인: 전용면적이 공급면적보다 큼")

    # 층수 역전은 숫자인 경우만.
    floor = _num(values.get("해당층"))
    total_floor = _num(values.get("총층"))
    if floor is not None and total_floor is not None and floor > total_floor:
        issues.append("층수 확인: 해당층이 총층보다 큼")

    ambiguous = [r["항목"] for r in rows if r["결과"] == "값 확인 필요"]
    missing = [r["항목"] for r in rows if r["결과"] in ("누락 의심", "확인 필요")]
    for row in rows:
        row.pop("_key", None)

    if ambiguous:
        issues.append("값 확인 필요: " + "·".join(ambiguous))

    return rows, issues, missing, kind
