import re
import os
import json
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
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


def _safe_sheet_value(value):
    text = str(value or '')
    if text.startswith(('=', '+', '-', '@')):
        return "'" + text
    return text


def _append_google_sheet(record):
    """Append one submission row. Returns (ok, message)."""
    raw_credentials = os.getenv('GOOGLE_SERVICE_ACCOUNT_JSON', '').strip()
    sheet_id = os.getenv('GOOGLE_SHEET_ID', '').strip()
    tab_name = os.getenv('GOOGLE_SHEET_TAB', '제출기록').strip() or '제출기록'
    if not raw_credentials or not sheet_id:
        return False, '구글시트 연동 환경변수 미설정'

    try:
        import gspread
        from google.oauth2.service_account import Credentials

        info = json.loads(raw_credentials)
        credentials = Credentials.from_service_account_info(
            info,
            scopes=['https://www.googleapis.com/auth/spreadsheets'],
        )
        client = gspread.authorize(credentials)
        book = client.open_by_key(sheet_id)
        try:
            sheet = book.worksheet(tab_name)
        except gspread.WorksheetNotFound:
            sheet = book.add_worksheet(title=tab_name, rows=1000, cols=12)

        headers = [
            '제출시각(KST)', '작가명', '업체명', '게시글제목', '게시글URL',
            '게시일(KST)', '검수상태', '누락항목', '메모', 'OCR처리장수',
        ]
        if sheet.row_values(1) != headers:
            sheet.update('A1:J1', [headers])

        row = [
            record.get('submitted_at', ''),
            record.get('writer_name', ''),
            record.get('office_name', ''),
            record.get('title', ''),
            record.get('post_url', ''),
            record.get('published', ''),
            record.get('status', ''),
            record.get('missing', ''),
            record.get('memo', ''),
            record.get('ocr_done', 0),
        ]
        sheet.append_row(
            [_safe_sheet_value(v) for v in row],
            value_input_option='USER_ENTERED',
        )
        return True, ''
    except Exception as exc:
        return False, str(exc)[:300]


def _send_telegram_alert(record):
    """Send an alert only for missing fields or technical review failures."""
    token = os.getenv('TELEGRAM_BOT_TOKEN', '').strip()
    chat_id = os.getenv('TELEGRAM_CHAT_ID', '').strip()
    if not token or not chat_id:
        return False, '텔레그램 연동 환경변수 미설정'

    missing = record.get('missing', '') or '자동검수 실패'
    lines = [
        '🚨 애드플래닝 블로그 검수 알림',
        f"작가: {record.get('writer_name', '')}",
        f"업체: {record.get('office_name', '')}",
        f"상태: {record.get('status', '')}",
        f"누락: {missing}",
        f"링크: {record.get('post_url', '')}",
        f"제출시각: {record.get('submitted_at', '')}",
    ]
    if record.get('error'):
        lines.insert(4, f"오류: {record.get('error')}")
    try:
        response = requests.post(
            f'https://api.telegram.org/bot{token}/sendMessage',
            json={'chat_id': chat_id, 'text': '\n'.join(lines)},
            timeout=(5, 10),
        )
        response.raise_for_status()
        payload = response.json()
        if not payload.get('ok'):
            raise ValueError(payload.get('description') or 'Telegram API error')
        return True, ''
    except Exception as exc:
        return False, str(exc)[:300]


def _submission_record(writer_name, office_name, post_url, memo, status, result=None, error=''):
    result = result or {}
    return {
        'submitted_at': datetime.now(timezone(timedelta(hours=9))).strftime('%Y-%m-%d %H:%M:%S'),
        'writer_name': writer_name.strip(),
        'office_name': office_name.strip(),
        'title': result.get('title', ''),
        'post_url': post_url.strip(),
        'published': result.get('published', ''),
        'status': status,
        'missing': ' · '.join(result.get('missing', [])),
        'memo': memo.strip(),
        'ocr_done': result.get('ocr_done', 0),
        'error': error,
    }


def render_writer_submission():
    st.title('✍️ 작가 제출 · 자동검수')
    st.caption('작성 완료한 네이버 블로그 게시글을 제출하면 필수항목 누락과 오류만 확인합니다.')

    with st.form('writer_submission_form'):
        c1, c2 = st.columns(2)
        writer_name = c1.text_input('작가명', placeholder='예: 홍길동')
        office_name = c2.text_input('업체명', placeholder='예: 애드플래닝')
        post_url = st.text_input(
            '완성된 네이버 게시글 주소',
            placeholder='https://blog.naver.com/아이디/게시글번호',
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
        record = _submission_record(
            writer_name, office_name, post_url, memo,
            '자동검수 실패', error=str(exc),
        )
        _append_google_sheet(record)
        _send_telegram_alert(record)
        st.error(str(exc))
        return

    # 작가 제출 검수는 값의 정확성/애매함은 판단하지 않고,
    # 필수항목이 아예 빠졌는지만 확인한다.
    problem_rows = [
        row for row in result['checks']
        if row.get('결과') in ('누락 의심', '확인 필요')
    ]

    status = '누락' if result['missing'] else '통과'
    record = _submission_record(
        writer_name, office_name, post_url, memo, status, result=result,
    )
    sheet_ok, sheet_message = _append_google_sheet(record)
    telegram_ok = True
    telegram_message = ''
    if result['missing']:
        telegram_ok, telegram_message = _send_telegram_alert(record)

    st.markdown(f'**작가:** {writer_name.strip()}  ·  **업체:** {office_name.strip()}')
    if result['title']:
        st.write('게시글:', result['title'])
    if result['published']:
        st.caption('게시일(KST): ' + result['published'])

    if sheet_ok:
        st.caption('제출 기록이 구글시트에 저장되었습니다.')
    else:
        st.warning('검수는 완료됐지만 구글시트 기록에 실패했습니다: ' + sheet_message)
    if result['missing'] and not telegram_ok:
        st.warning('누락 알림 전송에 실패했습니다: ' + telegram_message)

    if not result['missing']:
        st.success('✅ 검수 통과 · 필수항목 누락이 없습니다.')
        st.link_button('게시글 열기', post_url, use_container_width=True)
        return

    st.error('🚨 누락 항목이 있습니다. 아래 항목을 추가한 뒤 다시 검토해 주세요.')
    if result['missing']:
        st.error('누락: ' + ' · '.join(result['missing']))

    if problem_rows:
        problem_df = pd.DataFrame(problem_rows)

        def style_problem(row):
            return ['background-color: #ff4b4b; color: white; font-weight: 700'] * len(row)

        st.dataframe(problem_df.style.apply(style_problem, axis=1), hide_index=True, use_container_width=True)

    if memo.strip():
        st.caption('메모: ' + memo.strip())
    st.link_button('게시글 열기', post_url, use_container_width=True)
