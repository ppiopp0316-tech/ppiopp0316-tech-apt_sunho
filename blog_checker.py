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
