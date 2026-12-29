"""Shared, side-effect-free rules for Streamlit and the private Sites view."""
import calendar
import datetime as dt
import re
from urllib.parse import quote


SIDO_ALIASES = {
    '서울': '서울특별시', '부산': '부산광역시', '대구': '대구광역시',
    '인천': '인천광역시', '광주': '광주광역시', '대전': '대전광역시',
    '울산': '울산광역시', '세종': '세종특별자치시', '경기': '경기도',
    '강원': '강원특별자치도', '강원도': '강원특별자치도',
    '충북': '충청북도', '충남': '충청남도', '전북': '전북특별자치도',
    '전라북도': '전북특별자치도', '전남': '전라남도',
    '경북': '경상북도', '경남': '경상남도', '제주': '제주특별자치도',
    '제주도': '제주특별자치도',
}
SIDOS = ['서울특별시', '부산광역시', '대구광역시', '인천광역시', '광주광역시',
         '대전광역시', '울산광역시', '세종특별자치시', '경기도', '강원특별자치도',
         '충청북도', '충청남도', '전북특별자치도', '전라남도', '경상북도',
         '경상남도', '제주특별자치도', '전남광주통합특별시']
UNKNOWN = {'', '미확인', '확인중', '미정', '-', 'nan', 'None', 'NaT'}
KIC_COLUMNS = ['센터명', '시도', '시군구', '주소', '사업상태', '허가일', '착공일',
               '준공예정일', '사용승인일', '입주시작일', '시행사', '시공사', '연락처',
               '공식출처', '출처URL', '최근확인', '검증상태']


def normalize_sido(value):
    value = str(value or '').strip()
    return SIDO_ALIASES.get(value, value)


def date_bounds(value):
    """Retain month precision; do not turn an unknown day into a claimed first day."""
    value = str(value or '').strip()
    if value in UNKNOWN:
        return None
    if re.fullmatch(r'\d{4}-\d{2}', value):
        year, month = map(int, value.split('-'))
        return dt.date(year, month, 1), dt.date(year, month, calendar.monthrange(year, month)[1])
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise ValueError('YYYY-MM 또는 YYYY-MM-DD 형식이 필요합니다.')
    day = dt.date.fromisoformat(value)
    return day, day


def add_months(day, months):
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    month += 1
    return dt.date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def classify_kic(row, today=None):
    today = today or dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()
    end = add_months(today, 12)
    def bounds(col):
        try:
            return date_bounds(row.get(col, ''))
        except ValueError:
            return None
    move, completion, approved = (bounds(c) for c in ('입주시작일', '준공예정일', '사용승인일'))
    def overlaps(pair):
        return pair is not None and pair[1] >= today and pair[0] <= end
    if move:
        return '입주 예정' if overlaps(move) else '기간 외·완료'
    if re.search('입주완료|준공완료|사용승인완료', str(row.get('사업상태', ''))):
        return '기간 외·완료'
    if approved and approved[1] < today:
        return '기간 외·완료'
    if completion:
        return '준공 예정 · 입주일 미확인' if overlaps(completion) else '기간 외·완료'
    if re.search('공사|착공|건설|허가', str(row.get('사업상태', ''))):
        return '공사 중 · 일정 미확인'
    return '기간 외·완료'


def prepare_kic(frame, today=None):
    import pandas as pd
    frame = frame.copy()
    for column in KIC_COLUMNS:
        if column not in frame:
            frame[column] = ''
    frame = frame[KIC_COLUMNS].fillna('')
    frame['시도'] = frame['시도'].map(normalize_sido)
    frame['구분'] = frame.apply(lambda row: classify_kic(row, today), axis=1) if len(frame) else pd.Series(dtype=str)
    for column in ('입주시작일', '준공예정일'):
        frame[column + '_dt'] = pd.to_datetime(frame[column], errors='coerce', format='mixed')
    frame['일정월'] = frame['입주시작일'].where(~frame['입주시작일'].isin(UNKNOWN), frame['준공예정일']).str[:7]
    return frame


# The dashboard targets private for-sale apartments. Keep raw source files intact.
_NONPRIVATE_HOUSING = re.compile(r'공공(?:주택|분양|임대)|국민(?:주택|분양|임대)|임대|행복주택|장기전세|영구임대|고령자(?:복지|주택)?|일자리연계|뉴스테이|신혼희망타운|뉴:?홈|분양전환|토지임대부', re.I)
_HOUSING_TYPE_FIELDS = ["주택유형","주택구분","공급유형","분양구분","HOUSE_DTL_SECD_NM","HOUSE_SECD_NM","RENT_SECD_NM"]
def is_excluded_apartment(row):
    """Use original notice, explicit type and public-supply source, not the site address."""
    def compact(value):
        return re.sub(r'\s+', '', str(value or ''))
    if compact(row.get('출처', '')) == 'LH청약플러스':
        return True
    for field in ('단지명', '원공고단지명', *_HOUSING_TYPE_FIELDS):
        value = compact(row.get(field, ''))
        if _NONPRIVATE_HOUSING.search(value):
            return True
        if field in _HOUSING_TYPE_FIELDS and re.match(r'^(?:국민|공공|임대|행복|영구)(?:$|[\(\[/·,])', value):
            return True
        if field in ('단지명', '원공고단지명') and re.search(r'[\(\[]\s*(?:국민|공공|행복|일자리)\s*[\)\]]', value):
            return True
    return False


def exclude_nonprivate_apartments(frame):
    if frame.empty:
        return frame.copy()
    return frame.loc[~frame.fillna('').apply(is_excluded_apartment, axis=1)].copy()


def filter_apartments(frame, sido='전체', year='전체', month='전체', minimum=300, keyword=''):
    import pandas as pd
    frame = exclude_nonprivate_apartments(frame)
    out = frame[pd.to_numeric(frame['세대수'], errors='coerce').fillna(0) >= minimum].copy()
    if sido != '전체':
        out = out[out['시도'].map(normalize_sido).eq(normalize_sido(sido))]
    if year != '전체':
        out = out[out['입주예정월'].str[:4].eq(str(year))]
    if month != '전체':
        out = out[out['입주예정월'].str[5:7].eq(str(month).zfill(2))]
    if keyword.strip():
        out = out[out[['단지명', '주소', '시공사']].fillna('').astype(str).apply(
            lambda c: c.str.contains(keyword.strip(), case=False, regex=False)).any(axis=1)]
    return out


def naver_search_url(name, sido='', sigungu=''):
    # Npay /search?query= redirects to an unrelated default map. Until a
    # complex ID is verified, use an actual location search with both region
    # and name. Never guess a complex ID or a map centre.
    def clean(value):
        s = str(value if value is not None else '').strip()
        return '' if s.lower() in ('nan', 'none', '<na>', 'nat', '-') else s
    name, sido, sigungu = clean(name), clean(sido), clean(sigungu)
    # Remove public-notice parcel/block codes only from the search term.
    # Keep district numbers, real apartment phases and complex numbers.
    block = r'(?<![A-Za-z0-9])(?:[A-Za-z]{1,3}\s*[-–]?\s*)?\d+(?:\s*[-–]\s*\d+)*[A-Za-z]?\s*(?:블록|블럭|block|bl)(?![A-Za-z0-9])|(?<![A-Za-z0-9])[A-Za-z]\s*(?:블록|블럭|block)(?![A-Za-z0-9])'
    name = re.sub(r'[\(\[]\s*(?:' + block + r')\s*[\)\]]', ' ', name, flags=re.I)
    name = re.sub(block, ' ', name, flags=re.I)
    # Confirmed display/search alias; do not remove every 지구 (some names need it).
    name = re.sub(r'^이천(?:시)?\s*진암지구\s*(?=우방\s*아이유쉘\s*메가하이브)', '이천 ', name)
    name = re.sub(r'\s+', ' ', name).strip()
    # When a unique city name already starts the apartment name, avoid
    # repeating the location (e.g. 화성시 화성 봉담2지구).
    city = sigungu[:-1] if sigungu.endswith('시') and ' ' not in sigungu else ''
    if city and city != '광주' and re.match(re.escape(city) + r'(?=\s|$)', name):
        query = name
    else:
        query = ' '.join(dict.fromkeys(filter(None, (sido, sigungu, name))))
    return 'https://map.naver.com/p/search/' + quote(query, safe='')


def naver_broker_search_url(name, sido='', sigungu=''):
    # For unregistered/future complexes, search actual broker businesses
    # instead of sending the user to an unrelated Npay map centre.
    return naver_search_url(name, sido, sigungu) + '%20' + quote('부동산', safe='')


def naver_link_label(url):
    return '주변 중개업소 검색' if str(url).startswith('https://map.naver.com/p/search/') else '네이버 부동산 중개 지도'


def _valid_korea_coord(lat, lon):
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    return (lat, lon) if 33 <= lat <= 39.5 and 124 <= lon <= 132 else None


def naver_broker_map_url(lat, lon):
    """Encode verified WGS84 coordinates for Npay map with broker pins on."""
    coord = _valid_korea_coord(lat, lon)
    if coord is None:
        return ''
    alphabet = '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'
    def encode(value):
        number = round((value + 200) * 10_000_000)
        result = ''
        while number:
            number, rem = divmod(number, 62)
            result = alphabet[rem] + result
        return result or '0'
    lat, lon = coord
    return ('https://fin.land.naver.com/map?center=' + encode(lon) + '-' + encode(lat)
            + '&zoom=17&tradeTypes=A1&realEstateTypes=A05-A06-A07-C02-C03-E03-D02-A01&showRealtors=true')


def _exact_address_keys(value):
    # Use a full city + numbered road or lot, never merely a town or district.
    keys = set()
    for road in (True, False):
        base, _, _ = _broker_address_parts(value, road)
        if base and base.split()[0] in SIDOS and len(base.split()) >= 4:
            keys.add(base)
    return keys


def build_broker_coordinate_index(rows):
    """Index public broker coordinates by exact numbered address."""
    from collections import defaultdict
    from statistics import median
    grouped = defaultdict(set)
    for row in rows:
        coord = _valid_korea_coord(row.get('위도'), row.get('경도'))
        if coord is None:
            continue
        for col in ('소재지도로명주소', '소재지지번주소'):
            for key in _exact_address_keys(row.get(col, '')):
                grouped[key].add(coord)
    result = {}
    for key, coords in grouped.items():
        lats, lons = zip(*coords)
        # Conflicting coordinates must not be used to generate a direct URL.
        if max(lats) - min(lats) <= .003 and max(lons) - min(lons) <= .003:
            result[key] = (median(lats), median(lons))
    return result


def exact_broker_map_url(address, index):
    coords = [index[key] for key in _exact_address_keys(address) if key in index]
    if not coords:
        return ''
    if max(c[0] for c in coords) - min(c[0] for c in coords) > .003 or max(c[1] for c in coords) - min(c[1] for c in coords) > .003:
        return ''
    return naver_broker_map_url(*coords[0])


# Match explicit road/lot numbers and office-unit notation. Never group an
# entire street, neighbourhood or entries without an identified room.
_BROKER_ROOM = re.compile(r'(?<![A-Za-z0-9-])(?:제\s*)?((?:[A-Za-z]-?)?\d{1,5}(?:-\d{1,4})?)\s*호(?![가-힣A-Za-z0-9])', re.I)
_BROKER_ROAD = re.compile(r'^(.+?(?:대로|로|길))\s+(\d+(?:-\d+)?)(?=$|[\s,(])')
_BROKER_LOT = re.compile(r'^(.+?(?:동|읍|면|리|가))\s+(산\s*)?(\d+(?:-\d+)?)(?=$|[\s,(])')
_BROKER_BLOCK = re.compile(r'(?<![가-힣A-Za-z0-9])((?:상가\s*)?(?:[A-Za-z]?\d+|[A-Za-z])|상가|판매시설|근린생활시설(?:-\d+)?(?:\([^)]*\))?)\s*동(?=$|[\s,()]|(?:제\s*)?[A-Za-z]?\d{1,5}\s*호)', re.I)


def _broker_address_parts(value, road):
    value = re.sub(r'\s+', ' ', str(value or '').strip())
    first, sep, tail = value.partition(' ')
    value = normalize_sido(first) + sep + tail
    match = (_BROKER_ROAD if road else _BROKER_LOT).match(value)
    if not match:
        return '', '', ''
    if road:
        base = f'{match[1]} {match[2]}'
    else:
        base = f'{match[1]} {"산 " if match[2] else ""}{match[3]}'
    detail = value[match.end():]
    rooms = set(re.sub(r'^([A-Z])-', r'\1', r.upper()) for r in _BROKER_ROOM.findall(detail))
    # Multiple room numbers in one address cannot count as multiple offices.
    room = next(iter(rooms)) if len(rooms) == 1 else ''
    blocks = set(re.sub(r'\s+', '', b.upper()) + '동' for b in _BROKER_BLOCK.findall(detail))
    block = next(iter(blocks)) if len(blocks) == 1 else ''
    if len(blocks) > 1:
        return '', '', ''
    return base, block, room


def broker_building_address(road, lot):
    """Return (identifiable building address, explicit room) or ('', '')."""
    road_base, road_block, road_room = _broker_address_parts(road, True)
    lot_base, lot_block, lot_room = _broker_address_parts(lot, False)
    if road_room and lot_room and road_room != lot_room:
        return '', ''
    if road_block and lot_block and road_block != lot_block:
        return '', ''
    base = road_base or lot_base
    block = road_block or lot_block
    room = road_room or lot_room
    if not base or not room:
        return '', ''
    return f'{base} {block}'.strip(), room + '호'


def group_broker_buildings(recent, min_count=2):
    """Only match distinct registered offices in at least two explicit rooms."""
    import pandas as pd
    columns = ['건물주소', '시도', '신규업체수', '서로다른호수', '호수목록', '최근개업일']
    if recent.empty:
        return pd.DataFrame(columns=columns), recent.assign(건물주소='', 호수='')
    work = recent.copy()
    address_parts = [
        broker_building_address(road, lot) for road, lot in zip(
            work['소재지도로명주소'].fillna(''), work['소재지지번주소'].fillna(''))
    ]
    work[['건물주소', '호수']] = pd.DataFrame(address_parts, index=work.index)
    work = work[work['건물주소'].ne('') & work['호수'].ne('')].copy()
    registered = work['개설등록번호'].fillna('').astype(str).str.strip()
    names = work['중개사무소명'].fillna('').astype(str).str.replace(r'\s+', '', regex=True)
    work['_office_identity'] = registered.where(registered.ne(''), 'NAME:' + names)
    work = work.sort_values('개설등록일자_dt', ascending=False).drop_duplicates(
        ['건물주소', '_office_identity'], keep='first')
    if work.empty:
        return pd.DataFrame(columns=columns), work.drop(columns='_office_identity')
    summary = work.groupby('건물주소', as_index=False).agg(
        시도=('시도', 'first'),
        신규업체수=('_office_identity', 'nunique'),
        서로다른호수=('호수', 'nunique'),
        호수목록=('호수', lambda values: ', '.join(sorted(set(values)))),
        최근개업일=('개설등록일자_dt', 'max'),
    )
    threshold = max(2, int(min_count))
    summary = summary[(summary['신규업체수'] >= threshold) &
                      (summary['서로다른호수'] >= threshold)].copy()
    summary['최근개업일'] = summary['최근개업일'].dt.strftime('%Y-%m-%d')
    summary = summary.sort_values(['서로다른호수', '신규업체수', '최근개업일', '건물주소'],
                                  ascending=[False, False, False, True])
    details = work[work['건물주소'].isin(summary['건물주소'])].drop(columns='_office_identity')
    return summary[columns], details


def group_broker_address_clusters(recent, min_count=2):
    """Match all distinct new offices at a road/lot address, even without a room.

    A lot-only address is linked to a road address only when the paired source
    records identify an unambiguous one-to-one mapping. Never merge a whole road.
    """
    import pandas as pd
    columns = ['건물주소', '시도', '신규업체수', '서로다른호수', '호수미확인업체수', '호수목록', '최근개업일']
    if recent.empty:
        return pd.DataFrame(columns=columns), recent.assign(건물주소='', 호수='')
    work = recent.copy()
    road_parts = [_broker_address_parts(v, True) for v in work['소재지도로명주소'].fillna('')]
    lot_parts = [_broker_address_parts(v, False) for v in work['소재지지번주소'].fillna('')]
    lot_roads, road_lots = {}, {}
    for (road, _, _), (lot, _, _) in zip(road_parts, lot_parts):
        if road and lot:
            lot_roads.setdefault(lot, set()).add(road)
            road_lots.setdefault(road, set()).add(lot)
    crosswalk = {lot: next(iter(roads)) for lot, roads in lot_roads.items()
                 if len(roads) == 1 and len(road_lots[next(iter(roads))]) == 1}
    addresses, rooms = [], []
    for (road, rb, rr), (lot, lb, lr) in zip(road_parts, lot_parts):
        addresses.append(road or crosswalk.get(lot, lot))
        conflict = (rr and lr and rr != lr) or (rb and lb and rb != lb)
        room = rr or lr
        block = rb or lb
        rooms.append(f'{block} {room}호'.strip() if room and not conflict else '')
    work['건물주소'], work['호수'] = addresses, rooms
    work = work[work['건물주소'].ne('')].copy()
    registered = work['개설등록번호'].fillna('').astype(str).str.replace(r'\\s+', '', regex=True)
    names = work['중개사무소명'].fillna('').astype(str).str.replace(r'\\s+', '', regex=True)
    work = work[registered.ne('') | names.ne('')].copy()
    registered, names = registered.loc[work.index], names.loc[work.index]
    work['_office_identity'] = registered.where(registered.ne(''), 'NAME:' + names)
    work['시도'] = work['건물주소'].str.split().str[0].map(normalize_sido)
    work = work.sort_values('개설등록일자_dt', ascending=False).drop_duplicates(
        ['건물주소', '_office_identity'], keep='first')
    if work.empty:
        return pd.DataFrame(columns=columns), work.drop(columns='_office_identity')
    summary = work.groupby('건물주소', as_index=False).agg(
        시도=('시도', 'first'), 신규업체수=('_office_identity', 'nunique'),
        서로다른호수=('호수', lambda values: values[values.ne('')].nunique()),
        호수미확인업체수=('호수', lambda values: int(values.eq('').sum())),
        호수목록=('호수', lambda values: ', '.join(sorted(set(values) - {''}))),
        최근개업일=('개설등록일자_dt', 'max'),
    )
    summary = summary[summary['신규업체수'] >= max(2, int(min_count))].copy()
    summary['최근개업일'] = summary['최근개업일'].dt.strftime('%Y-%m-%d')
    summary = summary.sort_values(['신규업체수', '최근개업일', '건물주소'], ascending=[False, False, True])
    details = work[work['건물주소'].isin(summary['건물주소'])].drop(columns='_office_identity')
    return summary[columns], details


def broker_related_building_names(details, catalogs=(), verified=None):
    """Resolve names by verified address, exact catalog address, or explicit source name.

    Address groups remain unchanged; unknown or ambiguous matches are not guessed.
    A name on one office's source address can identify the entire address group.
    """
    from collections import defaultdict
    def keys(value):
        # Permit the common parcel-number suffix in official apartment notices.
        value = re.sub(r'(?<=\d)\s*번지(?=$|\s|[,()])', '', str(value or ''))
        return {base for road in (True, False)
                if (base := _broker_address_parts(value, road)[0])
                and base.split()[0] in SIDOS}

    def explicit_name(value):
        for match in re.finditer(r'\(([^()]*)\)', str(value or '')):
            parts = [p.strip() for p in match[1].split(',')]
            if len(parts) < 2:
                continue
            name = parts[-1]
            if re.search(r'아파트|지식산업센터|아이파크|IPARK|자이|래미안|푸르지오|힐스테이트|롯데캐슬|더샵|포레나|해링턴|위브|e편한세상|센트럴|테크노|비즈밸리', name, re.I):
                return name
        return ''

    lookup = defaultdict(set)
    for catalog in catalogs:
        for row in catalog.fillna('').to_dict('records'):
            name = str(row.get('단지명') or row.get('센터명') or '').strip()
            if name in UNKNOWN:
                continue
            for key in keys(row.get('주소', '')):
                lookup[key].add(name)

    result = {}
    for address, group in details.groupby('건물주소', sort=False):
        base_keys = keys(address)
        raw_names = set()
        for row in group.fillna('').to_dict('records'):
            for col in ('소재지도로명주소', '소재지지번주소'):
                value = row.get(col, '')
                base_keys.update(keys(value))
                if name := explicit_name(value):
                    raw_names.add(name)
        overrides = {verified[key] for key in base_keys if verified and key in verified}
        candidates = set().union(*(lookup[key] for key in base_keys))
        # The curated mapping records the basis for each exact address or
        # explicitly labelled related complex; source building names take
        # precedence over catalog entries when no curated mapping exists.
        names = overrides or raw_names or candidates
        result[address] = next(iter(names)) if len(names) == 1 else '관련 단지 미확인'
    return result
