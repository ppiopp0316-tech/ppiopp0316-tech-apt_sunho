import re
import xml.etree.ElementTree as ET
from datetime import timezone, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import pandas as pd
import streamlit as st
from lxml import html

from ad_review_rules import review
from blog_checker import get_public, extract_rss_content, find_rss_item, inspect_images


def _load_post(post_url):
    parsed = urlparse((post_url or '').strip())
    parts = parsed.path.strip('/').split('/')
    if (
        parsed.scheme != 'https'
        or parsed.netloc not in ('blog.naver.com', 'm.blog.naver.com')
        or len(parts) < 2
        or not re.fullmatch(r'[A-Za-z0-9_-]{1,50}', parts[0])
        or not parts[1].isdigit()
    ):
        raise ValueError('네이버 블로그 개별 게시글 주소를 확인해 주세요.')

    blog_id, log_no = parts[0], parts[1]
    title = ''
    published = ''
    text_parts = []
    rss_item = None
    page_node = None
    sources = []

    try:
        root = ET.fromstring(get_public(f'https://rss.blog.naver.com/{blog_id}.xml'))
        rss_item = find_rss_item(root, blog_id, log_no)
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
        doc = html.fromstring(get_public(f'https://m.blog.naver.com/{blog_id}/{log_no}'))
        nodes = doc.xpath(
            '//*[contains(concat(" ",normalize-space(@class)," ")," se-main-container ") or @id="postViewArea"]'
        )
        if nodes:
            page_node = nodes[0]
            body = '\n'.join(x.strip() for x in page_node.xpath('.//text()') if x.strip())
            if body:
                text_parts.append(body)
                sources.append('본문')
    except Exception:
        pass

    combined = '\n'.join(x for x in text_parts if x.strip())
    if len(combined.strip()) < 20:
        raise ValueError('공개 본문을 읽지 못했습니다. 게시글 공개/검색 허용 상태를 확인해 주세요.')

    checks, errors, missing, detected = review(title, combined, '자동', False)
    done = failed = 0

    # 속도 최적화: 텍스트에서 문제가 있을 때만 이미지 OCR.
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

    published_kst = ''
    if published:
        try:
            dt = parsedate_to_datetime(published)
            if dt.tzinfo is not None:
                published_kst = dt.astimezone(timezone(timedelta(hours=9))).strftime('%Y-%m-%d %H:%M')
        except Exception:
            pass

    return {
        'title': title,
        'published': published_kst,
        'checks': checks,
        'errors': errors,
        'missing': missing,
        'detected': detected,
        'ocr_done': done,
        'ocr_failed': failed,
        'sources': sources,
    }


CP_SOURCES = ['렛츠', '이실장', '매경부동산', '한경부동산', '부동산포스']

def _norm_compare_value(value):
    value = str(value or '').strip().lower()
    value = re.sub(r'\s+', '', value)
    value = value.replace('m²', '㎡').replace('m2', '㎡')
    return value

def _compare_cp_to_blog(cp_text, blog_checks):
    cp_checks, cp_errors, cp_missing, _ = review('', cp_text or '', '자동', False)
    cp_map = {row['항목']: row.get('기재값', '') for row in cp_checks}
    blog_map = {row['항목']: row.get('기재값', '') for row in blog_checks}
    rows = []
    for field, cp_value in cp_map.items():
        blog_value = blog_map.get(field, '')
        if not cp_value:
            continue
        if not blog_value:
            rows.append({
                '항목': field,
                'CP 원본값': cp_value,
                '블로그값': '',
                '결과': '블로그 누락',
            })
            continue
        a, b = _norm_compare_value(cp_value), _norm_compare_value(blog_value)
        if a != b and a not in b and b not in a:
            rows.append({
                '항목': field,
                'CP 원본값': cp_value,
                '블로그값': blog_value,
                '결과': '값 불일치',
            })
    return rows


def render_writer_submission():
    st.title('✍️ 작가 제출 · 자동검수')
    st.caption('작성 완료한 네이버 블로그 게시글을 제출하면 필수항목 누락과 오류만 확인합니다.')

    with st.form('writer_submission_form'):
        c1, c2 = st.columns(2)
        writer_name = c1.text_input('작가명', placeholder='예: 류지혜')
        office_name = c2.text_input('업체명', placeholder='예: 더송도')
        post_url = st.text_input(
            '완성된 네이버 게시글 주소',
            placeholder='https://blog.naver.com/아이디/게시글번호',
        )
        c3, c4 = st.columns(2)
        cp_source = c3.selectbox('CP사', CP_SOURCES)
        cp_listing_id = c4.text_input('CP 매물번호 (선택)', placeholder='매물번호/광고번호')
        cp_text = st.text_area(
            'CP 원본 매물정보 (선택)',
            placeholder='렛츠·이실장·매경·한경·부동산포스에서 보이는 매물정보를 그대로 붙여넣으세요. API 연동 전에도 블로그와 비교할 수 있습니다.',
            height=140,
        )
        memo = st.text_input('메모 (선택)', placeholder='특이사항이 있을 때만 입력')
        submitted = st.form_submit_button('검토 요청', type='primary', use_container_width=True)

    if not submitted:
        st.info('글 작성을 완료한 뒤 게시글 주소를 넣고 **검토 요청**을 눌러주세요.')
        return

    if not writer_name.strip() or not office_name.strip():
        st.error('작가명과 업체명을 입력해 주세요.')
        return

    try:
        with st.spinner('필수항목을 확인하고 있습니다...'):
            result = _load_post(post_url)
    except Exception as exc:
        st.error(str(exc))
        return

    hard_errors = [x for x in result['errors'] if not x.startswith('값 확인 필요:')]
    soft_errors = [x for x in result['errors'] if x.startswith('값 확인 필요:')]
    problem_rows = [
        row for row in result['checks']
        if row.get('결과') in ('누락 의심', '확인 필요', '값 확인 필요')
    ]

    cp_compare_rows = _compare_cp_to_blog(cp_text, result['checks']) if cp_text.strip() else []

    st.markdown(f'**작가:** {writer_name.strip()}  ·  **업체:** {office_name.strip()}  ·  **CP:** {cp_source}')
    if cp_listing_id.strip():
        st.caption('CP 매물번호: ' + cp_listing_id.strip())
    if result['title']:
        st.write('게시글:', result['title'])
    if result['published']:
        st.caption('게시일(KST): ' + result['published'])

    if not hard_errors and not soft_errors and not result['missing'] and not cp_compare_rows:
        st.success('✅ 검수 통과 · 누락 또는 오류 후보가 없습니다.')
        st.link_button('게시글 열기', post_url, use_container_width=True)
        return

    st.error('🚨 수정 필요 · 아래 항목을 수정한 뒤 다시 검토해 주세요.')
    if hard_errors:
        for issue in hard_errors:
            st.error(issue)
    if soft_errors:
        for issue in soft_errors:
            st.warning(issue)
    if result['missing']:
        st.error('누락 의심: ' + ' · '.join(result['missing']))

    if problem_rows:
        problem_df = pd.DataFrame(problem_rows)

        def style_problem(row):
            if row.get('결과') == '누락 의심':
                return ['background-color: #ff4b4b; color: white; font-weight: 700'] * len(row)
            return ['background-color: #ffd166; color: black'] * len(row)

        st.dataframe(problem_df.style.apply(style_problem, axis=1), hide_index=True, use_container_width=True)

    if cp_compare_rows:
        st.error('🚨 CP 원본과 블로그 값이 다른 항목이 있습니다.')
        cp_df = pd.DataFrame(cp_compare_rows)
        st.dataframe(
            cp_df.style.apply(
                lambda row: ['background-color: #ff4b4b; color: white; font-weight: 700'] * len(row),
                axis=1,
            ),
            hide_index=True,
            use_container_width=True,
        )

    if memo.strip():
        st.caption('메모: ' + memo.strip())
    st.link_button('게시글 열기', post_url, use_container_width=True)
