"""Collect validated nationwide active broker offices from VWorld; never overwrite the existing standard DB."""
import gzip
import io
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
import requests
from refresh_broker import make_session, latest_date, validate_snapshot

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / 'broker_vworld.csv.gz'
META = ROOT / 'broker_vworld_meta.json'
BASE = ROOT / 'broker_offices.csv.gz'
URL = 'https://api.vworld.kr/ned/data/getEBOfficeInfo'
DOMAIN = 'https://apt-sunho.onrender.com'
# Live API verified on 2026-12-30: codes 29 and 46 return zero;
# code 12 returns 5,403. Keep the API's 16 nonempty regional partitions.
REGIONS = ('11','12','26','27','28','30','31','36','41','43','44','47','48','50','51','52')
PAGE_SIZE = 1000

def parse_page(payload):
    # The live service returns EDOffices for successful data and response for
    # empty results or errors. Retain EBOffices for older response variants.
    body = None
    if isinstance(payload, dict):
        for name in ('EDOffices', 'EBOffices', 'response'):
            if isinstance(payload.get(name), dict):
                body = payload[name]
                break
    if body is None:
        raise RuntimeError('VWorld 응답 구조 누락')
    error = body.get('error')
    code = str(body.get('resultCode') or '').strip()
    if isinstance(error, dict):
        code = str(error.get('code') or code).strip()
    if error or code not in ('','0','00','000','SUCCESS'):
        # Only a restricted error identifier is safe to log (never the URL/key).
        safe_code = code if re.fullmatch(r'[A-Z_]{2,64}|[0-9]{1,8}', code) else 'UNKNOWN'
        raise RuntimeError(f'VWorld API 오류 응답 ({safe_code})')
    total = int(body['totalCount'])
    fields = body.get('field') or []
    if isinstance(fields, dict):
        fields = [fields]
    if total < 0 or not isinstance(fields, list) or any(not isinstance(x,dict) for x in fields):
        raise RuntimeError('VWorld 응답 형식 오류')
    return total, fields

def request_page(session, key, region, page):
    try:
        response = session.get(URL, params={'key':key,'domain':DOMAIN,'ldCode':region,
            'format':'json','numOfRows':PAGE_SIZE,'pageNo':page}, timeout=(15,45))
        response.raise_for_status()
        payload = response.json()
        return parse_page(payload)
    except requests.HTTPError as exc:
        raise RuntimeError(f'VWorld {region} / {page} HTTP {exc.response.status_code}') from None
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError(f'VWorld {region} / {page} {type(exc).__name__}') from None

def fetch_region(session, key, region):
    total, batch = request_page(session,key,region,1)
    if total <= 0 or not batch:
        raise RuntimeError(f'VWorld {region} 지역 자료 없음')
    rows = list(batch)
    for page in range(2, 2001):
        if len(rows) >= total:
            break
        count, batch = request_page(session,key,region,page)
        if count != total or not batch:
            raise RuntimeError(f'VWorld {region} 페이지 건수 불일치')
        rows.extend(batch)
    if len(rows) != total or len({json.dumps(r,sort_keys=True,ensure_ascii=False) for r in rows}) < total * .98:
        raise RuntimeError(f'VWorld {region} 누락 또는 페이지 반복')
    if any(not str(r.get('ldCode','')).startswith(region) for r in rows):
        raise RuntimeError(f'VWorld {region} 지역코드 불일치')
    return rows

def normalize(rows):
    raw = pd.DataFrame(rows).fillna('')
    required = {'jurirno','bsnmCmpnm','registDe','sttusSeCodeNm','rdnmadr','lastUpdtDt','ldCode'}
    if not required.issubset(raw.columns):
        raise RuntimeError('VWorld 필수 필드 누락')
    raw = raw[raw['sttusSeCodeNm'].astype(str).str.strip().eq('영업중')].copy()
    fields = {'jurirno':'개설등록번호','bsnmCmpnm':'중개사무소명','registDe':'개설등록일자',
        'sttusSeCodeNm':'영업상태','rdnmadr':'소재지도로명주소','mnmadr':'소재지지번주소',
        'lastUpdtDt':'데이터기준일자','brkrNm':'대표자명','telnoList':'전화번호','ldCode':'지역코드'}
    for col in fields:
        if col not in raw:
            raw[col] = ''
    out = raw[list(fields)].rename(columns=fields).astype(str)
    for col in out:
        out[col] = out[col].str.strip()
    if (out['개설등록번호'].eq('') | out['중개사무소명'].eq('') |
        (out['소재지도로명주소'].eq('') & out['소재지지번주소'].eq(''))).mean() > .01:
        raise RuntimeError('VWorld 필수 값 누락률 1% 초과')
    out = out[out['개설등록번호'].ne('') & out['중개사무소명'].ne('') &
        (out['소재지도로명주소'].ne('') | out['소재지지번주소'].ne(''))]
    out = out.sort_values('데이터기준일자').drop_duplicates(
        ['지역코드','개설등록번호','중개사무소명','소재지도로명주소','소재지지번주소'],keep='last')
    for col in ('위도','경도','개업공인중개사종별구분'):
        out[col] = ''
    return out

def enrich(frame, baseline):
    """Copy only existing public business fields for unambiguous exact registration+name+address matches."""
    cols = ['개설등록번호','중개사무소명','소재지도로명주소']
    def ids(df):
        return df[cols].fillna('').astype(str).apply(lambda col: col.str.replace(r'\s+','',regex=True))
    a, b = ids(frame), ids(baseline)
    left = a.agg('|'.join,axis=1)
    right = b.agg('|'.join,axis=1)
    bidx = baseline.assign(_id=right).loc[~right.duplicated(keep=False) & b['소재지도로명주소'].ne('')].set_index('_id')
    for col in ('전화번호','위도','경도','개업공인중개사종별구분'):
        if col in bidx:
            values = left.map(bidx[col]).fillna('')
            frame[col] = frame[col].where(frame[col].ne(''),values)
    return frame

def main():
    key = os.environ.get('VWORLD_API_KEY','').strip()
    if not key:
        raise RuntimeError('VWORLD_API_KEY 미등록')
    rows, counts = [], {}
    session = make_session()
    for region in REGIONS:
        batch = fetch_region(session,key,region)
        counts[region] = len(batch)
        rows.extend(batch)
        print(f'지역 {region}: {len(batch):,}건',flush=True)
    out = normalize(rows)
    baseline = pd.read_csv(BASE,dtype=str,encoding='utf-8-sig',keep_default_na=False)
    if len(out) < max(50000, len(baseline)*.90):
        raise RuntimeError('전국 영업중 사무소 수가 안전 기준 미달')
    if set(out['지역코드'].str[:2]) != set(REGIONS):
        raise RuntimeError('16개 유효 API 지역코드 영업중 데이터 확인 실패')
    out = enrich(out,baseline)
    validate_snapshot(baseline,out)
    if OUTPUT.exists():
        previous = pd.read_csv(OUTPUT,dtype=str,encoding='utf-8-sig',keep_default_na=False)
        validate_snapshot(previous,out)
    meta = {'source':'국토교통부 브이월드 부동산중개업사무소정보',
        'url':URL,'retrieved_at':datetime.now(timezone.utc).isoformat(),
        'raw_rows':len(out),'api_total_count':len(rows),'region_counts':counts,
        'latest_registration_date':latest_date(out,'개설등록일자'),
        'latest_source_date':latest_date(out,'데이터기준일자'),'coverage':'16개 유효 API 지역코드 영업중'}
    if not meta['latest_registration_date'] or not meta['latest_source_date']:
        raise RuntimeError('등록일 또는 기준일 확인 실패')
    tmp = OUTPUT.with_suffix('.tmp')
    tmpmeta = META.with_suffix('.tmp')
    tmp.write_bytes(gzip.compress(out.to_csv(index=False).encode('utf-8-sig'),mtime=0))
    tmpmeta.write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
    tmp.replace(OUTPUT)
    tmpmeta.replace(META)
    print(f'검증 완료: 영업중 {len(out):,}건, 최신 등록일 {meta["latest_registration_date"]}, 원천 기준일 {meta["latest_source_date"]}')

if __name__ == '__main__':
    main()
