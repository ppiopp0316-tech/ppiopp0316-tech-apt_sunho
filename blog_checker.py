import re
import io
import time
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse
import xml.etree.ElementTree as ET
import requests
from lxml import html
import pandas as pd
import streamlit as st

FIELDS = {
    '소재지': r'소재지|주소',
    '면적': r'전용면적|공급면적|연면적|대지면적|㎡',
    '가격': r'매매가|보증금|월세|전세가|거래금액|가격',
    '거래형태': r'거래\s*형태|거래\s*유형',
    '중개대상물 종류': r'중개대상물\s*종류|매물\s*종류',
    '중개사무소 명칭': r'중개사무소|공인중개사사무소',
    '등록번호': r'등록\s*번호',
    '대표자': r'대표자|대표\s*공인중개사',
    '연락처': r'0\d{1,2}[- ]?\d{3,4}[- ]?\d{4}',
}
BUILDING = {
    '관리비': r'관리비', '층수': r'층수|해당층|총층',
    '입주가능일': r'입주\s*가능|입주일', '사용승인일': r'사용\s*승인|준공일',
    '방 수': r'방\s*수|방\s*/\s*욕실|방\s*\d', '욕실 수': r'욕실|화장실',
    '주차': r'주차', '방향': r'방향|남향|북향|동향|서향',
}

def inspect_text(title, body):
    text = title + '\n' + body
    if not re.search(r'매매|전세|월세|임대|보증금', text):
        return '대상 확인 필요', '매물 광고 여부 확인'
    fields = dict(FIELDS)
    if re.search(r'아파트|오피스텔|빌라|주택', text):
        fields.update(BUILDING)
    missing = [k for k,v in fields.items() if not re.search(v, text)]
    issues = []
    match = re.search(r'거래\s*(?:형태|유형)\s*[:：]?\s*(매매|전세|월세)', body)
    if match and match.group(1) == '매매' and re.search(r'월세', title):
        issues.append('제목 월세 / 거래형태 매매 불일치')
    if missing:
        issues.append('본문 미확인 항목: ' + ', '.join(missing))
    return ('오류 후보' if issues else '본문 확인 완료'), '; '.join(issues)

def get_public(url):
    r = requests.get(url, timeout=(5, 15), allow_redirects=False)
    if r.status_code != 200:
        raise ValueError('HTTP ' + str(r.status_code))
    if len(r.content) > 5_000_000:
        raise ValueError('응답 크기 초과')
    return r.content

def render_blog_checker():
    st.title('🔎 블로그 광고 오류 검출')
    st.caption('공개 RSS 기반 1차 본문 검사 · 법정 위반 확정 판정 아님')
    url = st.text_input('네이버 블로그 주소', 'https://blog.naver.com/jmy_0333')
    period = st.radio('검사 기간', ['RSS 전체 (최근 공개 목록)', '최근 30일', '최근 90일'], horizontal=True)
    st.warning('RSS는 전체 과거 글을 보장하지 않습니다. 이미지 OCR은 아직 연결되지 않아 이미지 속 항목은 확인 필요로 분류합니다.')
    if st.button('검사 시작', type='primary'):
        st.session_state.pop('blog_check_rows', None)
        p = urlparse(url.strip())
        blog_id = p.path.strip('/')
        if p.scheme != 'https' or p.netloc not in ('blog.naver.com','m.blog.naver.com') or not re.fullmatch(r'[A-Za-z0-9_-]{1,50}', blog_id):
            st.error('올바른 네이버 블로그 홈 주소를 입력하세요.')
            return
        try:
            root = ET.fromstring(get_public('https://rss.blog.naver.com/' + blog_id + '.xml'))
        except Exception as e:
            st.error('RSS 접근 실패: ' + str(e))
            return
        rows = []
        items = root.findall('./channel/item')
        if not items:
            st.warning('RSS에서 게시글을 확인하지 못했습니다.')
            return
        progress = st.progress(0)
        for i, item in enumerate(items[:100]):
            title = item.findtext('title', '')
            link = item.findtext('link', '')
            published = item.findtext('pubDate', '')
            if period != 'RSS 전체 (최근 공개 목록)':
                try:
                    d = parsedate_to_datetime(published)
                    if d.tzinfo is None:
                        d = d.replace(tzinfo=timezone.utc)
                    if datetime.now(timezone.utc)-d > timedelta(days=30 if period == '최근 30일' else 90):
                        continue
                except Exception:
                    pass
            path = urlparse(link).path.strip('/').split('/')
            status, issue = '확인 필요', '본문 접근 불가'
            if len(path)==2 and path[0]==blog_id and path[1].isdigit():
                try:
                    doc = html.fromstring(get_public('https://m.blog.naver.com/' + blog_id + '/' + path[1]))
                    nodes = doc.xpath('//*[contains(concat(" ",normalize-space(@class)," ")," se-main-container ") or @id="postViewArea"]')
                    if not nodes:
                        raise ValueError('본문 영역 미확인')
                    body = '\n'.join(nodes[0].xpath('.//text()'))
                    if len(body.strip()) < 20:
                        raise ValueError('본문 텍스트 부족')
                    status, issue = inspect_text(title, body)
                    if nodes[0].xpath('.//img'):
                        status = '확인 필요' if status == '본문 확인 완료' else status
                        issue = (issue + '; ' if issue else '') + '이미지 미검사 (OCR 필요)'
                except Exception as e:
                    issue = '본문 미검사: ' + str(e)
                time.sleep(1)
            rows.append({'게시글':title,'게시일':published,'상태':status,'검토사항':issue,'원문':link})
            progress.progress((i+1)/min(len(items),100))
        st.session_state['blog_check_rows'] = rows
    rows = st.session_state.get('blog_check_rows')
    if rows is not None:
        df = pd.DataFrame(rows)
        if df.empty:
            st.info('선택 기간에 확인된 글이 없습니다.')
            return
        a,b,c = st.columns(3)
        a.metric('확인 목록',len(df))
        b.metric('오류 후보',int((df['상태']=='오류 후보').sum()))
        c.metric('추가 확인',int(df['상태'].str.contains('확인 필요').sum()))
        only = st.checkbox('본문 확인 완료 제외', True)
        show = df[df['상태']!='본문 확인 완료'] if only else df
        st.dataframe(show, hide_index=True, column_config={'원문':st.column_config.LinkColumn('원문')})
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine='openpyxl') as writer:
            safe = show.map(lambda x: "'" + x if isinstance(x,str) and x.startswith(('=','+','-','@')) else x)
            safe.to_excel(writer,index=False)
        st.download_button('엑셀 다운로드',buf.getvalue(),'blog_check.xlsx')
