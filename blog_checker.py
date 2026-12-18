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
            issues.append('거래형태 불일치')
    area = re.search(r'공급\s*[/／]\s*전용\s*면적\s*[:：]?\s*([\d.]+)\s*(?:㎡|m²|m2)?\s*[/／]\s*([\d.]+)', body)
    if area:
        try:
            if float(area.group(2)) > float(area.group(1)):
                issues.append('면적 오류')
        except ValueError:
            pass
    floor = re.search(r'해당\s*층\s*[/／]\s*총\s*층\s*[:：]?\s*(\d+)\s*층?\s*[/／]\s*(\d+)', body)
    if floor and int(floor.group(1)) > int(floor.group(2)):
        issues.append('층수 오류')
    if missing:
        issues.append('누락 의심: ' + '·'.join(missing))
    return ('오류 후보' if issues else '본문 확인 완료'), '; '.join(issues)

def get_public(url):
    r = requests.get(url, timeout=(5, 15), allow_redirects=False)
    if r.status_code != 200:
        raise ValueError('HTTP ' + str(r.status_code))
    if len(r.content) > 5_000_000:
        raise ValueError('응답 크기 초과')
    return r.content

@st.cache_resource
def get_ocr_reader():
    import easyocr
    return easyocr.Reader(['ko', 'en'], gpu=False, verbose=False)

def inspect_images(nodes):
    from urllib.parse import urlsplit
    from PIL import Image
    import numpy as np
    images = nodes.xpath('.//img')
    urls = []
    failed = 0
    for img in images:
        src = img.get('data-src') or img.get('data-lazy-src') or img.get('src') or ''
        if src.startswith('//'):
            src = 'https:' + src
        p = urlsplit(src)
        if p.scheme != 'https' or p.netloc not in ('postfiles.pstatic.net','blogfiles.pstatic.net','mblogthumb-phinf.pstatic.net','blogthumb.pstatic.net','post-phinf.pstatic.net'):
            failed += 1
            continue
        if src not in urls:
            urls.append(src)
    texts = []
    done = 0
    failed += max(0, len(urls)-8)
    for src in urls[:8]:
        try:
            with requests.get(src, timeout=(5,15), allow_redirects=False, stream=True) as response:
                response.raise_for_status()
                if response.status_code != 200:
                    raise ValueError('이미지 접근 제한')
                data = bytearray()
                for chunk in response.iter_content(65536):
                    data.extend(chunk)
                    if len(data)>8_000_000:
                        raise ValueError('이미지 크기 초과')
            with Image.open(io.BytesIO(data)) as im:
                if im.width*im.height > 20_000_000:
                    raise ValueError('이미지 해상도 초과')
                im.thumbnail((1600,1600))
                arr = np.asarray(im.convert('RGB'))
            result = get_ocr_reader().readtext(arr, detail=1, paragraph=False)
            texts.append('\n'.join(str(x[1]) for x in result if x[2]>=0.35))
            if not result or any(x[2]<0.35 for x in result):
                failed += 1
            done += 1
        except Exception:
            failed += 1
    return '\n'.join(texts), done, failed


def extract_rss_content(item):
    """Extract public text/images embedded in a Naver Blog RSS item."""
    candidates = []
    for child in list(item):
        local = child.tag.split('}')[-1].lower()
        if local in ('description', 'encoded') and child.text:
            candidates.append(child.text)
    raw = max(candidates, key=len, default='')
    if not raw.strip():
        return '', 0, 0
    try:
        node = html.fromstring(raw)
        text = '\n'.join(x.strip() for x in node.xpath('//text()') if x.strip())
        image_text, done, failed = inspect_images(node)
        return (text + '\n' + image_text).strip(), done, failed
    except Exception:
        # Some feeds contain plain text rather than HTML.
        return re.sub(r'<[^>]+>', ' ', raw).strip(), 0, 0


def find_rss_item(root, blog_id, log_no):
    for item in root.findall('./channel/item'):
        link = item.findtext('link', '') or ''
        parts = urlparse(link).path.strip('/').split('/')
        if len(parts) >= 2 and parts[0] == blog_id and parts[1] == log_no:
            return item
    return None

def render_blog_checker():
    st.title('🔎 블로그 광고 오류 검출')
    from ad_review_rules import review
    st.caption('애드플래닝 내부 작성 기준 · 법정 필수사항 확정 판정 아님')
    kind = '자동'

    with st.expander('개별 네이버 게시글 주소 검사', expanded=True):
        post_url = st.text_input(
            '검사할 게시글 주소',
            'https://blog.naver.com/nongeursup/224475429249',
            key='single_blog_post_url',
        )
        st.caption('공개 RSS를 우선 사용하고, 가능하면 모바일 공개 본문도 함께 확인합니다.')
        if st.button('이 게시글 검사', key='single_blog_post_check', type='primary'):
            parsed = urlparse(post_url.strip())
            parts = parsed.path.strip('/').split('/')
            if parsed.scheme != 'https' or parsed.netloc not in ('blog.naver.com','m.blog.naver.com') or len(parts) < 2 or not re.fullmatch(r'[A-Za-z0-9_-]{1,50}', parts[0]) or not parts[1].isdigit():
                st.error('네이버 블로그 개별 게시글 주소를 입력하세요.')
            else:
                blog_id, log_no = parts[0], parts[1]
                title = ''
                published = ''
                combined_parts = []
                done = failed = 0
                sources = []
                rss_error = ''
                try:
                    rss_root = ET.fromstring(get_public('https://rss.blog.naver.com/' + blog_id + '.xml'))
                    rss_item = find_rss_item(rss_root, blog_id, log_no)
                    if rss_item is not None:
                        title = rss_item.findtext('title', '') or ''
                        published = rss_item.findtext('pubDate', '') or ''
                        rss_text, rss_done, rss_failed = extract_rss_content(rss_item)
                        if rss_text:
                            combined_parts.append(rss_text)
                            done += rss_done
                            failed += rss_failed
                            sources.append('공개 RSS')
                    else:
                        rss_error = '현재 RSS 목록에서 해당 글을 찾지 못함'
                except Exception as exc:
                    rss_error = 'RSS 접근 실패: ' + str(exc)[:180]

                page_error = ''
                try:
                    doc = html.fromstring(get_public('https://m.blog.naver.com/' + blog_id + '/' + log_no))
                    nodes = doc.xpath('//*[contains(concat(" ",normalize-space(@class)," ")," se-main-container ") or @id="postViewArea"]')
                    if nodes:
                        page_body = '\n'.join(x.strip() for x in nodes[0].xpath('.//text()') if x.strip())
                        image_text, page_done, page_failed = inspect_images(nodes[0])
                        if page_body or image_text:
                            combined_parts.append(page_body + '\n' + image_text)
                            done += page_done
                            failed += page_failed
                            sources.append('모바일 공개 본문')
                    else:
                        page_error = '모바일 본문 영역 미확인'
                except Exception as exc:
                    page_error = '모바일 본문 접근 실패: ' + str(exc)[:180]

                combined = '\n'.join(x for x in combined_parts if x.strip())
                if len(combined.strip()) < 20:
                    st.warning('자동으로 읽을 수 있는 공개 본문을 확보하지 못했습니다.')
                    if rss_error:
                        st.caption(rss_error)
                    if page_error:
                        st.caption(page_error)
                else:
                    checks, errors, missing, detected = review(title, combined, kind, bool(failed))
                    hard_errors = [x for x in errors if not x.startswith('값 확인 필요:')]
                    soft_errors = [x for x in errors if x.startswith('값 확인 필요:')]
                    st.success('검사 원문 확보: ' + ' + '.join(sources))
                    st.caption('매물 유형: ' + detected + (f' · OCR {done}장' if done else ''))
                    if published:
                        try:
                            dt = parsedate_to_datetime(published)
                            if dt.tzinfo is not None:
                                st.caption('게시일(KST): ' + dt.astimezone(timezone(timedelta(hours=9))).strftime('%Y-%m-%d %H:%M'))
                        except Exception:
                            pass
                    if hard_errors:
                        st.error(' / '.join(hard_errors))
                    if soft_errors:
                        st.warning(' / '.join(soft_errors))
                    if missing:
                        st.warning(('확인 필요: ' if failed else '누락 의심: ') + '·'.join(missing))
                    elif not hard_errors and not soft_errors:
                        st.success('현재 검사 기준에서 누락 의심 항목이 없습니다.')
                    st.dataframe(pd.DataFrame(checks), hide_index=True)
                    if rss_error:
                        st.caption(rss_error)
                    if page_error:
                        st.caption(page_error)
    st.markdown('### 블로그 전체 검사')
    st.caption('공개 RSS와 본문·이미지를 기준으로 최근 게시글을 검사합니다.')
    url = st.text_input('네이버 블로그 주소', 'https://blog.naver.com/jmy_0333')
    period = st.radio('검사 기간', ['RSS 전체 (최근 공개 목록)', '최근 30일', '최근 90일'], horizontal=True)
    if st.button('검사 시작', type='primary'):
        st.session_state.pop('blog_check_rows_v4', None)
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
        for i, item in enumerate(items[:10]):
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
            done, failed = 0, 0
            detail = ''
            if len(path)==2 and path[0]==blog_id and path[1].isdigit():
                try:
                    combined_parts = []
                    rss_text, rss_done, rss_failed = extract_rss_content(item)
                    if rss_text:
                        combined_parts.append(rss_text)
                        done += rss_done
                        failed += rss_failed
                    try:
                        doc = html.fromstring(get_public('https://m.blog.naver.com/' + blog_id + '/' + path[1]))
                        nodes = doc.xpath('//*[contains(concat(" ",normalize-space(@class)," ")," se-main-container ") or @id="postViewArea"]')
                        if nodes:
                            body = '\n'.join(nodes[0].xpath('.//text()'))
                            image_text, page_done, page_failed = inspect_images(nodes[0])
                            combined_parts.append(body + '\n' + image_text)
                            done += page_done
                            failed += page_failed
                    except Exception:
                        pass
                    combined = '\n'.join(x for x in combined_parts if x.strip())
                    if len(combined.strip()) < 20:
                        raise ValueError('공개 RSS 및 본문 텍스트 부족')
                    checks, errors, missing, detected = review(title, combined, kind, bool(failed))
                    hard_errors = [x for x in errors if not x.startswith('값 확인 필요:')]
                    soft_errors = [x for x in errors if x.startswith('값 확인 필요:')]
                    if hard_errors or (missing and not failed):
                        status = '오류 후보'
                    elif soft_errors or failed or detected == '미확정':
                        status = '확인 필요'
                    else:
                        status = '본문 확인 완료'
                    issue = ' / '.join(
                        hard_errors
                        + soft_errors
                        + ([('확인 필요: ' if failed else '누락 의심: ')+'·'.join(missing)] if missing else [])
                    )
                    detail = f'OCR 처리 {done}장 / 미검사·불확실 {failed}장'
                    if failed:
                        if status != '오류 후보':
                            status = '확인 필요'
                        issue = (issue + ' / ' if issue else '') + '이미지 확인 필요'
                    if status == '본문 확인 완료':
                        status = '본문·이미지 확인 완료'
                except Exception as e:
                    issue = '본문 확인 필요'
                    detail = str(e)
                time.sleep(1)
            try:
                dt = parsedate_to_datetime(published)
                if dt.tzinfo is None:
                    raise ValueError('시간대 미확인')
                published = dt.astimezone(timezone(timedelta(hours=9))).strftime('%Y-%m-%d %H:%M')
            except Exception:
                published = '게시일 확인 필요'
            rows.append({'게시글':title,'게시일(KST)':published,'상태':status,'검토사항':issue or '특이사항 없음','원문':link,'검사 상세':detail,'네이버 대조':'미검증 (원본 미수집)'})
            progress.progress((i+1)/min(len(items),10))
        st.session_state['blog_check_rows_v4'] = rows
    rows = st.session_state.get('blog_check_rows_v4')
    if rows is not None:
        df = pd.DataFrame(rows)
        if df.empty:
            st.info('선택 기간에 확인된 글이 없습니다.')
            return
        a,b,c = st.columns(3)
        a.metric('확인 목록',len(df))
        b.metric('오류 후보',int((df['상태']=='오류 후보').sum()))
        c.metric('추가 확인',int(df['상태'].str.contains('확인 필요').sum()))
        only = st.checkbox('확인 완료 제외', True)
        show = df[df['상태']!='본문·이미지 확인 완료'] if only else df
        st.dataframe(show.drop(columns=['검사 상세']), hide_index=True, column_config={'원문':st.column_config.LinkColumn('원문'), '검토사항':st.column_config.TextColumn('검토사항', width='large')})
        with st.expander('검사 상세 정보'):
            st.dataframe(show[['게시글','검사 상세']], hide_index=True)
        try:
            safe = show.copy()
            for col in safe.columns:
                safe[col] = safe[col].map(lambda x: "'" + x if isinstance(x,str) and x.startswith(('=','+','-','@')) else x)
            buf = io.BytesIO()
            safe.to_excel(buf, engine='openpyxl', index=False)
            st.download_button('엑셀 다운로드',buf.getvalue(),'blog_check.xlsx')
        except Exception:
            st.warning('엑셀 생성 실패. 검사 결과는 위 표에서 확인할 수 있습니다.')
