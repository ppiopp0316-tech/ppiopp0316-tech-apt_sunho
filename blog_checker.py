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
    '건물명': r'건물\s*명|단지\s*명',
    '위치': r'위치|소재지|주소',
    '중개대상물 종류': r'중개대상물\s*종류|매물\s*종류',
    '거래 형태': r'거래\s*형태|거래\s*유형',
    '거래금액': r'매매가|보증금|월세|전세가|거래금액|가격|매매\s*[:：]?\s*\d',
    '공급면적': r'공급\s*(?:/|／)?\s*(?:전용)?\s*면적',
    '전용면적': r'전용\s*면적',
    '해당층': r'해당\s*층',
    '총층': r'총\s*층',
    '입주 가능일': r'입주\s*가능|입주일',
    '방향': r'방향',
    '관리비': r'관리비',
    '화장실 수': r'화장실\s*수|욕실\s*수',
    '주차 가능 여부': r'주차\s*가능|주차\s*여부',
    '총 주차 대수': r'총\s*주차\s*대수|주차\s*대수',
    '행정기관 승인 일자': r'행정기관\s*승인|사용\s*승인|준공일',
    '매물 특징': r'매물\s*특징',
}

def inspect_text(title, body):
    if not re.search(r'매매|전세|월세|임대|보증금', title + '\n' + body):
        return '대상 확인 필요', '매물 광고 여부 확인'
    missing = [k for k,v in FIELDS.items() if not re.search(v, body)]
    issues = []
    match = re.search(r'거래\s*(?:형태|유형)\s*[:：]?\s*(매매|전세|월세)', body)
    if match:
        kinds = set(re.findall(r'매매|전세|월세', title))
        if len(kinds) == 1 and match.group(1) not in kinds:
            issues.append('제목 / 거래형태 불일치 후보')
    area = re.search(r'공급\s*[/／]\s*전용\s*면적\s*[:：]?\s*([\d.]+)\s*(?:㎡|m²|m2)?\s*[/／]\s*([\d.]+)', body)
    if area:
        try:
            if float(area.group(2)) > float(area.group(1)):
                issues.append('전용면적이 공급면적보다 큼')
        except ValueError:
            pass
    floor = re.search(r'해당\s*층\s*[/／]\s*총\s*층\s*[:：]?\s*(\d+)\s*층?\s*[/／]\s*(\d+)', body)
    if floor and int(floor.group(1)) > int(floor.group(2)):
        issues.append('해당층이 총층보다 높음')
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
            safe = show.applymap(lambda x: "'" + x if isinstance(x,str) and x.startswith(('=','+','-','@')) else x)
            safe.to_excel(writer,index=False)
        st.download_button('엑셀 다운로드',buf.getvalue(),'blog_check.xlsx')
