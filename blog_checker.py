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


def extract_rss_content(item, include_images=True):
    """Extract public RSS text; run image OCR only when explicitly needed."""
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
        if not include_images:
            return text.strip(), 0, 0
        image_text, done, failed = inspect_images(node)
        return (text + '\n' + image_text).strip(), done, failed
    except Exception:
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
    kind = st.selectbox('매물 유형', ['자동','주거','비주거'], key='ad_review_kind')

    with st.expander('카톡 복붙 일괄 검사', expanded=True):
        kakao_text = st.text_area(
            '카톡 내용을 그대로 붙여넣기',
            placeholder='[류지혜] [오후 12:22] https://blog.naver.com/nongeursup/224450054914 더송도\n[류지혜] [오후 12:22] https://blog.naver.com/lbavpdlwl/224451031811 세인',
            key='kakao_batch_text',
            height=140,
        )
        st.caption('한 줄에 네이버 블로그 게시글 주소가 있으면 자동으로 추출하고, 주소 뒤의 글자는 업체명으로 사용합니다.')
        if st.button('카톡 일괄 검사', key='kakao_batch_check', type='primary'):
            found = []
            for line in kakao_text.splitlines():
                m = re.search(r'https://(?:m\.)?blog\.naver\.com/([A-Za-z0-9_-]{1,50})/(\d{5,20})', line)
                if not m:
                    continue
                url_value = m.group(0)
                trailing = line[m.end():].strip()
                office_label = re.sub(r'^[\]\)\}\s:：-]+', '', trailing).strip()
                found.append((url_value, office_label or m.group(1)))
            if not found:
                st.error('검사할 네이버 블로그 게시글 주소를 찾지 못했습니다.')
            else:
                batch_results = []
                progress = st.progress(0)
                for idx, (post_url_value, office_label) in enumerate(found):
                    parsed = urlparse(post_url_value)
                    parts = parsed.path.strip('/').split('/')
                    blog_id, log_no = parts[0], parts[1]
                    title = ''
                    published = ''
                    text_parts = []
                    sources = []
                    done = failed = 0
                    rss_item = None
                    page_node = None
                    try:
                        rss_root = ET.fromstring(get_public('https://rss.blog.naver.com/' + blog_id + '.xml'))
                        rss_item = find_rss_item(rss_root, blog_id, log_no)
                        if rss_item is not None:
                            title = rss_item.findtext('title', '') or ''
                            published = rss_item.findtext('pubDate', '') or ''
                            rss_text, _, _ = extract_rss_content(rss_item, include_images=False)
                            if rss_text:
                                text_parts.append(rss_text)
                                sources.append('RSS')
                    except Exception:
                        pass
                    try:
                        doc = html.fromstring(get_public('https://m.blog.naver.com/' + blog_id + '/' + log_no))
                        nodes = doc.xpath('//*[contains(concat(" ",normalize-space(@class)," ")," se-main-container ") or @id="postViewArea"]')
                        if nodes:
                            page_node = nodes[0]
                            page_body = '\n'.join(x.strip() for x in page_node.xpath('.//text()') if x.strip())
                            if page_body:
                                text_parts.append(page_body)
                                sources.append('본문')
                    except Exception:
                        pass

                    combined = '\n'.join(x for x in text_parts if x.strip())
                    if len(combined.strip()) < 20:
                        batch_results.append({
                            '업체명': office_label,
                            '게시글': title or '(제목 확인 불가)',
                            '상태': '확인 필요',
                            '검토사항': '공개 본문 확보 실패',
                            '원문': post_url_value,
                        })
                        progress.progress((idx+1)/len(found))
                        continue

                    checks, errors, missing, detected = review(title, combined, '자동', False)

                    # 본문에서 문제가 보일 때만 OCR 실행.
                    if missing or errors:
                        try:
                            if page_node is not None:
                                image_text, page_done, page_failed = inspect_images(page_node)
                                if image_text:
                                    combined += '\n' + image_text
                                done += page_done
                                failed += page_failed
                            elif rss_item is not None:
                                rss_with_images, rss_done, rss_failed = extract_rss_content(rss_item, include_images=True)
                                if rss_with_images:
                                    combined += '\n' + rss_with_images
                                done += rss_done
                                failed += rss_failed
                            checks, errors, missing, detected = review(title, combined, '자동', bool(failed))
                        except Exception:
                            failed += 1

                    hard_errors = [x for x in errors if not x.startswith('값 확인 필요:')]
                    soft_errors = [x for x in errors if x.startswith('값 확인 필요:')]
                    problems = []
                    if hard_errors:
                        problems.extend(hard_errors)
                    if soft_errors:
                        problems.extend(soft_errors)
                    if missing:
                        problems.append(('확인 필요: ' if failed else '누락 의심: ') + '·'.join(missing))

                    if not problems:
                        # 정상 글은 결과에서 제외
                        progress.progress((idx+1)/len(found))
                        continue

                    status = '오류 후보' if hard_errors or (missing and not failed) else '확인 필요'
                    batch_results.append({
                        '업체명': office_label,
                        '게시글': title or '(제목 확인 불가)',
                        '상태': status,
                        '검토사항': ' / '.join(problems),
                        '원문': post_url_value,
                    })
                    progress.progress((idx+1)/len(found))

                if not batch_results:
                    st.success('누락 또는 오류 후보가 없습니다.')
                else:
                    batch_df = pd.DataFrame(batch_results)
                    def _batch_style(row):
                        if row.get('상태') == '오류 후보':
                            return ['background-color: #ff4b4b; color: white; font-weight: 700'] * len(row)
                        return ['background-color: #ffd166; color: black'] * len(row)
                    st.dataframe(
                        batch_df.style.apply(_batch_style, axis=1),
                        hide_index=True,
                        column_config={
                            '원문': st.column_config.LinkColumn('원문'),
                            '검토사항': st.column_config.TextColumn('검토사항', width='large'),
                        }
                    )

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
                        rss_text, _, _ = extract_rss_content(rss_item, include_images=False)
                        if rss_text:
                            combined_parts.append(rss_text)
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
                        page_node = nodes[0]
                        page_body = '\n'.join(x.strip() for x in page_node.xpath('.//text()') if x.strip())
                        if page_body:
                            combined_parts.append(page_body)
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
                    checks, errors, missing, detected = review(title, combined, kind, False)
                    if missing or errors:
                        ocr_text = ''
                        try:
                            if 'page_node' in locals():
                                image_text, page_done, page_failed = inspect_images(page_node)
                                ocr_text += '\n' + image_text
                                done += page_done
                                failed += page_failed
                            elif rss_item is not None:
                                rss_with_images, rss_done, rss_failed = extract_rss_content(rss_item, include_images=True)
                                ocr_text += '\n' + rss_with_images
                                done += rss_done
                                failed += rss_failed
                        except Exception:
                            failed += 1
                        if ocr_text.strip():
                            combined += ocr_text
                            checks, errors, missing, detected = review(title, combined, kind, bool(failed))
                            if done:
                                sources.append('이미지 OCR')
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
                        if failed:
                            st.warning('확인 필요: ' + '·'.join(missing))
                        else:
                            st.error('누락 의심: ' + '·'.join(missing))
                    elif not hard_errors and not soft_errors:
                        st.success('현재 검사 기준에서 누락 의심 항목이 없습니다.')

                    problem_rows = [
                        row for row in checks
                        if row.get('결과') in ('누락 의심', '확인 필요', '값 확인 필요')
                    ]
                    if problem_rows:
                        problem_df = pd.DataFrame(problem_rows)
                        def _highlight_problem(row):
                            if row.get('결과') == '누락 의심':
                                return ['background-color: #ff4b4b; color: white; font-weight: 700'] * len(row)
                            return ['background-color: #ffd166; color: black'] * len(row)
                        st.dataframe(problem_df.style.apply(_highlight_problem, axis=1), hide_index=True)
                    if rss_error:
                        st.caption(rss_error)
                    if page_error:
                        st.caption(page_error)
    with st.expander('네이버 부동산 원본 매물 조회 테스트'):
        st.text_input('중개사무소 등록번호', '28185-2024-00136', key='reference_registration')
        st.caption('시범업체: 위너스부동산 · 등록번호는 업체 식별용이며 자동 매물 조회를 보장하지 않습니다.')
        article = st.text_input('네이버 매물번호', '2667553983', key='reference_article')
        if st.button('네이버 부동산 접속 테스트'):
            if not re.fullmatch(r'\d{5,15}', article.strip()):
                st.error('숫자로 된 매물번호를 입력하세요.')
            else:
                target = 'https://fin.land.naver.com/articles/' + article.strip()
                try:
                    from urllib.parse import urljoin, urlsplit
                    current = target
                    for hop in range(5):
                        with requests.get(current, timeout=(5,15), allow_redirects=False, stream=True) as resp:
                            st.write(f'응답 {hop+1}: HTTP {resp.status_code}')
                            if resp.status_code in (301,302,303,307,308):
                                location = resp.headers.get('Location')
                                if not location:
                                    st.warning('이동 주소 없음')
                                    break
                                dest = urljoin(current, location)
                                parsed = urlsplit(dest)
                                st.write('이동 대상:', parsed.hostname, parsed.path)
                                if parsed.scheme != 'https' or parsed.netloc not in ('fin.land.naver.com','land.naver.com','new.land.naver.com','m.land.naver.com'):
                                    st.warning('외부 또는 인증 페이지 이동: 자동 조회 중단')
                                    break
                                current = dest
                                continue
                            if resp.status_code == 200:
                                st.info('최종 페이지 응답 성공')
                                data = bytearray()
                                for chunk in resp.iter_content(65536):
                                    data.extend(chunk)
                                    if len(data)>5_000_000:
                                        break
                                raw = bytes(data[:5_000_000]).decode(resp.encoding or 'utf-8', errors='replace')
                                doc = html.fromstring(raw)
                                visible = ' '.join(doc.xpath('//body//text()[not(ancestor::script) and not(ancestor::style)]'))
                                if '페이지를 찾을 수 없습니다' in visible:
                                    st.warning('페이지 오류 화면: HTTP 200이어도 정상 조회가 아닙니다.')
                                keys = ['공급면적','전용면적','해당층','총층','관리비','입주가능일','방향','매물번호']
                                st.write('매물번호 포함 여부(HTML):', article.strip() in raw)
                                st.write('화면 텍스트에서 발견된 항목:', ', '.join(k for k in keys if k in visible) or '없음')
                                st.write('응답 크기:', len(data), 'bytes')
                                st.write('페이지 제목:', doc.xpath('string(//title)')[:150])
                                st.caption('항목명이나 매물번호가 있어도 실제 매물값 추출 성공을 의미하지 않습니다.')
                            else:
                                st.warning('최종 페이지 접근 실패 또는 제한')
                            break
                    else:
                        st.warning('주소 이동 횟수 초과')
                except requests.RequestException as exc:
                    st.warning('접속 실패: ' + str(exc))
                st.markdown('[브라우저에서 원본 매물 열기](' + target + ')')

    with st.expander('네이버 부동산 브라우저 조회 테스트'):
        st.caption('공개 화면만 조회합니다. 인증 또는 접근 제한이 나타나면 중단합니다.')
        mode = st.radio('조회 대상', ['개별 매물','중개업체 지도 URL','네이버 부동산 메인','기존 네이버 부동산'], key='browser_target_mode')
        office_url = st.text_input('중개업체 지도 URL', 'https://fin.land.naver.com/map?center=3z2BgB-2AErDo&zoom=14&tradeTypes=A1&realEstateTypes=A01-A04-B01&showRealtors=true&layer=NobwRAlgJmBcYCcCmBDANgFwPYIPpSQxQjTABowAHFBFAWwGc5xl1sEBJGeARgHUGAKwAMAUQAcAaQBqAYTABfCg1QIAxgAsACjXpNY4NVjqU0SAB4A5AK50ARkgRweAJgDsPAMwBWCjQwQamYAKrQEwQCelEj6YACCPIoUyBjWCAB2KHZmcBgI1kgKALpAA', key='browser_office_url')
        office_name = st.text_input('검색할 중개사무소 상호', '위너스부동산공인중개사사무소', key='browser_search_office')
        search_office = st.checkbox('메인 화면에서 중개사무소 검색', value=False)
        if st.button('브라우저 조회 실행'):
            if mode == '개별 매물' and not re.fullmatch(r'\d{5,15}', article.strip()):
                st.error('매물번호를 확인하세요.')
            else:
                try:
                    target = 'https://fin.land.naver.com/articles/'+article.strip() if mode == '개별 매물' else office_url.strip() if mode == '중개업체 지도 URL' else 'https://fin.land.naver.com/' if mode == '네이버 부동산 메인' else 'https://land.naver.com/'
                    parsed = urlparse(target)
                    if parsed.scheme != 'https' or parsed.netloc not in ('fin.land.naver.com','land.naver.com') or not (parsed.path in ('/','/map') or re.fullmatch(r'/articles/\d{5,15}', parsed.path)):
                        raise ValueError('네이버 부동산 공개 지도 또는 매물 주소만 허용됩니다.')
                    from playwright.sync_api import sync_playwright
                    import shutil
                    with sync_playwright() as pw:
                        executable = shutil.which('chromium') or shutil.which('chromium-browser')
                        options = {'headless': True}
                        if executable:
                            options['executable_path'] = executable
                        browser = pw.chromium.launch(**options)
                        try:
                            page = browser.new_page(viewport={'width': 1280, 'height': 800})
                            response = page.goto(target, wait_until='domcontentloaded', timeout=25000)
                            st.write('최종 주소:', page.url)
                            st.write('HTTP:', response.status if response else '미확인')
                            if response and response.status in (401,403,429):
                                st.warning('접근 제한: 조회 중단')
                            elif urlparse(page.url).hostname not in ('fin.land.naver.com','land.naver.com','new.land.naver.com','m.land.naver.com'):
                                st.warning('외부 또는 인증 페이지: 조회 중단')
                            else:
                                page.wait_for_timeout(5000)
                                body = page.locator('body').inner_text(timeout=10000)
                                if re.search(r'접근이 제한|비정상적인 접근|자동입력 방지|로봇이 아닙니다|접근 권한이 없', body):
                                    st.warning('접근 제한 안내 감지: 조회 중단')
                                else:
                                    st.image(page.screenshot(timeout=10000), caption='실제 브라우저 화면')
                                    st.write('중개업체명 확인:', '위너스부동산' in body)
                                    st.write('화면 텍스트 일부:', body[:1200])
                                if search_office and mode in ('네이버 부동산 메인','기존 네이버 부동산') and office_name.strip() and not re.search(r'접근이 제한|비정상적인 접근|자동입력 방지|페이지를 찾을 수 없습니다', body):
                                    candidates = page.locator('input:visible:not([type=hidden]):not([type=password])')
                                    found = None
                                    for idx in range(min(candidates.count(),30)):
                                        field = candidates.nth(idx)
                                        hint = ' '.join(field.get_attribute(k) or '' for k in ('placeholder','aria-label','title','name'))
                                        if re.search(r'검색|단지|주소|search',hint,re.I):
                                            found = field
                                            break
                                    if found is None:
                                        st.warning('검색 입력창을 찾지 못했습니다.')
                                    else:
                                        found.fill(office_name.strip()[:100], timeout=5000)
                                        found.press('Enter', timeout=5000)
                                        page.wait_for_timeout(4000)
                                        body = page.locator('body').inner_text(timeout=10000)
                                        if re.search(r'접근이 제한|비정상적인 접근|자동입력 방지|로봇이 아닙니다',body):
                                            st.warning('접근 제한: 검색 중단')
                                        else:
                                            st.image(page.screenshot(timeout=10000), caption='검색 결과 화면')
                                            st.write('검색 후 주소:',page.url)
                                            st.write('검색 결과 텍스트:',body[:2000])
                                            st.caption('검색어 표시만으로 업체 매물 목록 확인을 의미하지 않습니다.')
                                keys = ['공급면적','전용면적','해당층','총층','관리비','입주가능일','방향','매물번호']
                                st.write('발견 항목:', ', '.join(k for k in keys if k in body) or '없음')
                                st.write('매물번호 확인:', article.strip() in body)
                                st.caption('항목 발견만으로 동일 매물 확인 또는 자동 대조 성공을 의미하지 않습니다.')
                        finally:
                            browser.close()
                except Exception as exc:
                    st.warning('브라우저 조회 실패: '+str(exc)[:500])

    st.info('블로그 자동 검수와 네이버 부동산 대조는 별도 단계입니다. 현재 네이버 원본 자동 수집은 미연동 상태입니다.')
    st.caption('공개 RSS 기반 본문 및 이미지 OCR 검사 · 법정 위반 확정 판정 아님')
    url = st.text_input('네이버 블로그 주소', 'https://blog.naver.com/jmy_0333')
    period = st.radio('검사 기간', ['RSS 전체 (최근 공개 목록)', '최근 30일', '최근 90일'], horizontal=True)
    st.warning('RSS는 전체 과거 글을 보장하지 않습니다. 이미지 OCR은 글당 최대 8장까지 검사하며 최초 실행은 모델 다운로드로 느릴 수 있습니다.')
    st.caption('서버 부하 방지를 위해 한 번에 최근 RSS 게시글 최대 10건을 검사합니다.')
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
                    rss_text, _, _ = extract_rss_content(item, include_images=False)
                    if rss_text:
                        combined_parts.append(rss_text)
                    try:
                        doc = html.fromstring(get_public('https://m.blog.naver.com/' + blog_id + '/' + path[1]))
                        nodes = doc.xpath('//*[contains(concat(" ",normalize-space(@class)," ")," se-main-container ") or @id="postViewArea"]')
                        if nodes:
                            page_node = nodes[0]
                            body = '\n'.join(page_node.xpath('.//text()'))
                            combined_parts.append(body)
                    except Exception:
                        pass
                    combined = '\n'.join(x for x in combined_parts if x.strip())
                    if len(combined.strip()) < 20:
                        raise ValueError('공개 RSS 및 본문 텍스트 부족')
                    checks, errors, missing, detected = review(title, combined, kind, False)
                    if missing or errors:
                        try:
                            if 'page_node' in locals():
                                image_text, page_done, page_failed = inspect_images(page_node)
                                if image_text:
                                    combined += '\n' + image_text
                                done += page_done
                                failed += page_failed
                            else:
                                rss_with_images, rss_done, rss_failed = extract_rss_content(item, include_images=True)
                                if rss_with_images:
                                    combined += '\n' + rss_with_images
                                done += rss_done
                                failed += rss_failed
                            checks, errors, missing, detected = review(title, combined, kind, bool(failed))
                        except Exception:
                            failed += 1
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
        show = df[df['상태']!='본문·이미지 확인 완료'].copy()
        if show.empty:
            st.success('누락 또는 오류 후보가 없습니다.')
        else:
            keep_cols = [col for col in ['게시글','게시일(KST)','상태','검토사항','원문'] if col in show.columns]
            st.dataframe(
                show[keep_cols],
                hide_index=True,
                column_config={
                    '원문': st.column_config.LinkColumn('원문'),
                    '검토사항': st.column_config.TextColumn('검토사항', width='large')
                }
            )
        if not show.empty:
            try:
                safe = show.copy()
                for col in safe.columns:
                    safe[col] = safe[col].map(lambda x: "'" + x if isinstance(x,str) and x.startswith(('=','+','-','@')) else x)
                buf = io.BytesIO()
                safe.to_excel(buf, engine='openpyxl', index=False)
                st.download_button('엑셀 다운로드',buf.getvalue(),'blog_check.xlsx')
            except Exception:
                st.warning('엑셀 생성 실패. 검사 결과는 위 표에서 확인할 수 있습니다.')
