"""FactoryON snapshot and read-only public API lookups; never infer occupancy dates."""
import re
import xml.etree.ElementTree as ET
from urllib.parse import unquote

import pandas as pd
from db_common import KIC_COLUMNS, UNKNOWN, normalize_sido

SOURCE_URL = 'https://www.data.go.kr/data/15117154/fileData.do'
FACTORY_URL = 'https://apis.data.go.kr/B550624/fctryRegistLndpclInfo'
PERMIT_URL = 'https://apis.data.go.kr/1613000/ArchPmsHubService/getApBasisOulnInfo'
BASIS = '2025-06-30'
EXTRA = ['등록회사명', '원천 건축상태', '원천 등록구분', '원천 기준일', '원천 지번주소', '원천 도로명주소', '설치자', '영업우선순위']

def norm(value):
    return re.sub(r'\s+', '', str(value or '')).casefold()

def registry_frame(raw):
    rows = []
    for r in raw.fillna('').to_dict('records'):
        state = r['건축상태'] or '미확인'
        approved = r['등록구분'] == '승인'
        candidate = approved and state != '건축완료'
        status = ('공사 후보 · 원천 ' + state if candidate else '기존 등록 또는 건축완료 · 원천 ' + state)
        row = dict.fromkeys(KIC_COLUMNS, '미확인')
        row.update({'센터명': r['지식산업센터명'], '시도': normalize_sido(r['시도']), '시군구': r['시군구'],
                    '주소': r['공장대표주소(도로명)'] or r['공장대표주소(지번)'],
                    '사업상태': status + ' (' + BASIS + ' 기준, 최신 확인 필요)',
                    '공식출처': '한국산업단지공단 전국지식산업센터현황 (' + BASIS + ')',
                    '출처URL': SOURCE_URL, '검증상태': '추가확인필요',
                    '등록회사명': r['회사명'], '원천 건축상태': state, '원천 등록구분': r['등록구분'],
                    '원천 기준일': BASIS, '원천 지번주소': r['공장대표주소(지번)'],
                    '원천 도로명주소': r['공장대표주소(도로명)'], '설치자': r['설치자'],
                    '영업우선순위': {'건축중': 1, '미착공': 2}.get(state, 3) if candidate else 9})
        rows.append(row)
    return pd.DataFrame(rows, columns=KIC_COLUMNS + EXTRA)

ALIASES = {
    '일산 수프림 더 브릭스타워': '일산 슈프림 더 브릭스타워',
    '지축동 지식산업센터(가명)': '고양지축 B2-1BL 지식산업센터(가칭)',
    '학장역 지식산업센터': '점프 타워 3차',
}

def merge_registry(curated, registry):
    curated = curated.copy().reset_index(drop=True)
    registry = registry.copy().reset_index(drop=True)
    # pandas 3 uses a strict string dtype for columns initialized with ''.
    # Curated rows are always priority 0; never copy a numeric rank into a text column.
    text_columns = [c for c in EXTRA if c != '영업우선순위']
    for c in text_columns:
        if c not in curated:
            curated[c] = ''
    curated['영업우선순위'] = pd.Series(0, index=curated.index, dtype='int64')
    registry['영업우선순위'] = pd.to_numeric(registry['영업우선순위'], errors='coerce').fillna(9).astype('int64')
    consumed = set()
    for i, row in curated.iterrows():
        name = norm(ALIASES.get(row['센터명'], row['센터명']))
        addr = norm(row['주소'])
        matches = []
        for j, raw in registry.iterrows():
            if j in consumed or norm(raw['센터명']) != name or raw['시도'] != row['시도']:
                continue
            addresses = [norm(raw[c]) for c in ('주소', '원천 지번주소', '원천 도로명주소')]
            # Curated name aliases require the same address (including a common exact parcel prefix).
            if (any(a and addr and (a == addr or (min(len(a), len(addr)) >= 12 and (a.startswith(addr) or addr.startswith(a)))) for a in addresses)
                or (row['센터명'] == '학장역 지식산업센터' and norm(raw['원천 지번주소']).startswith(norm('부산광역시 사상구 학장동 730-5')) and '점프사상' in raw['등록회사명'] and '점프사상' in row['시행사'])):
                matches.append(j)
        if len(matches) == 1:
            j = matches[0]
            consumed.add(j)
            for c in text_columns:
                curated.at[i, c] = registry.at[j, c]
    result = pd.concat([curated, registry.drop(index=list(consumed))], ignore_index=True)
    result['영업우선순위'] = pd.to_numeric(result['영업우선순위'], errors='coerce').fillna(9).astype('int64')
    return result.drop_duplicates(['센터명', '주소'], keep='first').reset_index(drop=True)

class APIError(Exception):
    pass

def _xml_value(node):
    if not len(node):
        return node.text or ''
    data = {}
    for child in node:
        v = _xml_value(child)
        if child.tag in data:
            if not isinstance(data[child.tag], list):
                data[child.tag] = [data[child.tag]]
            data[child.tag].append(v)
        else:
            data[child.tag] = v
    return data

def parse_response(response):
    if response.status_code != 200:
        raise APIError(f'HTTP {response.status_code} · 승인 및 인증키 확인 필요')
    try:
        try:
            payload = response.json()
        except ValueError:
            payload = _xml_value(ET.fromstring(response.content))
        if not isinstance(payload, dict):
            raise ValueError
        root = payload.get('response', payload)
        if not isinstance(root, dict):
            raise ValueError
        header = root.get('header', root.get('cmmMsgHeader', {}))
        if not isinstance(header, dict):
            raise ValueError
        code = str(header.get('resultCode', header.get('returnReasonCode', root.get('resultCode', ''))))
        if code not in ('00', '0'):
            raise APIError('API 응답 오류' + (f' (코드 {code})' if re.fullmatch(r'\d{1,4}', code) else '') + ' · 승인 및 조회조건 확인 필요')
        body = root.get('body', root)
        if not isinstance(body, dict):
            raise ValueError
        items = body.get('items', {})
        records = items.get('item', []) if isinstance(items, dict) else items or []
        if isinstance(records, dict):
            records = [records]
        elif not isinstance(records, list):
            records = []
        if not all(isinstance(item, dict) for item in records):
            raise ValueError
        return records, int(body.get('totalCount') or len(records))
    except (ValueError, TypeError, ET.ParseError, AttributeError):
        raise APIError('API 응답 형식을 확인할 수 없습니다.') from None

def request_api(url, key, params, get=None):
    if not key:
        raise APIError('서버 공공데이터 인증키가 등록되지 않았습니다.')
    import requests
    try:
        response = (get or requests.get)(url, params={**params, 'serviceKey': unquote(key)}, timeout=(5, 20))
    except requests.RequestException:
        raise APIError('API 연결 실패 또는 응답 지연') from None
    return parse_response(response)

def lookup_factory(key, company, address='', page=1, get=None):
    if not company.strip():
        raise APIError('회사명을 입력하세요.')
    params = {'cmpnyNm': company.strip(), 'type': 'JSON', 'pageNo': page, 'numOfRows': 50}
    if address.strip():
        params['adres'] = address.strip()
    return request_api(FACTORY_URL, key, params, get)

def lookup_permit(key, sigungu, bjdong, bun='', ji='', plat='0', page=1, get=None):
    if not re.fullmatch(r'\d{5}', sigungu) or not re.fullmatch(r'\d{5}', bjdong):
        raise APIError('시군구·법정동 코드를 각각 5자리로 입력하세요.')
    if any(v and not re.fullmatch(r'\d{1,4}', v) for v in (bun, ji)) or plat not in ('0', '1', '2'):
        raise APIError('번지와 대지 구분을 확인하세요.')
    params = {'sigunguCd': sigungu, 'bjdongCd': bjdong, 'platGbCd': plat,
              '_type': 'json', 'pageNo': page, 'numOfRows': 50}
    if bun:
        params.update(bun=bun.zfill(4), ji=(ji or '0').zfill(4))
    return request_api(PERMIT_URL, key, params, get)
