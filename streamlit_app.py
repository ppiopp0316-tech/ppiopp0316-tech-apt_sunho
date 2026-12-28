import io, re, json, os, html
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import unquote, quote
import pandas as pd
import requests
import streamlit as st
from kic_sources import (EXTRA, BASIS, registry_frame, merge_registry, lookup_factory, lookup_permit, APIError)
from apt_sections import render_charts, render_table, apartment_page, apartment_pager, render_broker_charts, render_kic_charts
from db_common import (KIC_COLUMNS, SIDOS, normalize_sido, prepare_kic,
                       filter_apartments, naver_search_url, add_months, group_broker_buildings, group_broker_address_clusters, broker_related_building_names)

BASE_DIR = Path(__file__).parent
APT_MOVEIN_START = '2024-01'
APT_FIRST_YEAR = int(APT_MOVEIN_START[:4])
SUPPLEMENT_PATH = BASE_DIR / 'supplemental_verified.csv'
BROKER_LOCAL_PATH = BASE_DIR / 'broker_offices.csv.gz'
KIC_PATH = BASE_DIR / 'knowledge_industry_centers.csv'
KIC_CANDIDATE_PATH = BASE_DIR / 'knowledge_industry_candidates.csv'
KIC_REGISTRY_PATH = BASE_DIR / 'knowledge_industry_factoryon.csv.gz'
APPLYHOME_API = 'https://api.odcloud.kr/api/ApplyhomeInfoDetailSvc/v1/getAPTLttotPblancDetail'
LH_URL = 'https://apply.lh.or.kr/lhapply/apply/noti/sp/list.do?mi=1042&sUppAisTpCd=06'

def configure_page():
    st.set_page_config(page_title='전국입주 DB', page_icon='DB', layout='wide', initial_sidebar_state='auto')
    st.markdown('''
    <style>
    @import url('https://cdn.jsdelivr.net/gh/orioncactus/pretendard/dist/web/static/pretendard.css');

    :root{
      --bg:#0d0f12;
      --sidebar:#131519;
      --panel:#15181d;
      --panel2:#191d23;
      --line:#2B2B2B;
      --line2:#424242;
      --text:#FFFFFF;
      --soft:#D9D9D9;
      --muted:#8E8E8E;
    }

    html,body,[class*="css"]{font-family:'Pretendard',-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;}
    .stApp{background:#0d0f12;color:#fff;}
    .block-container{padding:4.4rem 5rem 3rem;max-width:1220px;}
    @media(max-width:1150px){.block-container{padding-left:2rem;padding-right:2rem;}}
    .stApp h1,.stApp h2,.stApp h3{color:#fff!important;letter-spacing:-.9px!important;}
    .stApp p,.stApp label,.stApp li{color:#d6d6d6;}
    .stApp [data-testid="stCaptionContainer"]{color:#858585!important;}

    /* Sidebar */
    [data-testid="stSidebar"]{
      background:#131519;
      border-right:1px solid #2c3038;
      box-shadow:none;
      /* The native width and collapsed state must remain under Streamlit control. */
    }
    [data-testid="stSidebar"] > div:first-child{padding-top:2.8rem;}
    [data-testid="stSidebar"] *{color:#f7f7f7!important;}
    [data-testid="stSidebar"] h2{
      font-size:22px!important;
      font-weight:800!important;
      letter-spacing:.01em;
      margin-bottom:.1rem;
    }
    [data-testid="stSidebar"] [data-testid="stCaptionContainer"]{
      font-size:10px!important;
      letter-spacing:.12em;
      color:#8f8f8f!important;
      margin-bottom:1.2rem;
    }
    [data-testid="stSidebar"] hr{border-color:#242424;margin:1rem 0;}
    [data-testid="stSidebar"] [role="radiogroup"]{gap:.32rem;}
    [data-testid="stSidebar"] [role="radiogroup"] label{
      min-height:48px;
      border-radius:8px;
      padding:.14rem .65rem;
      border:1px solid transparent;
      transition:.12s ease;
      font-weight:600;
      font-size:15px;
    }
    [data-testid="stSidebar"] [role="radiogroup"] label:hover{background:#1b2028;}
    [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked){
      background:#1b2942;
      border-color:#344562;
    }

    /* Reference-inspired dashboard: restrained charcoal and blue. */
    .sidebar-brand{display:flex;align-items:center;gap:12px;margin:8px 0 24px;}
    .brand-icon{width:44px;height:44px;display:grid;place-items:center;flex:none;
      background:#111722;border:1px solid #2b3039;border-radius:10px;color:#80aafa;font-size:26px;}
    .brand-title{font-size:17px;font-weight:750;letter-spacing:-.3px;line-height:1.25;}
    .brand-subtitle{font-size:12px;color:#9ba3b0!important;margin-top:6px;}
    .st-key-main_page [role="radiogroup"] label{position:relative;padding-left:.65rem!important;
      margin:0;min-height:46px!important;border-left:3px solid transparent;box-sizing:border-box;}
    .st-key-main_page [role="radiogroup"] label:has(input:checked){background:#1b2942!important;
      border-color:#243550!important;border-left-color:#5a8df6!important;}
    .st-key-main_page [role="radiogroup"] label:has(input:focus-visible){outline:2px solid #80aafa;outline-offset:2px;}
    .home-hero{padding:2px 0 32px;border-bottom:1px solid #282c32;margin-bottom:0;}
    .home-kicker{font-size:14px;font-weight:650;color:#8aaff5;margin-bottom:10px;}
    .home-heading{font-size:40px;font-weight:800;letter-spacing:-1.75px;color:#f5f7fa;line-height:1.18;margin:0 0 10px;}
    .home-desc{font-size:16px;color:#adb4c0;line-height:1.65;}
    .home-card{height:168px;border:1px solid #2c3038;border-radius:12px;
      padding:22px;background:#15181d;box-sizing:border-box;}
    .home-card-icon{width:44px;height:44px;display:grid;place-items:center;border-radius:11px;
      background:#1b2943;color:#91b6ff;font-size:24px;line-height:1;margin-bottom:13px;}
    .home-card-title{font-size:19px;font-weight:750;letter-spacing:-.55px;color:#f5f7fa;margin-bottom:5px;}
    .home-card-desc{font-size:14px;line-height:1.55;color:#a9b1bd;word-break:keep-all;}
    .home-section{margin:25px 0 1px;font-size:20px;font-weight:750;color:#f5f7fa;letter-spacing:-.5px;}
    .st-key-home_primary [data-testid="stVerticalBlock"],
    .st-key-home_quick [data-testid="stVerticalBlock"]{gap:0!important;}
    .st-key-home_primary [data-testid="stHorizontalBlock"],
    .st-key-home_quick [data-testid="stHorizontalBlock"]{gap:16px!important;}
    .st-key-home_primary button,.st-key-home_quick button{
      width:100%;border:1px solid #30343c!important;background:#15181d!important;
      border-radius:8px!important;min-height:44px!important;font-size:14px!important;font-weight:500!important;
      color:#e1e6ee!important;}
    .st-key-home_primary button:hover,.st-key-home_quick button:hover{
      background:#1b2942!important;border-color:#658fe4!important;color:#fff!important;}
    .st-key-home_primary button:focus-visible,.st-key-home_quick button:focus-visible{
      outline:2px solid #83a9ff!important;outline-offset:2px;}
    @media(max-width:700px){
      .home-heading{font-size:32px;}
      .home-desc{font-size:14px;}
      .home-hero{padding-bottom:20px;}
      .home-card{height:auto;min-height:146px;padding:19px;}
      .st-key-home_primary [data-testid="stHorizontalBlock"],
      .st-key-home_quick [data-testid="stHorizontalBlock"]{flex-wrap:wrap!important;gap:12px!important;}
      .st-key-home_primary [data-testid="stColumn"],
      .st-key-home_quick [data-testid="stColumn"]{width:100%!important;flex:1 1 100%!important;min-width:0!important;}
    }

    /* Native widgets */
    .stApp [data-baseweb="select"] > div{
      border-radius:8px!important;
      border:1px solid #D8D8D8!important;
      background:#FFFFFF!important;
      color:#111111!important;
      box-shadow:none!important;
    }
    .stApp [data-baseweb="select"] *{
      color:#111111!important;
      fill:#111111!important;
    }
    .stApp [data-baseweb="input"],
    .stApp [data-baseweb="base-input"]{
      border-radius:8px!important;
      border:1px solid #D8D8D8!important;
      background:#FFFFFF!important;
      color:#111111!important;
      box-shadow:none!important;
    }
    .stApp input{
      background:#FFFFFF!important;
      color:#111111!important;
      -webkit-text-fill-color:#111111!important;
      caret-color:#111111!important;
    }
    .stApp input::placeholder{
      color:#8A8A8A!important;
      -webkit-text-fill-color:#8A8A8A!important;
      opacity:1!important;
    }
    .stApp textarea{
      border-radius:8px!important;
      border:1px solid #303030!important;
      background:#15181d!important;
      color:#FFFFFF!important;
      -webkit-text-fill-color:#FFFFFF!important;
      box-shadow:none!important;
    }
    .stApp textarea::placeholder{
      color:#888!important;
      -webkit-text-fill-color:#888!important;
      opacity:1!important;
    }
    .stApp [data-baseweb="popover"],
    .stApp [role="listbox"]{
      background:#FFFFFF!important;
    }
    .stApp [data-baseweb="popover"] *,
    .stApp [role="listbox"] *,
    .stApp [role="option"] *{
      color:#111111!important;
      fill:#111111!important;
    }

    /* Preserve the native expand control (inside stToolbar) on touch screens
       and when desktop users collapse the sidebar. Only hide the right-side actions. */
    header[data-testid="stHeader"]{
      background:#0d0f12!important;
      height:3rem!important;
      min-height:3rem!important;
    }
    div[data-testid="stToolbar"]{
      display:flex!important;
      min-height:3rem!important;
      align-items:center!important;
    }
    div[data-testid="stToolbarActions"],
    div[data-testid="stDecoration"],
    div[data-testid="stStatusWidget"]{
      display:none!important;
    }
    [data-testid="stExpandSidebarButton"],
    [data-testid="stSidebarCollapseButton"] button{
      color:#fff!important;
      min-width:44px!important;
      min-height:44px!important;
      background:#171717!important;
      border:1px solid #414141!important;
      border-radius:8px!important;
      touch-action:manipulation;
    }
    [data-testid="stExpandSidebarButton"] *,
    [data-testid="stSidebarCollapseButton"] button *{
      color:#fff!important;
      fill:#fff!important;
    }
    .st-key-mobile_nav{display:none!important;}

    [data-testid="stAppViewContainer"],
    [data-testid="stMain"]{
      background:#0d0f12!important;
    }

    .stApp .stDownloadButton button,.stApp .stButton button,.stApp .stLinkButton a{
      border-radius:8px;
      border:1px solid #343434;
      background:#15181d;
      color:#F4F4F4!important;
      font-weight:700;
      min-height:40px;
      box-shadow:none;
    }
    .stApp .stDownloadButton button:hover,.stApp .stButton button:hover,.stApp .stLinkButton a:hover{
      background:#1b2942;border-color:#658fe4;color:#fff!important;
    }
    .stApp button[kind="primary"]{
      background:#4375cf!important;color:#fff!important;border-color:#4375cf!important;
    }
    .stApp [data-testid="stDataFrame"]{
      border:1px solid #292929;border-radius:9px;overflow:hidden;background:#15181d;
    }
    .stApp [data-testid="stExpander"]{
      background:#15181d;border:1px solid #252525;border-radius:9px;
    }
    .stApp [data-testid="stAlert"]{
      border-radius:8px;border:1px solid #2C2C2C;background:#0A0A0A!important;
    }

    .stApp [data-testid="stAlert"] [role="alert"]{background:#181818!important;color:#F4F4F4!important;}
    .stApp [data-testid="stAlert"] p{color:inherit!important;}

    /* Links on light native surfaces stay dark; dark custom cards stay white */
    .stApp a{color:#111!important;}
    .stApp a:hover{color:#000!important;text-decoration:underline;}
    .stApp .apt-name a,.stApp .broker-name a,
    [data-testid="stSidebar"] a,
    .stApp .stLinkButton a{
      color:#fff!important;
    }
    .stApp [data-testid="stDataFrame"] a,
    .stApp [data-testid="stTable"] a{
      color:#111!important;
    }

    .apt-card,.broker-card{background:#15181d;border:1px solid #252525;border-radius:9px;padding:17px 18px;margin-bottom:10px;}
    .movein{font-size:.9rem;font-weight:700;color:#dadada;}
    .apt-name,.broker-name{font-size:1.06rem;font-weight:800;margin:6px 0 9px;}
    .apt-name a,.broker-name a{color:#fff!important;text-decoration:none;border-bottom:1px solid #4b4b4b;}
    .meta{font-size:.91rem;line-height:1.68;color:#999;}
    .source-box{padding:.85rem 1rem;border-radius:9px;border:1px solid #262626;background:#15181d;margin:.3rem 0 1rem;}

    @media(max-width:820px){
      .block-container{padding:3.5rem 1rem 2rem!important;}
      .st-key-mobile_nav{
        display:flex!important;
        flex-direction:column!important;
        border:1px solid #343434;
        background:#0C0C0C;
        border-radius:12px;
        padding:12px 14px;
        margin-bottom:10px;
        gap:4px!important;
      }
      .st-key-mobile_nav [data-baseweb="select"] > div{min-height:48px!important;}
      .st-key-mobile_nav [data-baseweb="select"] *{font-size:16px!important;}
      [data-testid="stSidebar"][data-collapsed="false"]{max-width:92vw;}
      [data-testid="stSidebar"] [data-testid="stSidebarResizeHandle"]{display:none;}

    }
    </style>''', unsafe_allow_html=True)


def normalize_key(k):
    k = (k or '').strip()
    for _ in range(2):
        d = unquote(k)
        if d == k:
            break
        k = d
    return k


def get_secret(name, default=''):
    try:
        return os.environ.get(name) or st.secrets.get(name, default)
    except Exception:
        return os.environ.get(name, default)


def get_api_key():
    return normalize_key(get_secret('APPLYHOME_SERVICE_KEY', ''))


def clean_int(v):
    d = re.sub(r'[^\d]', '', str(v))
    return int(d) if d else 0


def normalize_movein(v):
    value = str(v or '').strip()
    match = re.search(r'(\d{4})[년 ./-]+(\d{1,2})', value)
    digits = re.sub(r'[^\d]', '', value)
    if match:
        year, month = map(int, match.groups())
    elif len(digits) >= 6:
        year, month = int(digits[:4]), int(digits[4:6])
    else:
        return None
    return f'{year:04d}-{month:02d}' if 1900 <= year <= 2200 and 1 <= month <= 12 else None


def guess_sigungu(a):
    for w in str(a or '').split():
        if w.endswith(('시', '군', '구')) and not w.endswith(('특별시', '광역시')):
            return w
    return ''


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_applyhome(key):
    if not key:
        return pd.DataFrame()
    # 2024년 입주 단지의 수년 전 모집공고까지 포함하고, 해가 바뀌어도 과거 자료를 잃지 않는다.
    start = f'{APT_FIRST_YEAR - 5}-01-01'
    end = date.today().strftime('%Y-%m-%d')
    rows = []
    for page in range(1, 51):
        params = {
            'page': page, 'perPage': 500, 'returnType': 'JSON', 'serviceKey': normalize_key(key),
            'cond[RCRIT_PBLANC_DE::GTE]': start, 'cond[RCRIT_PBLANC_DE::LTE]': end
        }
        r = requests.get(APPLYHOME_API, params=params, timeout=30)
        if r.status_code == 401:
            raise RuntimeError('청약홈 인증키 오류(401)')
        r.raise_for_status()
        data = r.json()
        batch = data.get('data', [])
        rows.extend(batch)
        total = int(data.get('totalCount', len(rows)) or len(rows))
        if len(rows) >= total or len(batch) < 500:
            break
    out = []
    for x in rows:
        mv = normalize_movein(x.get('MVN_PREARNGE_YM'))
        if not mv or mv < APT_MOVEIN_START:
            continue
        out.append({
            '입주예정월': mv, '시도': x.get('SUBSCRPT_AREA_CODE_NM') or '',
            '시군구': guess_sigungu(x.get('HSSPLY_ADRES')), '단지명': x.get('HOUSE_NM') or '',
            '세대수': clean_int(x.get('TOT_SUPLY_HSHLDCO')), '시공사': x.get('CNSTRCT_ENTRPS_NM') or '',
            '주소': x.get('HSSPLY_ADRES') or '', '출처': '청약홈', '원문': x.get('PBLANC_URL') or '',
            '최근확인': date.today().isoformat(), '검증상태': '공식 API'
        })
    return pd.DataFrame(out)


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_lh_url(url):
    r = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=30)
    r.raise_for_status()
    def select_table(text):
        for table in pd.read_html(io.StringIO(text)):
            table.columns = [str(c).replace('\n', ' ').strip() for c in table.columns]
            if '지역' in table.columns and any('지구명' in c for c in table.columns) and any('입주예정' in c for c in table.columns):
                return table
        return pd.DataFrame()
    tables = [select_table(r.text)]
    pages = max([int(n) for n in re.findall(r'goPaging\((\d+)\)', r.text)] or [1])
    from concurrent.futures import ThreadPoolExecutor
    def next_page(page):
        response = requests.get(url, params={'currPage': page}, headers={'User-Agent': 'Mozilla/5.0'}, timeout=30)
        response.raise_for_status()
        return select_table(response.text)
    with ThreadPoolExecutor(max_workers=4) as pool:
        tables.extend(pool.map(next_page, range(2, pages + 1)))
    target = pd.concat([t for t in tables if not t.empty], ignore_index=True) if any(not t.empty for t in tables) else pd.DataFrame()
    if target.empty:
        return pd.DataFrame()
    def fc(k):
        return next((c for c in target.columns if k in str(c)), None)
    f = pd.DataFrame({
        '시도': target[fc('지역')].astype(str).str.strip(),
        '단지명': target[fc('지구명')].astype(str).str.strip(),
        '세대수': target[fc('공급호수')].map(clean_int),
        '입주예정월': target[fc('입주예정')].map(normalize_movein)
    })
    f = f[(f['단지명'] != '') & f['입주예정월'].notna()].groupby(
        ['시도', '단지명', '입주예정월'], as_index=False).agg(세대수=('세대수', 'sum'))
    f['시군구'] = ''
    f['시공사'] = 'LH'
    f['주소'] = ''
    f['출처'] = 'LH청약플러스'
    f['원문'] = url
    f['최근확인'] = date.today().isoformat()
    f['검증상태'] = '공식 공급계획'
    return f[['입주예정월', '시도', '시군구', '단지명', '세대수', '시공사', '주소', '출처', '원문', '최근확인', '검증상태']]


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_lh():
    frames, errors = [], []
    for url in (LH_URL, 'https://apply.lh.or.kr/lhapply/apply/noti/sp/list.do?sUppAisTpCd=05&mi=201523'):
        try:
            frames.append(fetch_lh_url(url))
        except Exception as exc:
            errors.append(str(exc))
    if not frames:
        raise RuntimeError('LH 공급계획 연결 실패: ' + '; '.join(errors))
    return pd.concat(frames, ignore_index=True)


def load_supplement():
    if not SUPPLEMENT_PATH.exists():
        return pd.DataFrame()
    f = pd.read_csv(SUPPLEMENT_PATH, encoding='utf-8-sig')
    f['세대수'] = f['세대수'].map(clean_int)
    return f


def nname(v):
    return re.sub(r'[^가-힣A-Za-z0-9]', '', str(v or '')).lower()


def clean_apt_name(v):
    """청약 공고 제목에서 실제 단지명 검색에 방해되는 문구를 제거한다.

    예: '명지화전 우방아이유쉘 우선분양전환 후 잔여세대(2차)'
        -> '명지화전 우방아이유쉘'

    실제 단지명의 '2차', '3차' 등이 잘못 지워지지 않도록 공고성 문구를
    우선 제거하고, 그 뒤에 붙은 차수 표기만 정리한다.
    """
    s = re.sub(r'\s+', ' ', str(v or '')).strip()
    if not s:
        return ''

    original = s

    # 제목 앞뒤의 따옴표/공고 표시 정리
    s = s.strip(' \t\r\n"\'“”‘’')

    # 청약/재공급 공고에 자주 붙는 문구. 실제 단지명 뒤에 붙는 경우부터 잘라낸다.
    notice_patterns = [
        r'\s*우선분양전환\s*후\s*잔여세대.*$',
        r'\s*분양전환\s*후\s*잔여세대.*$',
        r'\s*우선분양전환.*$',
        r'\s*계약취소주택.*$',
        r'\s*취소주택\s*재공급.*$',
        r'\s*취소후\s*재공급.*$',
        r'\s*무순위(?:\s*\(사후\))?.*$',
        r'\s*임의공급.*$',
        r'\s*잔여세대.*$',
        r'\s*추가모집.*$',
        r'\s*추가입주자모집.*$',
        r'\s*추가\s*입주자모집.*$',
        r'\s*입주자모집공고.*$',
        r'\s*입주자\s*모집공고.*$',
        r'\s*예비입주자.*$',
        r'\s*특별공급.*$',
        r'\s*일반공급.*$',
        r'\s*선착순.*$',
        r'\s*재공급.*$',
    ]
    for pat in notice_patterns:
        cleaned = re.sub(pat, '', s, flags=re.IGNORECASE).strip()
        if cleaned != s:
            s = cleaned
            break

    # 공고성 문구가 제거된 경우에만 끝에 남은 '(2차)', '[3차]' 같은 차수 표기를 제거.
    if s != original.strip(' \t\r\n"\'“”‘’'):
        s = re.sub(r'\s*[\(\[]\s*\d+\s*차\s*[\)\]]\s*$', '', s).strip()
        s = re.sub(r'\s+\d+\s*차\s*$', '', s).strip()

    # 괄호 안에 공고 문구만 있는 경우도 제거한다.
    s = re.sub(
        r'\s*[\(\[]\s*(?:무순위(?:\s*사후)?|잔여세대|임의공급|계약취소주택|재공급|추가모집)'
        r'(?:\s*\d+\s*차)?\s*[\)\]]\s*$',
        '', s, flags=re.IGNORECASE
    ).strip()

    return re.sub(r'\s+', ' ', s).strip(' -_/') or original


NAVER_MAP_OVERRIDES = {
    # 단지별로 확인된 지도 위치, 거래유형, 중개사 표시 설정 등을 그대로 유지한다.
    '강릉자이파인베뉴': 'https://fin.land.naver.com/map?layer=NobwRAlgJmBcYGMD2BbADgGwKYA8D6UWALgIYQZgA0YaJATiSgM5zjLrY4CSMsAjAGYAHAHYhQgL7UmWeggAWABXqMWscKQBGcMEQYA7JiQREISfWAkSAukA&tradeTypes=A1&realEstateTypes=A05-A06-A07-C02-C03-E03-D02-A01&center=3AzQGQ-2ATv7c&zoom=17.010685565515594&showRealtors=true',
}


NAVER_COMPLEX_OVERRIDES = {
    # 확인된 네이버 단지번호는 직접 단지 페이지로 연결.
    '영종오션파크모아엘가그랑데': '154081',
}


def naver_apt_url(row):
    """렌더링 중 외부 네이버 API 호출 없이 즉시 링크를 만든다.

    카드마다 네이버 검색 API를 호출하면 최대 50회 외부 요청이 발생해
    페이지 로딩이 크게 느려지므로, 확인된 complexNo 또는 저장된 링크를
    우선 사용하고 나머지는 네이버 부동산 검색 링크로 보낸다.
    """
    name = clean_apt_name(row.get('단지명', ''))
    key = nname(name)

    map_url = NAVER_MAP_OVERRIDES.get(key, '')
    if map_url:
        return map_url

    complex_no = NAVER_COMPLEX_OVERRIDES.get(key, '')
    if complex_no:
        return f'https://new.land.naver.com/complexes/{complex_no}'

    saved_url = str(row.get('_naver_url', '') or '').strip()
    if saved_url:
        return saved_url

    return naver_search_url(name, row.get('시도', ''), row.get('시군구', ''))


def dedup(f):
    x = f.copy()
    x['_k'] = x['시도'].fillna('') + '|' + x['단지명'].map(nname) + '|' + x['입주예정월'].fillna('')
    p = {'공식 보완DB': 0, '청약홈': 1, 'LH청약플러스': 2}
    x['_p'] = x['출처'].map(lambda s: p.get(str(s), 9))
    return x.sort_values(['_k', '_p']).drop_duplicates('_k').drop(columns=['_k', '_p'])


@st.cache_data(show_spinner=False, max_entries=20)
def excel_bytes(f, sheet_name='DB'):
    b = io.BytesIO()
    with pd.ExcelWriter(b, engine='openpyxl') as w:
        f.to_excel(w, index=False, sheet_name=sheet_name[:31])
    return b.getvalue()


@st.cache_resource(show_spinner=False)
def apartment_source_cache():
    # Shared by browser sessions in this process, rather than by one visitor.
    from threading import Lock
    return {"lock": Lock(), "sources": {}}


def refresh_apartment_sources(api_key, force=False):
    """Refresh due sources once, preserving last successful data on errors."""
    from time import monotonic
    state = apartment_source_cache()
    frames, errors = [], []
    with state["lock"]:
        sources = [("LH", fetch_lh, ())]
        if api_key:
            sources.insert(0, ("청약홈", fetch_applyhome, (api_key,)))
        else:
            errors.append("청약홈 API 키 미설정")
        for name, loader, args in sources:
            entry = state["sources"].setdefault(name, {})
            now = monotonic()
            if force or now >= entry.get("next_attempt", 0):
                try:
                    if force:
                        loader.clear()
                        if name == "LH":
                            fetch_lh_url.clear()
                    fresh = loader(*args)
                    if fresh.empty:
                        raise ValueError("empty response")
                    entry["data"] = fresh.copy()
                    entry["error"] = ""
                    entry["next_attempt"] = monotonic() + 86400
                except Exception as exc:
                    # Exception text can contain a credential-bearing request URL.
                    entry["error"] = f"{name} 갱신 실패 ({type(exc).__name__})"
                    entry["next_attempt"] = monotonic() + 300
            if "data" in entry:
                frames.append(entry["data"].copy())
            if entry.get("error"):
                errors.append(entry["error"])
    return frames, errors


def prepare_apartment_display(frames):
    combined = pd.concat(frames, ignore_index=True).fillna('')
    combined['시도'] = combined['시도'].map(normalize_sido)
    df = dedup(combined)
    df['세대수'] = pd.to_numeric(df['세대수'], errors='coerce').fillna(0).astype(int)
    df = df[(df['세대수'] >= 300) & (df['입주예정월'] >= APT_MOVEIN_START)].copy()
    # 화면/검색용 실제 단지명. 원본 공고명은 '원공고단지명'으로 보존한다.
    df['원공고단지명'] = df['단지명']
    df['단지명'] = df['단지명'].map(clean_apt_name)

    # LH 공급계획에는 실제 아파트명이 아니라 '지구명 + 블록명(A1/A2 등)'만 있는 행이 있다.
    # 아파트명 중심 화면에서는 이런 미확정 블록명을 제외하고 실제 단지명이 확인된 행만 표시한다.
    lh_block_only = (
        df['출처'].astype(str).eq('LH청약플러스')
        & df['주소'].astype(str).str.strip().eq('')
        & df['단지명'].astype(str).str.contains(
            r'\b[A-Z]{1,2}\s*\d+(?:-\d+)?\s*
    st.title('🏢 전국 신규 아파트 입주 DB')
    st.caption('2024년 1월부터 · 300세대 이상 · 공식 입주예정월 기준 (과거 실제 입주 여부는 별도 확인)')
    st.caption('과거 연도는 공고 및 확보된 보완 자료 기준이며 전국 전수 수집을 보장하지 않습니다.')
    s = load_supplement()
    snapshot_path = BASE_DIR / 'apartment_snapshot.csv'
    cached = pd.read_csv(snapshot_path, encoding='utf-8-sig').fillna('') if snapshot_path.exists() else pd.DataFrame()
    api_key = get_api_key()
    refresh_live = st.button('🔄 최신 공식자료 실시간 갱신', key='apt_live_refresh')

    # The first visitor loads real sources automatically. Subsequent sessions
    # and filter changes reuse the shared cache; refresh each source daily
    # on demand, and retry failed sources after five minutes.
    with st.spinner('최신 공식자료 확인 중...'):
        live_parts, errs = refresh_apartment_sources(api_key, force=refresh_live)
    frames = [s] + live_parts + [cached]
    frames = [x for x in frames if isinstance(x, pd.DataFrame) and not x.empty]
    if live_parts and not errs:
        if refresh_live:
            st.success('최신 공식자료 갱신 완료')
        st.caption('⚡ 공식자료 자동 갱신 · 이후 검색조건을 변경해도 캐시를 사용합니다.')
    elif live_parts:
        st.warning('일부 출처를 갱신하지 못해 마지막 확인 자료와 저장 DB를 함께 표시합니다.')
    else:
        st.warning('실시간 공식자료 연결 실패 · 저장된 DB를 표시합니다. 전체 단지가 아닐 수 있습니다.')

    if not frames:
        st.error('입주정보를 불러오지 못했습니다.')
        return

    df = prepare_apartment_display(frames)
    this = pd.Timestamp.today().strftime('%Y-%m')
    m3 = (pd.Timestamp.today() + pd.DateOffset(months=3)).strftime('%Y-%m')
    c1, c2, c3, c4 = st.columns(4)
    c1.metric('등록 단지', f'{len(df):,}개')
    c2.metric('이번 달 입주', f"{(df['입주예정월'] == this).sum():,}개")
    c3.metric('3개월 내 입주', f"{((df['입주예정월'] >= this) & (df['입주예정월'] <= m3)).sum():,}개")
    c4.metric('공식 보완', f"{(df['출처'] == '공식 보완DB').sum():,}개")

    with st.sidebar:
        st.header('🔎 아파트 검색 조건')
        sido = st.selectbox('시도', ['전체'] + sorted(df['시도'].dropna().unique().tolist()), key='apt_sido')
        data_years = [int(str(x)[:4]) for x in df['입주예정월'].dropna() if str(x)[:4].isdigit()]
        last_year = max([date.today().year] + data_years)
        years = [str(y) for y in range(APT_FIRST_YEAR, last_year + 1)]
        year = st.selectbox('입주연도', ['전체'] + years, key='apt_year')
        month = st.selectbox('입주월', ['전체'] + [f'{i:02d}' for i in range(1, 13)], key='apt_month')
        minhh = st.number_input('최소 세대수', min_value=300, value=300, step=100, key='apt_minhh')
        kw = st.text_input('단지명/주소/시공사 검색', key='apt_kw')
    f = filter_apartments(df, sido, year, month, minhh, kw)
    st.subheader(f'검색 결과 · {len(f):,}개 단지')
    if f.empty and year != '전체' and int(year) < date.today().year:
        st.info('해당 검색 조건에서 확인된 과거 입주 자료가 없습니다. 공식 데이터 갱신 또는 검색 조건 변경 후 다시 확인해 주세요.')
    render_charts(f)
    view_mode = st.radio('보기 방식', ['📱 모바일 보기', '📋 표 보기'], horizontal=True, key='apt_view_mode')
    page_context = (sido, year, month, minhh, kw)
    if view_mode == '📱 모바일 보기':
        page, pages, start, end = apartment_page(len(f), 'apt_mobile_page', page_context)
        if f.empty:
            st.info('조건에 맞는 단지가 없습니다.')
        for number, (_, r) in enumerate(f.iloc[start:end].iterrows(), start=start + 1):
            naver_url = naver_apt_url(r)
            st.markdown(
                f"<div class='apt-card'><div class='movein'>{number:,}번 · 📅 {r['입주예정월']} 입주예정</div>"
                f"<div class='apt-name'><a href='{html.escape(naver_url, quote=True)}' target='_blank' rel='noopener noreferrer'>{html.escape(str(r['단지명']))}</a></div>"
                f"<div class='meta'>📍 {html.escape(str(r['시도']))} {html.escape(str(r['시군구']))}<br>🏠 {int(r['세대수']):,}세대<br>🏗️ {html.escape(str(r['시공사']))}<br>🔎 {html.escape(str(r['출처']))} · {html.escape(str(r['검증상태']))}</div></div>",
                unsafe_allow_html=True
            )
            if r.get('원문'):
                with st.expander('상세정보'):
                    st.write('주소:', r.get('주소', ''))
                    original_name = str(r.get('원공고단지명', '') or '').strip()
                    if original_name and original_name != str(r.get('단지명', '') or '').strip():
                        st.write('원 공고명:', original_name)
                    st.link_button('공식 원문 보기', r['원문'], width='stretch')
        apartment_pager(page, pages, 'apt_mobile_page')
    else:
        table_f = f.copy()
        if not table_f.empty:
            table_f['_naver_url'] = table_f.apply(naver_apt_url, axis=1)
        render_table(table_f, context=page_context)
    if st.button('⬇️ Excel 다운로드 준비', key='apt_prepare_excel'):
        st.session_state['apt_excel_ready'] = True
    if st.session_state.get('apt_excel_ready'):
        st.download_button('⬇️ 현재 검색결과 Excel 다운로드', excel_bytes(f, '입주DB'), file_name=f'전국_300세대이상_입주예정_{date.today()}.xlsx', mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', width='stretch')
    if errs:
        with st.expander('일부 출처 오류'):
            for e in errs: st.write('•', e)


# ------------------------- 신규 부동산중개사무소 DB -------------------------
BROKER_ALIASES = {
    '중개사무소명': ['중개사무소명', '상호명', '사무소명', 'office_name'],
    '개설등록번호': ['개설등록번호', '중개업등록번호', '등록번호', 'registration_number'],
    '대표자명': ['대표자명', '중개업자명', '대표자', 'representative_name'],
    '전화번호': ['전화번호', '연락처', 'phone'],
    '개설등록일자': ['개설등록일자', '등록일자', '개업일자', '개업일', 'registration_date'],
    '소재지도로명주소': ['소재지도로명주소', '도로명주소', 'road_address'],
    '소재지지번주소': ['소재지지번주소', '지번주소', 'jibun_address'],
    '개업공인중개사종별구분': ['개업공인중개사종별구분', '종별구분', 'office_type'],
    '위도': ['위도', 'latitude'], '경도': ['경도', 'longitude'],
    '데이터기준일자': ['데이터기준일자', '기준일자', 'data_date'],
    '영업상태': ['영업상태', '상태', 'business_status']
}


def _pick_col(df, aliases):
    norm = {str(c).strip().replace(' ', ''): c for c in df.columns}
    for a in aliases:
        k = a.strip().replace(' ', '')
        if k in norm:
            return norm[k]
    return None


def normalize_broker_df(raw):
    if raw is None or raw.empty:
        return pd.DataFrame()
    x = raw.copy()
    out = pd.DataFrame(index=x.index)
    for target, aliases in BROKER_ALIASES.items():
        c = _pick_col(x, aliases)
        out[target] = x[c] if c is not None else ''
    for c in out.columns:
        if c not in ('개설등록일자', '위도', '경도'):
            out[c] = out[c].fillna('').astype(str).str.strip()
    out['개설등록일자_dt'] = pd.to_datetime(out['개설등록일자'], errors='coerce', format='mixed')
    # 1900-01-01 등 지자체의 무효 기본값은 신규판정에서 제외
    out.loc[out['개설등록일자_dt'] < pd.Timestamp('1980-01-01'), '개설등록일자_dt'] = pd.NaT
    out['주소'] = out['소재지지번주소'].where(out['소재지지번주소'].str.strip() != '', out['소재지도로명주소'])
    parsed = out['주소'].map(parse_admin_area)
    out[['시도','시군구','읍면동']] = pd.DataFrame(parsed.tolist(), index=out.index)
    out['지역'] = (out['시도'] + ' ' + out['시군구'] + ' ' + out['읍면동']).str.replace(r'\s+', ' ', regex=True).str.strip()
    out.loc[out['읍면동'].eq(''), '지역'] = (out['시도'] + ' ' + out['시군구']).str.replace(r'\s+', ' ', regex=True).str.strip()
    out['개설등록일자'] = out['개설등록일자_dt'].dt.strftime('%Y-%m-%d').fillna('')
    out = out[out['중개사무소명'].str.strip() != ''].copy()
    if '개설등록번호' in out:
        key = out['개설등록번호'].str.strip()
        fallback = out['중개사무소명'].map(nname) + '|' + out['주소'].map(nname)
        # 등록번호는 기관별로 재사용될 수 있어 사무소명과 주소를 함께 비교
        out['_dedup'] = key + '|' + fallback
        out = out.drop_duplicates('_dedup', keep='last').drop(columns='_dedup')
    return out


def parse_admin_area(address):
    s = re.sub(r'[,\s]+', ' ', str(address or '')).strip()
    if not s:
        return ('', '', '')
    tokens = s.split()
    sido = normalize_sido(tokens[0]) if tokens else ''
    sigungu_parts = []
    for t in tokens[1:4]:
        clean = re.sub(r'[()]', '', t)
        if clean.endswith(('시','군','구')):
            sigungu_parts.append(clean)
            if clean.endswith(('군','구')):
                break
        elif sigungu_parts:
            break
    sigungu = ' '.join(sigungu_parts)
    # 첫 법정동·읍·면을 우선한다. 101동 등 상세 건물 동번호가 행정구역을 덮어쓰지 않게 한다.
    candidates = re.findall(r'(?<![가-힣A-Za-z0-9])([가-힣][가-힣0-9·]*(?:동|읍|면|가))(?=[,\s\)])', s + ' ')
    town = next((c for c in candidates if c not in sigungu and c not in ('상가동', '근린생활시설동') and not c.endswith(('자동','도로동'))), '')
    return (sido, sigungu, town)


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_broker_url(url):
    r = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=60)
    r.raise_for_status()
    content = r.content
    ctype = (r.headers.get('content-type') or '').lower()
    if 'json' in ctype or str(url).lower().split('?')[0].endswith('.json'):
        obj = r.json()
        if isinstance(obj, list):
            return pd.DataFrame(obj)
        if isinstance(obj, dict):
            for k in ('data','items','records','result'):
                if isinstance(obj.get(k), list):
                    return pd.DataFrame(obj[k])
        raise ValueError('JSON에서 목록형 데이터를 찾지 못했습니다.')
    # CSV 인코딩 자동 시도
    for enc in ('utf-8-sig','cp949','euc-kr','utf-8'):
        try:
            return pd.read_csv(io.BytesIO(content), encoding=enc)
        except Exception:
            pass
    raise ValueError('CSV/JSON 형식을 읽지 못했습니다.')


def read_uploaded_broker(uploaded):
    if uploaded is None:
        return pd.DataFrame()
    name = uploaded.name.lower()
    data = uploaded.getvalue()
    if name.endswith(('.xlsx','.xls')):
        return pd.read_excel(io.BytesIO(data))
    for enc in ('utf-8-sig','cp949','euc-kr','utf-8'):
        try:
            return pd.read_csv(io.BytesIO(data), encoding=enc)
        except Exception:
            pass
    return pd.DataFrame()


@st.cache_data(show_spinner=False)
def load_local_broker_file(path_str, mtime_ns):
    raw = pd.read_csv(path_str, encoding='utf-8-sig', dtype=str, low_memory=False)
    return normalize_broker_df(raw)


def load_broker_source(uploaded=None):
    # 우선순위: 화면 업로드 > Secrets URL > 프로젝트 내 broker_offices.csv
    if uploaded is not None:
        raw = read_uploaded_broker(uploaded)
        return normalize_broker_df(raw), f'업로드 파일: {uploaded.name}'
    url = str(get_secret('BROKER_DATA_URL', '') or '').strip()
    if url:
        raw = fetch_broker_url(url)
        return normalize_broker_df(raw), 'BROKER_DATA_URL 자동연계'
    if BROKER_LOCAL_PATH.exists():
        df = load_local_broker_file(str(BROKER_LOCAL_PATH), BROKER_LOCAL_PATH.stat().st_mtime_ns)
        return df, '공공데이터포털 공식 자료 · 자동 갱신본'
    return pd.DataFrame(), '연결 대기'


@st.cache_data(show_spinner=False, max_entries=32)
def broker_area_stats(df, days=183, min_count=3):
    if df.empty:
        return pd.DataFrame(), pd.DataFrame()
    today = pd.Timestamp.now(tz='Asia/Seoul').tz_localize(None).normalize()
    start = today - pd.Timedelta(days=days - 1)
    recent = df[df['개설등록일자_dt'].between(start, today)].copy()
    recent = recent[recent['지역'].str.strip() != '']
    if recent.empty:
        return pd.DataFrame(), recent
    g = recent.groupby(['지역','시도','시군구','읍면동'], as_index=False).agg(
        신규수=('중개사무소명','count'),
        최근개업일=('개설등록일자_dt','max')
    )
    d7 = today - pd.Timedelta(days=6)
    today_counts = recent[recent['개설등록일자_dt'].eq(today)].groupby('지역').size()
    week_counts = recent[recent['개설등록일자_dt'].between(d7, today)].groupby('지역').size()
    g['오늘신규'] = g['지역'].map(today_counts).fillna(0).astype(int)
    g['7일신규'] = g['지역'].map(week_counts).fillna(0).astype(int)
    g['최근개업일'] = g['최근개업일'].dt.strftime('%Y-%m-%d')
    g = g[g['신규수'] >= min_count].copy()
    g['등급'] = g['신규수'].map(lambda n: '🔥 급증' if n >= 10 else ('⭐ 관심' if n >= 5 else '🆕 신규'))
    g = g.sort_values(['오늘신규','7일신규','신규수','최근개업일'], ascending=[False,False,False,False])
    return g, recent


@st.cache_data(show_spinner=False, max_entries=16)
def cached_broker_buildings(recent, min_count, strict_rooms=False):
    return (group_broker_buildings if strict_rooms else group_broker_address_clusters)(recent, min_count)


def broker_building_labels(details):
    # Link stored apartment and knowledge-industry-center records without
    # making new external requests when opening the brokerage menu.
    catalogs = []
    for path in (BASE_DIR / 'apartment_snapshot.csv', SUPPLEMENT_PATH, KIC_PATH):
        if path.exists():
            catalog = pd.read_csv(path, encoding='utf-8-sig', dtype=str).fillna('')
            if '단지명' in catalog:
                catalog['단지명'] = catalog['단지명'].map(clean_apt_name)
            catalogs.append(catalog)
    state = apartment_source_cache()
    with state['lock']:
        for entry in state['sources'].values():
            if 'data' in entry:
                catalog = entry['data'].copy()
                if '단지명' in catalog:
                    catalog['단지명'] = catalog['단지명'].map(clean_apt_name)
                catalogs.append(catalog)
    verified_path = BASE_DIR / 'broker_building_names.csv'
    verified = {}
    if verified_path.exists():
        names = pd.read_csv(verified_path, encoding='utf-8-sig', dtype=str).fillna('')
        verified = dict(zip(names['건물주소'], names['관련 단지·건물명']))
    return broker_related_building_names(details, catalogs, verified)


def render_broker_notes(source_name, show_meta, df=None, valid_dates=0, latest_data_date=''):
    st.divider()
    st.caption(f'📡 데이터 연결: {source_name}')
    meta_path = BASE_DIR / 'broker_source_meta.json'
    if meta_path.exists() and show_meta:
        meta = json.loads(meta_path.read_text(encoding='utf-8'))
        st.caption(f"공식 포털 다운로드 한도에 따라 {meta['raw_rows']:,}건을 수집한 자료입니다. 전국 전체를 포함하지 않으며, 등록·폐업 변동의 실시간 자료가 아닙니다.")
        st.caption('수집일: ' + meta['retrieved_at'] + ' · 출처: ' + meta['url'])
    st.caption('개설등록일은 행정상 등록일이며 실제 영업 시작일과 다를 수 있습니다. 전화번호 누락은 미확인으로 표시합니다.')
    st.caption('공식 개설등록일 기준 · 같은 주소지 또는 행정구역 내 신규 중개사무소 2곳 이상 전체 조회')
    if df is not None and not df.empty:
        if latest_data_date:
            st.caption(f"지역별 원천자료 기준일: {df['데이터기준일자'].min()} ~ {latest_data_date} · 유효 등록일 {valid_dates:,}건")
        else:
            st.caption(f'유효한 개설등록일자 {valid_dates:,}건')


def render_broker_db():
    st.title('🏠 신규 부동산중개사무소 DB')

    with st.sidebar:
        st.header('🏠 신규 부동산 조건')
        days = st.slider('최근 등록 조회 기간', 1, 365, 183, key='broker_days', help='신규 부동산 기본 기준은 최근 6개월(183일)입니다.')
        search_mode = st.radio('신규 업체 검색 방식', ['같은 주소지 · 모든 업체', '같은 건물 · 다른 호수', '지역별 신규 등록'], key='broker_group_mode_v2')
        building_mode = search_mode != '지역별 신규 등록'
        strict_rooms = search_mode == '같은 건물 · 다른 호수'
        if building_mode:
            min_count = st.number_input('건물 내 최소 신규 수' if not strict_rooms else '건물 내 최소 신규 호수', min_value=2, value=2, step=1, key='broker_address_min_v2')
        else:
            min_count = st.number_input('지역별 최소 신규 수', min_value=2, value=2, step=1, key='broker_region_min_v2')
        uploaded = st.file_uploader('중개사무소 CSV/XLSX 임시 업로드', type=['csv','xlsx','xls'], key='broker_upload')

    try:
        with st.spinner('부동산중개업 데이터 확인 중...'):
            df, source_name = load_broker_source(uploaded)
    except Exception as e:
        st.error(f'중개사무소 데이터 연결 오류: {e}')
        df, source_name = pd.DataFrame(), '연결 오류'

    if df.empty:
        st.warning('아직 부동산중개업 원천데이터가 연결되지 않았습니다. Streamlit Secrets에 BROKER_DATA_URL을 등록하거나, 왼쪽에서 전국공인중개사사무소 CSV를 업로드하면 즉시 작동합니다.')
        st.info('필요 컬럼: 중개사무소명, 개설등록번호, 개설등록일자, 소재지도로명주소/지번주소. 대표자명·전화번호는 있으면 함께 표시됩니다.')
        render_broker_notes(source_name, False)
        return

    valid_dates = df['개설등록일자_dt'].notna().sum()
    latest_data_date = ''
    if '데이터기준일자' in df and df['데이터기준일자'].astype(str).str.strip().ne('').any():
        latest_data_date = pd.to_datetime(df['데이터기준일자'], errors='coerce', format='mixed').max()
        latest_data_date = latest_data_date.strftime('%Y-%m-%d') if pd.notna(latest_data_date) else ''

    stats, recent = broker_area_stats(df, int(days), int(min_count))
    if building_mode:
        building_stats, building_details = cached_broker_buildings(recent, int(min_count), strict_rooms)
    today_ts = pd.Timestamp.now(tz='Asia/Seoul').tz_localize(None).normalize()
    c1,c2,c3,c4 = st.columns(4)
    c1.metric('수집된 중개사무소', f'{len(df):,}개')
    c2.metric(f'최근 {days}일 신규', f'{len(recent):,}개')
    if building_mode:
        c3.metric(f'{min_count}곳 이상 신규 주소지', f'{len(building_stats):,}곳')
    else:
        c3.metric(f'{min_count}개 이상 지역', f'{len(stats):,}곳')
    c4.metric('오늘 등록일인 업체', f"{(df['개설등록일자_dt'] == today_ts).sum():,}개")
    render_broker_charts(recent, today_ts, int(days))

    if building_mode:
        st.subheader(f'같은 건물 · 서로 다른 호수 {min_count}곳 이상' if strict_rooms else f'같은 주소지 · 신규 업체 {min_count}곳 이상')
        if strict_rooms:
            st.caption('서로 다른 명시된 호수만 비교합니다. 호수 미확인·중복 등록은 제외합니다.')
        else:
            st.caption('도로명·건물번호 또는 지번이 같은 신규 업체를 모두 포함합니다. 호수 미확인 업체도 포함하며 중복 등록은 제외합니다.')
        region_choices = ['전체'] + sorted(building_stats['시도'].dropna().unique().tolist())
        building_sido = st.selectbox('건물 조회 시도', region_choices, key='broker_building_sido')
        matched = building_stats.copy()
        if building_sido != '전체':
            matched = matched[matched['시도'].eq(building_sido)]
        all_matches = building_details[building_details['건물주소'].isin(matched['건물주소'])].copy()
        st.caption(f'조건에 맞는 주소지 {len(matched):,}곳 · 전체 신규 업체 {len(all_matches):,}개')
        if matched.empty:
            st.info('현재 수집 자료에서 조건에 맞는 건물이 없습니다. 조회 기간이나 시도를 변경해 보세요.')
        else:
            labels = broker_building_labels(all_matches)
            all_matches['관련 단지·건물명'] = all_matches['건물주소'].map(labels)
            summary_view = matched.copy()
            summary_view.insert(0, '관련 단지·건물명', summary_view['건물주소'].map(labels))
            st.dataframe(summary_view, hide_index=True, width='stretch', height=min(500, 80 + len(matched)*35))
            all_matches['주소지 신규업체수'] = all_matches['건물주소'].map(matched.set_index('건물주소')['신규업체수'])
            all_matches = all_matches.sort_values(['주소지 신규업체수', '건물주소', '호수', '개설등록일자_dt'], ascending=[False, True, True, False])
            chosen = st.selectbox('주소지별 신규 업체 상세', ['전체 결과'] + matched['건물주소'].tolist(), key='broker_building_selected_v2', format_func=lambda address: address if address == '전체 결과' else f'{labels[address]} · {address}')
            detail = all_matches if chosen == '전체 결과' else all_matches[all_matches['건물주소'].eq(chosen)]
            st.caption(f'상세 업체 {len(detail):,}개 · 해당 주소지의 모든 신규 업체')
            detail_cols = ['관련 단지·건물명', '주소지 신규업체수', '호수', '개설등록일자', '중개사무소명', '대표자명', '전화번호', '소재지도로명주소', '소재지지번주소']
            st.dataframe(detail[detail_cols].replace('', '미확인'), hide_index=True, width='stretch', height=min(600, 80 + len(detail)*35))
            if st.button('⬇️ 동일 건물 신규 업체 Excel 준비', key='broker_building_prepare'):
                st.session_state['broker_building_excel_ready'] = True
            if st.session_state.get('broker_building_excel_ready'):
                st.download_button('⬇️ 동일 건물 신규 업체 Excel 다운로드', excel_bytes(all_matches[detail_cols], '동일건물 신규업체'), file_name=f'신규부동산_동일건물_{days}일_{min_count}호이상_{date.today()}.xlsx', mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        st.divider()

    st.subheader('중개사무소 목록 · 최근 등록일순')
    region_options = ['전체'] + sorted(df['시도'].dropna().unique().tolist())
    selected_sido = st.selectbox('조회 시도', region_options, key='broker_list_sido')
    keyword = st.text_input('업체명·주소 검색', key='broker_list_keyword')
    recent_only = st.checkbox(f'최근 {days}일 등록 업체만 보기', value=False, key='broker_list_recent')
    listing = (recent if recent_only else df).copy()
    if selected_sido != '전체':
        listing = listing[listing['시도'].eq(selected_sido)]
    if keyword.strip():
        listing = listing[listing['중개사무소명'].str.contains(keyword.strip(), regex=False) | listing['주소'].str.contains(keyword.strip(), regex=False)]
    listing = listing.sort_values('개설등록일자_dt', ascending=False)
    list_cols = ['개설등록일자', '중개사무소명', '대표자명', '전화번호', '소재지도로명주소', '데이터기준일자']
    display_limit = st.selectbox('화면 표시 개수', [100, 300, 500, 1000], index=1, key='broker_display_limit')
    st.caption(f'조회 결과 {len(listing):,}개 · 화면에는 최대 {display_limit:,}개 표시, CSV는 필요할 때만 생성합니다.')
    table_preview = listing[list_cols].head(display_limit).replace('', '미확인')
    st.dataframe(table_preview, hide_index=True, width='stretch', height=450)
    if st.button('⬇️ 조회 업체 CSV 준비', key='broker_prepare_csv'):
        st.session_state['broker_csv_ready'] = True
    if st.session_state.get('broker_csv_ready'):
        table_all = listing[list_cols].replace('', '미확인')
        st.download_button('⬇️ 조회 업체 CSV 다운로드', table_all.to_csv(index=False).encode('utf-8-sig'), file_name='신규부동산_공식자료.csv', mime='text/csv')
    if recent.empty:
        st.info(f'수집 자료에서 최근 {days}일 등록 업체를 확인하지 못했습니다. 최근 등록 필터를 해제하면 기존 업체를 볼 수 있습니다.')
    if building_mode:
        render_broker_notes(source_name, uploaded is None, df, valid_dates, latest_data_date)
        return
    if stats.empty:
        st.info(f'수집 자료에서 최근 {days}일 등록 {min_count}개 이상인 지역은 확인되지 않았습니다.')
        render_broker_notes(source_name, uploaded is None, df, valid_dates, latest_data_date)
        return

    st.subheader(f'🔥 최근 {days}일 신규 {min_count}개 이상 지역')
    show_stats = stats[['지역','오늘신규','7일신규','신규수','최근개업일','등급']].rename(columns={'신규수':f'{days}일신규'})
    st.dataframe(show_stats, width="stretch", hide_index=True, height=min(650, 80 + len(show_stats)*35))

    if st.button('⬇️ 신규지역 Excel 준비', key='broker_prepare_summary_excel'):
        st.session_state['broker_summary_excel_ready'] = True
    if st.session_state.get('broker_summary_excel_ready'):
        st.download_button('⬇️ 신규지역 요약 Excel', excel_bytes(show_stats, '신규지역'), file_name=f'신규부동산_{days}일_{min_count}개이상_지역_{date.today()}.xlsx', mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', width="stretch")

    st.divider()
    region = st.selectbox('지역 상세보기', ['전체 결과'] + stats['지역'].tolist(), key='broker_region_v2')
    selected_stats = stats if region == '전체 결과' else stats[stats['지역'].eq(region)]
    detail = recent[recent['지역'].isin(selected_stats['지역'])].copy()
    detail['지역 신규업체수'] = detail['지역'].map(selected_stats.set_index('지역')['신규수'])
    detail = detail.sort_values(['지역 신규업체수','지역','개설등록일자_dt'], ascending=[False,True,False])
    d1,d2,d3 = st.columns(3)
    d1.metric(f'{days}일 신규', f"{int(selected_stats['신규수'].sum()):,}개")
    d2.metric('최근 7일', f"{int(selected_stats['7일신규'].sum()):,}개")
    d3.metric('오늘', f"{int(selected_stats['오늘신규'].sum()):,}개")

    cols = ['지역','지역 신규업체수','개설등록일자','중개사무소명','대표자명','전화번호','소재지도로명주소','개업공인중개사종별구분']
    st.dataframe(detail[cols], width="stretch", hide_index=True, height=min(600, 80 + len(detail)*35))
    if st.button('⬇️ 선택 지역 Excel 준비', key='broker_prepare_detail_excel'):
        st.session_state['broker_detail_excel_ready'] = True
    if st.session_state.get('broker_detail_excel_ready'):
        st.download_button('⬇️ 선택 지역 업체 Excel', excel_bytes(detail[cols], '중개사무소'), file_name=f"{re.sub(r'[^가-힣A-Za-z0-9_-]','_',region)}_신규중개사무소_{date.today()}.xlsx", mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', width="stretch")

    with st.expander('⚙️ 데이터 연결 안내'):
        st.markdown('''
**자동연계 방법**
Streamlit 앱의 Secrets에 아래처럼 등록하면 앱이 1시간 캐시 후 원천데이터를 다시 읽습니다.

```toml
BROKER_DATA_URL = "CSV 또는 JSON 원천데이터 URL"
```

전국공인중개사사무소 표준 컬럼은 자동 인식합니다. 원천데이터의 `개설등록일자`를 이용하므로 별도의 전날 파일이 없어도 최근 7일/30일 신규 집계가 가능합니다.
        ''')

    render_broker_notes(source_name, uploaded is None, df, valid_dates, latest_data_date)


# ------------------------- 지식산업센터 입주예정 DB -------------------------


@st.cache_data(show_spinner=False)
def load_kic_file(path_str, mtime_ns):
    df = pd.read_csv(path_str, dtype=str, encoding='utf-8-sig').fillna('')
    for col in KIC_COLUMNS:
        if col not in df.columns:
            df[col] = ''
    return df[KIC_COLUMNS].copy()


@st.cache_data(show_spinner=False)
def load_factory_registry(path_str, mtime_ns):
    return registry_frame(pd.read_csv(path_str, dtype=str, encoding='utf-8-sig').fillna(''))


def load_kic_db():
    parts = [load_kic_file(str(path), path.stat().st_mtime_ns)
             for path in (KIC_PATH, KIC_CANDIDATE_PATH) if path.exists()]
    result = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=KIC_COLUMNS)
    result = result.drop_duplicates(['센터명', '주소'], keep='first')
    if KIC_REGISTRY_PATH.exists():
        registry = load_factory_registry(str(KIC_REGISTRY_PATH), KIC_REGISTRY_PATH.stat().st_mtime_ns)
        return merge_registry(result, registry)
    return merge_registry(result, pd.DataFrame(columns=KIC_COLUMNS + EXTRA))


def render_kic_api_lookup(df):
    with st.expander('공식 API 조회 · 팩토리온 / 건축HUB', expanded=False):
        st.caption('실시간 등록공장 또는 건축인허가 원문 조회입니다. 조회 결과는 센터 입주일로 자동 확정하지 않습니다.')
        key = normalize_key(get_secret('DATA_GO_KR_API_KEY') or get_secret('KIC_SERVICE_KEY') or get_secret('APPLYHOME_SERVICE_KEY'))
        if not key:
            st.caption('서버 인증키 설정 필요: KIC_SERVICE_KEY 또는 기존 공공데이터포털 키')
            return
        a, b = st.tabs(['팩토리온 등록업체', '건축HUB 인허가'])
        with a:
            companies = sorted({str(v) for v in df['등록회사명'] if str(v) not in ('', '미확인')})
            company = st.selectbox('등록 회사명', ['직접 입력'] + companies, key='factory_company')
            with st.form('factory_api_lookup'):
                if company == '직접 입력':
                    company = st.text_input('회사명', key='factory_company_text')
                address = st.text_input('주소 조건 (선택)')
                page = st.number_input('조회 페이지', min_value=1, value=1, step=1, key='factory_api_page')
                submitted = st.form_submit_button('팩토리온 조회')
            if submitted:
                try:
                    rows, total = lookup_factory(key, company, address, page)
                    st.success(f'API 정상 응답 · 전체 {total:,}건 · 페이지 {page}')
                    fields = {'cmpnyNm': '회사명', 'rnAdres': '주소', 'cmpnyTelno': '회사전화번호', 'cvplChrgOrgnztNm': '관할기관'}
                    if rows:
                        st.dataframe(pd.DataFrame(rows).reindex(columns=fields).rename(columns=fields), hide_index=True, width='stretch')
                    else:
                        st.caption('일치하는 등록공장이 없습니다.')
                except APIError as exc:
                    st.warning(str(exc))
        with b:
            st.caption('법정동코드 앞 5자리(시군구), 뒤 5자리(법정동)를 입력합니다. 번지를 지정하면 해당 필지로 좁힙니다.')
            with st.form('permit_api_lookup'):
                x, y = st.columns(2)
                sigungu = x.text_input('시군구코드 (5자리)', max_chars=5)
                bjdong = y.text_input('법정동코드 (5자리)', max_chars=5)
                bun = x.text_input('본번 (선택)', max_chars=4)
                ji = y.text_input('부번 (선택)', max_chars=4)
                plat = st.selectbox('대지 구분', ['0', '1', '2'], format_func=lambda v: {'0':'대지','1':'산','2':'블록'}[v])
                page = st.number_input('조회 페이지', min_value=1, value=1, step=1, key='permit_api_page')
                submitted = st.form_submit_button('건축HUB 조회')
            if submitted:
                try:
                    rows, total = lookup_permit(key, sigungu.strip(), bjdong.strip(), bun.strip(), ji.strip(), plat, page)
                    st.success(f'API 정상 응답 · 전체 {total:,}건 · 페이지 {page}')
                    fields = {'bldNm':'건물명', 'platPlc':'대지 위치', 'mainPurpsCdNm':'주용도', 'archPmsDay':'허가일', 'stcnsSchedDay':'착공예정일', 'realStcnsDay':'실제 착공일', 'useAprDay':'사용승인일', 'totArea':'연면적'}
                    if rows:
                        st.dataframe(pd.DataFrame(rows).reindex(columns=fields).rename(columns=fields), hide_index=True, width='stretch')
                    else:
                        st.caption('조회된 인허가 정보가 없습니다.')
                except APIError as exc:
                    st.warning(str(exc))


def render_kic_notes(today):
    with st.expander('데이터 조회 및 수집 안내', expanded=False):
        st.caption('전국 · 향후 12개월 입주예정 우선 · 공사 중 신규 사업 포함 · 공식 근거 확인 자료만 등록')
        st.caption(f'조회 기간: {today} ~ {add_months(today, 12)} · 일자가 없는 YYYY-MM 자료는 월 단위로 판단합니다.')
        st.caption('전국 수집 범위를 지원합니다. 현재 등록 자료만 표시하며 전국 수집 완료를 의미하지 않습니다.')
        st.caption('준공예정일은 입주시작일이 아닙니다. 미확인 날짜는 추정하지 않습니다.')
        st.caption('일정 미확인 후보는 공식 자료에 사업이 확인됐으나 최신 현황·준공/입주일 재확인이 필요한 센터입니다.')
        st.caption('전국 원천자료: https://www.data.go.kr/data/15117154/fileData.do')
        st.caption(f'팩토리온 원천 목록 기준일: {BASIS}. 원천 상태는 현재 상태가 아니며, 등록회사명은 시행사와 다를 수 있습니다.')


def render_kic_db():
    st.title('🏭 전국 지식산업센터 입주예정 DB')
    today = pd.Timestamp.now(tz='Asia/Seoul').date()
    df = load_kic_db()
    if df.empty:
        st.info('공식 자료 검증을 완료한 지식산업센터가 아직 등록되지 않았습니다. knowledge_industry_centers.csv에 검증된 행을 추가하면 표시됩니다.')
        st.caption('과거 준공·입주 완료 센터를 임의로 포함하지 않습니다. 준공예정일과 실제 입주시작일은 별도로 관리합니다.')
        render_kic_notes(today)
        return

    metadata = df[EXTRA].copy()
    df = prepare_kic(df, today).join(metadata)
    df.loc[df['영업우선순위'].eq(9), '구분'] = '기간 외·완료'
    df['구분'] = df['구분'].replace('공사 중 · 일정 미확인', '신규 사업 후보 · 일정 미확인')
    with st.sidebar:
        st.header('🏭 지식산업센터 검색 조건')
        region = st.selectbox('시도', ['전체'] + SIDOS, key='kic_region')
        scope = st.selectbox('조회 범위', ['향후 12개월 + 미확인 후보', '향후 12개월', '일정 미확인 후보', '전체 보관자료'], key='kic_scope')
        status = st.selectbox('일정 구분', ['전체', '입주 예정', '준공 예정 · 입주일 미확인', '신규 사업 후보 · 일정 미확인'], key='kic_status')
        build_status = st.selectbox('원천 건축상태', ['전체', '건축중', '미착공', '미확인', '건축완료'], key='kic_build_status')
        year = st.selectbox('일정 연도', ['전체'] + sorted(set(df.loc[df['일정월'].str.match(r'\d{4}-\d{2}'), '일정월'].str[:4])), key='kic_year')
        month = st.selectbox('일정 월', ['전체'] + [f'{m:02d}' for m in range(1, 13)], key='kic_month')
        keyword = st.text_input('센터명·주소·시행사·시공사 검색', key='kic_keyword')
    if scope == '향후 12개월 + 미확인 후보':
        df = df[df['구분'].ne('기간 외·완료')]
    elif scope == '향후 12개월':
        df = df[df['구분'].isin(['입주 예정', '준공 예정 · 입주일 미확인'])]
    elif scope == '일정 미확인 후보':
        df = df[df['구분'].eq('신규 사업 후보 · 일정 미확인')]
    if build_status != '전체':
        df = df[df['원천 건축상태'].eq(build_status)]
    if year != '전체':
        df = df[df['일정월'].str[:4].eq(year)]
    if month != '전체':
        df = df[df['일정월'].str[5:7].eq(month)]
    if region != '전체':
        df = df[df['시도'].eq(region)]
    if status != '전체':
        df = df[df['구분'].eq(status)]
    if keyword.strip():
        cols = ['센터명', '주소', '시행사', '시공사', '등록회사명']
        df = df[df[cols].astype(str).apply(lambda c: c.str.contains(keyword.strip(), case=False, regex=False)).any(axis=1)]
    df = df.assign(_sort_date=df['입주시작일_dt'].fillna(df['준공예정일_dt']))
    df = df.sort_values(['_sort_date', '영업우선순위', '센터명'], na_position='last')
    c1, c2, c3, c4 = st.columns(4)
    c1.metric('조회 센터', f'{len(df):,}개')
    c2.metric('입주 예정', f"{df['구분'].eq('입주 예정').sum():,}개")
    c3.metric('준공 예정', f"{df['구분'].eq('준공 예정 · 입주일 미확인').sum():,}개")
    c4.metric('일정 미확인 후보', f"{df['구분'].eq('신규 사업 후보 · 일정 미확인').sum():,}개")
    render_kic_charts(df)
    st.subheader('지식산업센터 목록')
    view = df[['구분'] + KIC_COLUMNS + EXTRA].replace('', '미확인').drop(columns=['영업우선순위'])
    view.insert(0, '번호', range(1, len(view) + 1))
    view['위치'] = view.apply(lambda row: 'https://map.naver.com/p/search/' + quote(str(row['센터명']) + ' ' + str(row['주소']), safe=''), axis=1) if len(view) else pd.Series(dtype=str)
    kic_view = st.radio('보기 방식', ['📋 표 보기', '📱 모바일 보기'], horizontal=True, key='kic_view_mode')
    if view.empty:
        st.info('조회 조건에 맞는 센터가 없습니다.')
    else:
        page, pages, start, end = apartment_page(len(view), 'kic_list_page', (region, scope, status, build_status, year, month, keyword, kic_view))
        subset = view.iloc[start:end]
        if kic_view == '📱 모바일 보기':
            for _, row in subset.iterrows():
                with st.container(border=True):
                    st.markdown(f"**{row['번호']}번 · {html.escape(row['구분'])}**")
                    st.markdown(f"[{html.escape(row['센터명'])}]({row['위치']})")
                    st.write(row['주소'])
                    st.write('준공예정:', row['준공예정일'], ' / 입주시작:', row['입주시작일'])
                    st.write('시행사:', row['시행사'], ' / 시공사:', row['시공사'])
                    st.write('등록 회사:', row['등록회사명'], ' / 원천 기준일:', row['원천 기준일'])
                    st.caption(row['사업상태'] + ' · ' + row['검증상태'])
                    if row['출처URL'].startswith(('https://', 'http://')):
                        st.link_button('공식 출처 보기', row['출처URL'])
        else:
            cols = ['번호', '센터명', '구분', '시도', '시군구', '준공예정일', '입주시작일', '주소', '등록회사명', '시행사', '시공사', '연락처', '원천 건축상태', '원천 기준일', '사업상태', '검증상태', '위치', '출처URL']
            st.dataframe(subset[cols], hide_index=True, width='stretch', height=min(650, 80 + 35*len(subset)),
                         column_config={'위치': st.column_config.LinkColumn('네이버 지도', display_text='지도 보기'),
                                        '출처URL': st.column_config.LinkColumn('공식 출처', display_text='원문 보기')})
        apartment_pager(page, pages, 'kic_list_page')
    if st.button('⬇️ 지식산업센터 Excel 준비', key='kic_prepare_excel'):
        st.session_state['kic_excel_ready'] = True
    if st.session_state.get('kic_excel_ready'):
        st.download_button('⬇️ 검색결과 Excel 다운로드', excel_bytes(view, '지식산업센터'),
                           file_name=f'지식산업센터_입주예정_{date.today()}.xlsx',
                           mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                           width="stretch")
    render_kic_api_lookup(df)
    render_kic_notes(today)



PAGES = ['홈', '아파트 입주 DB', '신규 부동산 DB', '지식산업센터 DB']


def sync_navigation(source, target):
    # Streamlit callbacks execute before the next page is rendered.
    value = st.session_state.get(source, PAGES[0])
    if value in PAGES:
        st.session_state[target] = value


def open_page(page, region_mode=False):
    """Update both navigation controls before the next Streamlit render."""
    if page in PAGES:
        st.session_state['main_page'] = page
        st.session_state['mobile_page'] = page
        if region_mode:
            st.session_state['broker_group_mode_v2'] = '지역별 신규 등록'


def home_card(icon, name, description, button, page, key, region_mode=False):
    st.markdown(f'''<div class="home-card">
      <div class="home-card-icon" aria-hidden="true">{html.escape(icon)}</div>
      <div class="home-card-title">{html.escape(name)}</div>
      <div class="home-card-desc">{html.escape(description)}</div>
    </div>''', unsafe_allow_html=True)
    st.button(button, key=key, width='stretch', on_click=open_page,
              args=(page, region_mode))


def home_apartment_preview():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    today = datetime.now(ZoneInfo('Asia/Seoul')).date()
    until = (pd.Timestamp(today) + pd.DateOffset(months=1)).date()
    snapshot = BASE_DIR / 'apartment_snapshot.csv'
    saved = pd.read_csv(snapshot, encoding='utf-8-sig').fillna('') if snapshot.exists() else pd.DataFrame()
    live, errors = refresh_apartment_sources(get_api_key())
    frames = [f for f in [load_supplement(), *live, saved] if isinstance(f, pd.DataFrame) and not f.empty]
    if not frames:
        return pd.DataFrame(), today, until, True
    df = prepare_apartment_display(frames)
    months = df['입주예정월'].astype(str)
    df = df.loc[(df['세대수'] >= 500) & months.between(today.strftime('%Y-%m'), until.strftime('%Y-%m'))].copy()
    return df, today, until, bool(errors)


def render_home_apartment_list(df, today, until, incomplete):
    st.markdown('<div class="home-section">1개월 내 입주예정 아파트 · 500세대 이상</div>', unsafe_allow_html=True)
    if df.empty:
        st.caption('현재 확보된 자료에 해당 단지가 없습니다.')
    else:
        rows = []
        for i, (_, row) in enumerate(df.iterrows(), 1):
            url = html.escape(naver_apt_url(row), quote=True)
            name = html.escape(str(row['단지명']))
            region = html.escape(str(row['시도']) + ' ' + str(row['시군구']))
            month = html.escape(str(row['입주예정월']))
            rows.append(f'<tr><td>{i}</td><td><a href="{url}" target="_blank" rel="noopener noreferrer">{name}</a></td><td>{region}</td><td>{int(row["세대수"]):,}</td><td>{month}</td><td>입주 예정</td></tr>')
        st.markdown('<div style="overflow-x:auto;border:1px solid #2c3038;border-radius:12px;padding:10px;background:#15191f"><table style="width:100%;min-width:650px;font-size:14px"><thead><tr><th>순번</th><th>단지명</th><th>지역</th><th>세대수</th><th>입주예정월</th><th>상태</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>', unsafe_allow_html=True)
    st.caption(f'{today} ~ {until} · 월 단위 자료는 해당 기간과 겹치는 입주예정월을 포함합니다.' + (' · 일부 출처 연결 실패: 확보 자료 기준' if incomplete else ' · 확보 자료 기준'))


def render_home():
    try:
        preview, today, until, incomplete = home_apartment_preview()
    except Exception:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        today = datetime.now(ZoneInfo('Asia/Seoul')).date()
        until = (pd.Timestamp(today) + pd.DateOffset(months=1)).date()
        preview, incomplete = pd.DataFrame(), True
    st.markdown('''<div class="home-hero">
        <div class="home-kicker">부동산 데이터 플랫폼</div>
        <h1 class="home-heading">전국입주 DB</h1>
        <div class="home-desc">아파트 입주 일정, 신규 부동산, 지식산업센터 정보를 한눈에 확인하세요.</div>
    </div>''', unsafe_allow_html=True)
    with st.container(key='home_primary'):
        c1, c2, c3 = st.columns(3)
        with c1:
            count = len(preview)
            total = int(preview['세대수'].sum()) if count else 0
            largest = int(preview['세대수'].max()) if count else 0
            stats = f'{count:,}개 · {total:,}세대 · 최대 {largest:,}세대' if count else '해당 단지 없음 또는 자료 미확인'
            home_card('▥', '아파트 입주 DB', '1개월 내 입주예정 | 500세대 이상 · ' + stats,
                      '아파트 입주 DB 열기 →', '아파트 입주 DB', 'home_apt')
        with c2:
            home_card('⊞', '신규 부동산 DB', '신규 부동산 데이터를 조회합니다.',
                      '신규 부동산 DB 열기 →', '신규 부동산 DB', 'home_broker')
        with c3:
            home_card('▧', '지식산업센터 DB', '지식산업센터 정보를 조회합니다.',
                      '지식산업센터 DB 열기 →', '지식산업센터 DB', 'home_kic')
    st.markdown('<div class="home-section">빠른 메뉴</div>', unsafe_allow_html=True)
    with st.container(key='home_quick'):
        left, right = st.columns(2)
        with left:
            home_card('⌕', '입주 단지 검색', '아파트 입주 예정 단지를 찾습니다.',
                      '입주 단지 검색 →', '아파트 입주 DB', 'home_search')
        with right:
            home_card('◎', '지역별 조회', '지역별 신규 부동산 데이터를 조회합니다.',
                      '지역별 조회 →', '신규 부동산 DB', 'home_region', True)

    render_home_apartment_list(preview, today, until, incomplete)


def main():
    configure_page()
    if st.session_state.get('main_page') not in PAGES:
        st.session_state['main_page'] = PAGES[0]
    if st.session_state.get('mobile_page') not in PAGES:
        st.session_state['mobile_page'] = st.session_state['main_page']

    with st.sidebar:
        st.markdown('''<div class="sidebar-brand">
          <img class="brand-icon" src="data:image/webp;base64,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" alt="" style="object-fit:contain;background:transparent;border:0;">
          <div><div class="brand-title">APT-SUNHO</div>
            <div class="brand-subtitle">부동산 데이터 플랫폼</div></div>
        </div>''', unsafe_allow_html=True)
        page = st.radio(
            '메뉴', PAGES, index=None, key='main_page', label_visibility='collapsed',
            on_change=sync_navigation, args=('main_page', 'mobile_page')
        )
        if page != '홈':
            st.divider()

    # Visible on small screens, independently of whether the sidebar is open.
    with st.container(key='mobile_nav'):
        st.selectbox(
            '메뉴 바로가기', PAGES, index=None, key='mobile_page',
            on_change=sync_navigation, args=('mobile_page', 'main_page')
        )
        st.caption('검색 조건은 왼쪽 상단 메뉴 버튼에서 설정하세요.')

    if page == '홈':
        render_home()

    elif page == '아파트 입주 DB':
        render_apartment_db()
    elif page == '신규 부동산 DB':
        render_broker_db()
    elif page == '지식산업센터 DB':
        render_kic_db()

    st.caption('전국입주 DB · 공식/공공 원천데이터 기반')


if __name__ == '__main__':
    main()
,
            regex=True,
            na=False
        )
    )
    df = df[~lh_block_only].copy()

    # 아파트 입주 DB에서는 임대주택 계열을 제외한다.
    rental_pattern = (
        r'행복주택|국민임대|영구임대|통합공공임대|공공임대|장기전세|'
        r'고령자복지|고령자주택|고령자|일자리연계|일자리|뉴스테이|'
        r'매입임대|전세임대|임대주택'
    )
    rental_rows = (
        df['단지명'].astype(str).str.contains(rental_pattern, regex=True, na=False)
        | df['원공고단지명'].astype(str).str.contains(rental_pattern, regex=True, na=False)
    )
    df = df[~rental_rows].copy()

    df = df.sort_values(['입주예정월', '시도', '단지명'])
    return df


def render_apartment_db():
    st.title('🏢 전국 신규 아파트 입주 DB')
    st.caption('2024년 1월부터 · 300세대 이상 · 공식 입주예정월 기준 (과거 실제 입주 여부는 별도 확인)')
    st.caption('과거 연도는 공고 및 확보된 보완 자료 기준이며 전국 전수 수집을 보장하지 않습니다.')
    s = load_supplement()
    snapshot_path = BASE_DIR / 'apartment_snapshot.csv'
    cached = pd.read_csv(snapshot_path, encoding='utf-8-sig').fillna('') if snapshot_path.exists() else pd.DataFrame()
    api_key = get_api_key()
    refresh_live = st.button('🔄 최신 공식자료 실시간 갱신', key='apt_live_refresh')

    # The first visitor loads real sources automatically. Subsequent sessions
    # and filter changes reuse the shared cache; refresh each source daily
    # on demand, and retry failed sources after five minutes.
    with st.spinner('최신 공식자료 확인 중...'):
        live_parts, errs = refresh_apartment_sources(api_key, force=refresh_live)
    frames = [s] + live_parts + [cached]
    frames = [x for x in frames if isinstance(x, pd.DataFrame) and not x.empty]
    if live_parts and not errs:
        if refresh_live:
            st.success('최신 공식자료 갱신 완료')
        st.caption('⚡ 공식자료 자동 갱신 · 이후 검색조건을 변경해도 캐시를 사용합니다.')
    elif live_parts:
        st.warning('일부 출처를 갱신하지 못해 마지막 확인 자료와 저장 DB를 함께 표시합니다.')
    else:
        st.warning('실시간 공식자료 연결 실패 · 저장된 DB를 표시합니다. 전체 단지가 아닐 수 있습니다.')

    if not frames:
        st.error('입주정보를 불러오지 못했습니다.')
        return

    df = prepare_apartment_display(frames)
    this = pd.Timestamp.today().strftime('%Y-%m')
    m3 = (pd.Timestamp.today() + pd.DateOffset(months=3)).strftime('%Y-%m')
    c1, c2, c3, c4 = st.columns(4)
    c1.metric('등록 단지', f'{len(df):,}개')
    c2.metric('이번 달 입주', f"{(df['입주예정월'] == this).sum():,}개")
    c3.metric('3개월 내 입주', f"{((df['입주예정월'] >= this) & (df['입주예정월'] <= m3)).sum():,}개")
    c4.metric('공식 보완', f"{(df['출처'] == '공식 보완DB').sum():,}개")

    with st.sidebar:
        st.header('🔎 아파트 검색 조건')
        sido = st.selectbox('시도', ['전체'] + sorted(df['시도'].dropna().unique().tolist()), key='apt_sido')
        data_years = [int(str(x)[:4]) for x in df['입주예정월'].dropna() if str(x)[:4].isdigit()]
        last_year = max([date.today().year] + data_years)
        years = [str(y) for y in range(APT_FIRST_YEAR, last_year + 1)]
        year = st.selectbox('입주연도', ['전체'] + years, key='apt_year')
        month = st.selectbox('입주월', ['전체'] + [f'{i:02d}' for i in range(1, 13)], key='apt_month')
        minhh = st.number_input('최소 세대수', min_value=300, value=300, step=100, key='apt_minhh')
        kw = st.text_input('단지명/주소/시공사 검색', key='apt_kw')
    f = filter_apartments(df, sido, year, month, minhh, kw)
    st.subheader(f'검색 결과 · {len(f):,}개 단지')
    if f.empty and year != '전체' and int(year) < date.today().year:
        st.info('해당 검색 조건에서 확인된 과거 입주 자료가 없습니다. 공식 데이터 갱신 또는 검색 조건 변경 후 다시 확인해 주세요.')
    render_charts(f)
    view_mode = st.radio('보기 방식', ['📱 모바일 보기', '📋 표 보기'], horizontal=True, key='apt_view_mode')
    page_context = (sido, year, month, minhh, kw)
    if view_mode == '📱 모바일 보기':
        page, pages, start, end = apartment_page(len(f), 'apt_mobile_page', page_context)
        if f.empty:
            st.info('조건에 맞는 단지가 없습니다.')
        for number, (_, r) in enumerate(f.iloc[start:end].iterrows(), start=start + 1):
            naver_url = naver_apt_url(r)
            st.markdown(
                f"<div class='apt-card'><div class='movein'>{number:,}번 · 📅 {r['입주예정월']} 입주예정</div>"
                f"<div class='apt-name'><a href='{html.escape(naver_url, quote=True)}' target='_blank' rel='noopener noreferrer'>{html.escape(str(r['단지명']))}</a></div>"
                f"<div class='meta'>📍 {html.escape(str(r['시도']))} {html.escape(str(r['시군구']))}<br>🏠 {int(r['세대수']):,}세대<br>🏗️ {html.escape(str(r['시공사']))}<br>🔎 {html.escape(str(r['출처']))} · {html.escape(str(r['검증상태']))}</div></div>",
                unsafe_allow_html=True
            )
            if r.get('원문'):
                with st.expander('상세정보'):
                    st.write('주소:', r.get('주소', ''))
                    original_name = str(r.get('원공고단지명', '') or '').strip()
                    if original_name and original_name != str(r.get('단지명', '') or '').strip():
                        st.write('원 공고명:', original_name)
                    st.link_button('공식 원문 보기', r['원문'], width='stretch')
        apartment_pager(page, pages, 'apt_mobile_page')
    else:
        table_f = f.copy()
        if not table_f.empty:
            table_f['_naver_url'] = table_f.apply(naver_apt_url, axis=1)
        render_table(table_f, context=page_context)
    if st.button('⬇️ Excel 다운로드 준비', key='apt_prepare_excel'):
        st.session_state['apt_excel_ready'] = True
    if st.session_state.get('apt_excel_ready'):
        st.download_button('⬇️ 현재 검색결과 Excel 다운로드', excel_bytes(f, '입주DB'), file_name=f'전국_300세대이상_입주예정_{date.today()}.xlsx', mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', width='stretch')
    if errs:
        with st.expander('일부 출처 오류'):
            for e in errs: st.write('•', e)


# ------------------------- 신규 부동산중개사무소 DB -------------------------
BROKER_ALIASES = {
    '중개사무소명': ['중개사무소명', '상호명', '사무소명', 'office_name'],
    '개설등록번호': ['개설등록번호', '중개업등록번호', '등록번호', 'registration_number'],
    '대표자명': ['대표자명', '중개업자명', '대표자', 'representative_name'],
    '전화번호': ['전화번호', '연락처', 'phone'],
    '개설등록일자': ['개설등록일자', '등록일자', '개업일자', '개업일', 'registration_date'],
    '소재지도로명주소': ['소재지도로명주소', '도로명주소', 'road_address'],
    '소재지지번주소': ['소재지지번주소', '지번주소', 'jibun_address'],
    '개업공인중개사종별구분': ['개업공인중개사종별구분', '종별구분', 'office_type'],
    '위도': ['위도', 'latitude'], '경도': ['경도', 'longitude'],
    '데이터기준일자': ['데이터기준일자', '기준일자', 'data_date'],
    '영업상태': ['영업상태', '상태', 'business_status']
}


def _pick_col(df, aliases):
    norm = {str(c).strip().replace(' ', ''): c for c in df.columns}
    for a in aliases:
        k = a.strip().replace(' ', '')
        if k in norm:
            return norm[k]
    return None


def normalize_broker_df(raw):
    if raw is None or raw.empty:
        return pd.DataFrame()
    x = raw.copy()
    out = pd.DataFrame(index=x.index)
    for target, aliases in BROKER_ALIASES.items():
        c = _pick_col(x, aliases)
        out[target] = x[c] if c is not None else ''
    for c in out.columns:
        if c not in ('개설등록일자', '위도', '경도'):
            out[c] = out[c].fillna('').astype(str).str.strip()
    out['개설등록일자_dt'] = pd.to_datetime(out['개설등록일자'], errors='coerce', format='mixed')
    # 1900-01-01 등 지자체의 무효 기본값은 신규판정에서 제외
    out.loc[out['개설등록일자_dt'] < pd.Timestamp('1980-01-01'), '개설등록일자_dt'] = pd.NaT
    out['주소'] = out['소재지지번주소'].where(out['소재지지번주소'].str.strip() != '', out['소재지도로명주소'])
    parsed = out['주소'].map(parse_admin_area)
    out[['시도','시군구','읍면동']] = pd.DataFrame(parsed.tolist(), index=out.index)
    out['지역'] = (out['시도'] + ' ' + out['시군구'] + ' ' + out['읍면동']).str.replace(r'\s+', ' ', regex=True).str.strip()
    out.loc[out['읍면동'].eq(''), '지역'] = (out['시도'] + ' ' + out['시군구']).str.replace(r'\s+', ' ', regex=True).str.strip()
    out['개설등록일자'] = out['개설등록일자_dt'].dt.strftime('%Y-%m-%d').fillna('')
    out = out[out['중개사무소명'].str.strip() != ''].copy()
    if '개설등록번호' in out:
        key = out['개설등록번호'].str.strip()
        fallback = out['중개사무소명'].map(nname) + '|' + out['주소'].map(nname)
        # 등록번호는 기관별로 재사용될 수 있어 사무소명과 주소를 함께 비교
        out['_dedup'] = key + '|' + fallback
        out = out.drop_duplicates('_dedup', keep='last').drop(columns='_dedup')
    return out


def parse_admin_area(address):
    s = re.sub(r'[,\s]+', ' ', str(address or '')).strip()
    if not s:
        return ('', '', '')
    tokens = s.split()
    sido = normalize_sido(tokens[0]) if tokens else ''
    sigungu_parts = []
    for t in tokens[1:4]:
        clean = re.sub(r'[()]', '', t)
        if clean.endswith(('시','군','구')):
            sigungu_parts.append(clean)
            if clean.endswith(('군','구')):
                break
        elif sigungu_parts:
            break
    sigungu = ' '.join(sigungu_parts)
    # 첫 법정동·읍·면을 우선한다. 101동 등 상세 건물 동번호가 행정구역을 덮어쓰지 않게 한다.
    candidates = re.findall(r'(?<![가-힣A-Za-z0-9])([가-힣][가-힣0-9·]*(?:동|읍|면|가))(?=[,\s\)])', s + ' ')
    town = next((c for c in candidates if c not in sigungu and c not in ('상가동', '근린생활시설동') and not c.endswith(('자동','도로동'))), '')
    return (sido, sigungu, town)


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_broker_url(url):
    r = requests.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=60)
    r.raise_for_status()
    content = r.content
    ctype = (r.headers.get('content-type') or '').lower()
    if 'json' in ctype or str(url).lower().split('?')[0].endswith('.json'):
        obj = r.json()
        if isinstance(obj, list):
            return pd.DataFrame(obj)
        if isinstance(obj, dict):
            for k in ('data','items','records','result'):
                if isinstance(obj.get(k), list):
                    return pd.DataFrame(obj[k])
        raise ValueError('JSON에서 목록형 데이터를 찾지 못했습니다.')
    # CSV 인코딩 자동 시도
    for enc in ('utf-8-sig','cp949','euc-kr','utf-8'):
        try:
            return pd.read_csv(io.BytesIO(content), encoding=enc)
        except Exception:
            pass
    raise ValueError('CSV/JSON 형식을 읽지 못했습니다.')


def read_uploaded_broker(uploaded):
    if uploaded is None:
        return pd.DataFrame()
    name = uploaded.name.lower()
    data = uploaded.getvalue()
    if name.endswith(('.xlsx','.xls')):
        return pd.read_excel(io.BytesIO(data))
    for enc in ('utf-8-sig','cp949','euc-kr','utf-8'):
        try:
            return pd.read_csv(io.BytesIO(data), encoding=enc)
        except Exception:
            pass
    return pd.DataFrame()


@st.cache_data(show_spinner=False)
def load_local_broker_file(path_str, mtime_ns):
    raw = pd.read_csv(path_str, encoding='utf-8-sig', dtype=str, low_memory=False)
    return normalize_broker_df(raw)


def load_broker_source(uploaded=None):
    # 우선순위: 화면 업로드 > Secrets URL > 프로젝트 내 broker_offices.csv
    if uploaded is not None:
        raw = read_uploaded_broker(uploaded)
        return normalize_broker_df(raw), f'업로드 파일: {uploaded.name}'
    url = str(get_secret('BROKER_DATA_URL', '') or '').strip()
    if url:
        raw = fetch_broker_url(url)
        return normalize_broker_df(raw), 'BROKER_DATA_URL 자동연계'
    if BROKER_LOCAL_PATH.exists():
        df = load_local_broker_file(str(BROKER_LOCAL_PATH), BROKER_LOCAL_PATH.stat().st_mtime_ns)
        return df, '공공데이터포털 공식 자료 · 자동 갱신본'
    return pd.DataFrame(), '연결 대기'


@st.cache_data(show_spinner=False, max_entries=32)
def broker_area_stats(df, days=183, min_count=3):
    if df.empty:
        return pd.DataFrame(), pd.DataFrame()
    today = pd.Timestamp.now(tz='Asia/Seoul').tz_localize(None).normalize()
    start = today - pd.Timedelta(days=days - 1)
    recent = df[df['개설등록일자_dt'].between(start, today)].copy()
    recent = recent[recent['지역'].str.strip() != '']
    if recent.empty:
        return pd.DataFrame(), recent
    g = recent.groupby(['지역','시도','시군구','읍면동'], as_index=False).agg(
        신규수=('중개사무소명','count'),
        최근개업일=('개설등록일자_dt','max')
    )
    d7 = today - pd.Timedelta(days=6)
    today_counts = recent[recent['개설등록일자_dt'].eq(today)].groupby('지역').size()
    week_counts = recent[recent['개설등록일자_dt'].between(d7, today)].groupby('지역').size()
    g['오늘신규'] = g['지역'].map(today_counts).fillna(0).astype(int)
    g['7일신규'] = g['지역'].map(week_counts).fillna(0).astype(int)
    g['최근개업일'] = g['최근개업일'].dt.strftime('%Y-%m-%d')
    g = g[g['신규수'] >= min_count].copy()
    g['등급'] = g['신규수'].map(lambda n: '🔥 급증' if n >= 10 else ('⭐ 관심' if n >= 5 else '🆕 신규'))
    g = g.sort_values(['오늘신규','7일신규','신규수','최근개업일'], ascending=[False,False,False,False])
    return g, recent


@st.cache_data(show_spinner=False, max_entries=16)
def cached_broker_buildings(recent, min_count, strict_rooms=False):
    return (group_broker_buildings if strict_rooms else group_broker_address_clusters)(recent, min_count)


def broker_building_labels(details):
    # Link stored apartment and knowledge-industry-center records without
    # making new external requests when opening the brokerage menu.
    catalogs = []
    for path in (BASE_DIR / 'apartment_snapshot.csv', SUPPLEMENT_PATH, KIC_PATH):
        if path.exists():
            catalog = pd.read_csv(path, encoding='utf-8-sig', dtype=str).fillna('')
            if '단지명' in catalog:
                catalog['단지명'] = catalog['단지명'].map(clean_apt_name)
            catalogs.append(catalog)
    state = apartment_source_cache()
    with state['lock']:
        for entry in state['sources'].values():
            if 'data' in entry:
                catalog = entry['data'].copy()
                if '단지명' in catalog:
                    catalog['단지명'] = catalog['단지명'].map(clean_apt_name)
                catalogs.append(catalog)
    verified_path = BASE_DIR / 'broker_building_names.csv'
    verified = {}
    if verified_path.exists():
        names = pd.read_csv(verified_path, encoding='utf-8-sig', dtype=str).fillna('')
        verified = dict(zip(names['건물주소'], names['관련 단지·건물명']))
    return broker_related_building_names(details, catalogs, verified)


def render_broker_notes(source_name, show_meta, df=None, valid_dates=0, latest_data_date=''):
    st.divider()
    st.caption(f'📡 데이터 연결: {source_name}')
    meta_path = BASE_DIR / 'broker_source_meta.json'
    if meta_path.exists() and show_meta:
        meta = json.loads(meta_path.read_text(encoding='utf-8'))
        st.caption(f"공식 포털 다운로드 한도에 따라 {meta['raw_rows']:,}건을 수집한 자료입니다. 전국 전체를 포함하지 않으며, 등록·폐업 변동의 실시간 자료가 아닙니다.")
        st.caption('수집일: ' + meta['retrieved_at'] + ' · 출처: ' + meta['url'])
    st.caption('개설등록일은 행정상 등록일이며 실제 영업 시작일과 다를 수 있습니다. 전화번호 누락은 미확인으로 표시합니다.')
    st.caption('공식 개설등록일 기준 · 같은 주소지 또는 행정구역 내 신규 중개사무소 2곳 이상 전체 조회')
    if df is not None and not df.empty:
        if latest_data_date:
            st.caption(f"지역별 원천자료 기준일: {df['데이터기준일자'].min()} ~ {latest_data_date} · 유효 등록일 {valid_dates:,}건")
        else:
            st.caption(f'유효한 개설등록일자 {valid_dates:,}건')


def render_broker_db():
    st.title('🏠 신규 부동산중개사무소 DB')

    with st.sidebar:
        st.header('🏠 신규 부동산 조건')
        days = st.slider('최근 등록 조회 기간', 1, 365, 183, key='broker_days', help='신규 부동산 기본 기준은 최근 6개월(183일)입니다.')
        search_mode = st.radio('신규 업체 검색 방식', ['같은 주소지 · 모든 업체', '같은 건물 · 다른 호수', '지역별 신규 등록'], key='broker_group_mode_v2')
        building_mode = search_mode != '지역별 신규 등록'
        strict_rooms = search_mode == '같은 건물 · 다른 호수'
        if building_mode:
            min_count = st.number_input('건물 내 최소 신규 수' if not strict_rooms else '건물 내 최소 신규 호수', min_value=2, value=2, step=1, key='broker_address_min_v2')
        else:
            min_count = st.number_input('지역별 최소 신규 수', min_value=2, value=2, step=1, key='broker_region_min_v2')
        uploaded = st.file_uploader('중개사무소 CSV/XLSX 임시 업로드', type=['csv','xlsx','xls'], key='broker_upload')

    try:
        with st.spinner('부동산중개업 데이터 확인 중...'):
            df, source_name = load_broker_source(uploaded)
    except Exception as e:
        st.error(f'중개사무소 데이터 연결 오류: {e}')
        df, source_name = pd.DataFrame(), '연결 오류'

    if df.empty:
        st.warning('아직 부동산중개업 원천데이터가 연결되지 않았습니다. Streamlit Secrets에 BROKER_DATA_URL을 등록하거나, 왼쪽에서 전국공인중개사사무소 CSV를 업로드하면 즉시 작동합니다.')
        st.info('필요 컬럼: 중개사무소명, 개설등록번호, 개설등록일자, 소재지도로명주소/지번주소. 대표자명·전화번호는 있으면 함께 표시됩니다.')
        render_broker_notes(source_name, False)
        return

    valid_dates = df['개설등록일자_dt'].notna().sum()
    latest_data_date = ''
    if '데이터기준일자' in df and df['데이터기준일자'].astype(str).str.strip().ne('').any():
        latest_data_date = pd.to_datetime(df['데이터기준일자'], errors='coerce', format='mixed').max()
        latest_data_date = latest_data_date.strftime('%Y-%m-%d') if pd.notna(latest_data_date) else ''

    stats, recent = broker_area_stats(df, int(days), int(min_count))
    if building_mode:
        building_stats, building_details = cached_broker_buildings(recent, int(min_count), strict_rooms)
    today_ts = pd.Timestamp.now(tz='Asia/Seoul').tz_localize(None).normalize()
    c1,c2,c3,c4 = st.columns(4)
    c1.metric('수집된 중개사무소', f'{len(df):,}개')
    c2.metric(f'최근 {days}일 신규', f'{len(recent):,}개')
    if building_mode:
        c3.metric(f'{min_count}곳 이상 신규 주소지', f'{len(building_stats):,}곳')
    else:
        c3.metric(f'{min_count}개 이상 지역', f'{len(stats):,}곳')
    c4.metric('오늘 등록일인 업체', f"{(df['개설등록일자_dt'] == today_ts).sum():,}개")
    render_broker_charts(recent, today_ts, int(days))

    if building_mode:
        st.subheader(f'같은 건물 · 서로 다른 호수 {min_count}곳 이상' if strict_rooms else f'같은 주소지 · 신규 업체 {min_count}곳 이상')
        if strict_rooms:
            st.caption('서로 다른 명시된 호수만 비교합니다. 호수 미확인·중복 등록은 제외합니다.')
        else:
            st.caption('도로명·건물번호 또는 지번이 같은 신규 업체를 모두 포함합니다. 호수 미확인 업체도 포함하며 중복 등록은 제외합니다.')
        region_choices = ['전체'] + sorted(building_stats['시도'].dropna().unique().tolist())
        building_sido = st.selectbox('건물 조회 시도', region_choices, key='broker_building_sido')
        matched = building_stats.copy()
        if building_sido != '전체':
            matched = matched[matched['시도'].eq(building_sido)]
        all_matches = building_details[building_details['건물주소'].isin(matched['건물주소'])].copy()
        st.caption(f'조건에 맞는 주소지 {len(matched):,}곳 · 전체 신규 업체 {len(all_matches):,}개')
        if matched.empty:
            st.info('현재 수집 자료에서 조건에 맞는 건물이 없습니다. 조회 기간이나 시도를 변경해 보세요.')
        else:
            labels = broker_building_labels(all_matches)
            all_matches['관련 단지·건물명'] = all_matches['건물주소'].map(labels)
            summary_view = matched.copy()
            summary_view.insert(0, '관련 단지·건물명', summary_view['건물주소'].map(labels))
            st.dataframe(summary_view, hide_index=True, width='stretch', height=min(500, 80 + len(matched)*35))
            all_matches['주소지 신규업체수'] = all_matches['건물주소'].map(matched.set_index('건물주소')['신규업체수'])
            all_matches = all_matches.sort_values(['주소지 신규업체수', '건물주소', '호수', '개설등록일자_dt'], ascending=[False, True, True, False])
            chosen = st.selectbox('주소지별 신규 업체 상세', ['전체 결과'] + matched['건물주소'].tolist(), key='broker_building_selected_v2', format_func=lambda address: address if address == '전체 결과' else f'{labels[address]} · {address}')
            detail = all_matches if chosen == '전체 결과' else all_matches[all_matches['건물주소'].eq(chosen)]
            st.caption(f'상세 업체 {len(detail):,}개 · 해당 주소지의 모든 신규 업체')
            detail_cols = ['관련 단지·건물명', '주소지 신규업체수', '호수', '개설등록일자', '중개사무소명', '대표자명', '전화번호', '소재지도로명주소', '소재지지번주소']
            st.dataframe(detail[detail_cols].replace('', '미확인'), hide_index=True, width='stretch', height=min(600, 80 + len(detail)*35))
            if st.button('⬇️ 동일 건물 신규 업체 Excel 준비', key='broker_building_prepare'):
                st.session_state['broker_building_excel_ready'] = True
            if st.session_state.get('broker_building_excel_ready'):
                st.download_button('⬇️ 동일 건물 신규 업체 Excel 다운로드', excel_bytes(all_matches[detail_cols], '동일건물 신규업체'), file_name=f'신규부동산_동일건물_{days}일_{min_count}호이상_{date.today()}.xlsx', mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        st.divider()

    st.subheader('중개사무소 목록 · 최근 등록일순')
    region_options = ['전체'] + sorted(df['시도'].dropna().unique().tolist())
    selected_sido = st.selectbox('조회 시도', region_options, key='broker_list_sido')
    keyword = st.text_input('업체명·주소 검색', key='broker_list_keyword')
    recent_only = st.checkbox(f'최근 {days}일 등록 업체만 보기', value=False, key='broker_list_recent')
    listing = (recent if recent_only else df).copy()
    if selected_sido != '전체':
        listing = listing[listing['시도'].eq(selected_sido)]
    if keyword.strip():
        listing = listing[listing['중개사무소명'].str.contains(keyword.strip(), regex=False) | listing['주소'].str.contains(keyword.strip(), regex=False)]
    listing = listing.sort_values('개설등록일자_dt', ascending=False)
    list_cols = ['개설등록일자', '중개사무소명', '대표자명', '전화번호', '소재지도로명주소', '데이터기준일자']
    display_limit = st.selectbox('화면 표시 개수', [100, 300, 500, 1000], index=1, key='broker_display_limit')
    st.caption(f'조회 결과 {len(listing):,}개 · 화면에는 최대 {display_limit:,}개 표시, CSV는 필요할 때만 생성합니다.')
    table_preview = listing[list_cols].head(display_limit).replace('', '미확인')
    st.dataframe(table_preview, hide_index=True, width='stretch', height=450)
    if st.button('⬇️ 조회 업체 CSV 준비', key='broker_prepare_csv'):
        st.session_state['broker_csv_ready'] = True
    if st.session_state.get('broker_csv_ready'):
        table_all = listing[list_cols].replace('', '미확인')
        st.download_button('⬇️ 조회 업체 CSV 다운로드', table_all.to_csv(index=False).encode('utf-8-sig'), file_name='신규부동산_공식자료.csv', mime='text/csv')
    if recent.empty:
        st.info(f'수집 자료에서 최근 {days}일 등록 업체를 확인하지 못했습니다. 최근 등록 필터를 해제하면 기존 업체를 볼 수 있습니다.')
    if building_mode:
        render_broker_notes(source_name, uploaded is None, df, valid_dates, latest_data_date)
        return
    if stats.empty:
        st.info(f'수집 자료에서 최근 {days}일 등록 {min_count}개 이상인 지역은 확인되지 않았습니다.')
        render_broker_notes(source_name, uploaded is None, df, valid_dates, latest_data_date)
        return

    st.subheader(f'🔥 최근 {days}일 신규 {min_count}개 이상 지역')
    show_stats = stats[['지역','오늘신규','7일신규','신규수','최근개업일','등급']].rename(columns={'신규수':f'{days}일신규'})
    st.dataframe(show_stats, width="stretch", hide_index=True, height=min(650, 80 + len(show_stats)*35))

    if st.button('⬇️ 신규지역 Excel 준비', key='broker_prepare_summary_excel'):
        st.session_state['broker_summary_excel_ready'] = True
    if st.session_state.get('broker_summary_excel_ready'):
        st.download_button('⬇️ 신규지역 요약 Excel', excel_bytes(show_stats, '신규지역'), file_name=f'신규부동산_{days}일_{min_count}개이상_지역_{date.today()}.xlsx', mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', width="stretch")

    st.divider()
    region = st.selectbox('지역 상세보기', ['전체 결과'] + stats['지역'].tolist(), key='broker_region_v2')
    selected_stats = stats if region == '전체 결과' else stats[stats['지역'].eq(region)]
    detail = recent[recent['지역'].isin(selected_stats['지역'])].copy()
    detail['지역 신규업체수'] = detail['지역'].map(selected_stats.set_index('지역')['신규수'])
    detail = detail.sort_values(['지역 신규업체수','지역','개설등록일자_dt'], ascending=[False,True,False])
    d1,d2,d3 = st.columns(3)
    d1.metric(f'{days}일 신규', f"{int(selected_stats['신규수'].sum()):,}개")
    d2.metric('최근 7일', f"{int(selected_stats['7일신규'].sum()):,}개")
    d3.metric('오늘', f"{int(selected_stats['오늘신규'].sum()):,}개")

    cols = ['지역','지역 신규업체수','개설등록일자','중개사무소명','대표자명','전화번호','소재지도로명주소','개업공인중개사종별구분']
    st.dataframe(detail[cols], width="stretch", hide_index=True, height=min(600, 80 + len(detail)*35))
    if st.button('⬇️ 선택 지역 Excel 준비', key='broker_prepare_detail_excel'):
        st.session_state['broker_detail_excel_ready'] = True
    if st.session_state.get('broker_detail_excel_ready'):
        st.download_button('⬇️ 선택 지역 업체 Excel', excel_bytes(detail[cols], '중개사무소'), file_name=f"{re.sub(r'[^가-힣A-Za-z0-9_-]','_',region)}_신규중개사무소_{date.today()}.xlsx", mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', width="stretch")

    with st.expander('⚙️ 데이터 연결 안내'):
        st.markdown('''
**자동연계 방법**
Streamlit 앱의 Secrets에 아래처럼 등록하면 앱이 1시간 캐시 후 원천데이터를 다시 읽습니다.

```toml
BROKER_DATA_URL = "CSV 또는 JSON 원천데이터 URL"
```

전국공인중개사사무소 표준 컬럼은 자동 인식합니다. 원천데이터의 `개설등록일자`를 이용하므로 별도의 전날 파일이 없어도 최근 7일/30일 신규 집계가 가능합니다.
        ''')

    render_broker_notes(source_name, uploaded is None, df, valid_dates, latest_data_date)


# ------------------------- 지식산업센터 입주예정 DB -------------------------


@st.cache_data(show_spinner=False)
def load_kic_file(path_str, mtime_ns):
    df = pd.read_csv(path_str, dtype=str, encoding='utf-8-sig').fillna('')
    for col in KIC_COLUMNS:
        if col not in df.columns:
            df[col] = ''
    return df[KIC_COLUMNS].copy()


@st.cache_data(show_spinner=False)
def load_factory_registry(path_str, mtime_ns):
    return registry_frame(pd.read_csv(path_str, dtype=str, encoding='utf-8-sig').fillna(''))


def load_kic_db():
    parts = [load_kic_file(str(path), path.stat().st_mtime_ns)
             for path in (KIC_PATH, KIC_CANDIDATE_PATH) if path.exists()]
    result = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=KIC_COLUMNS)
    result = result.drop_duplicates(['센터명', '주소'], keep='first')
    if KIC_REGISTRY_PATH.exists():
        registry = load_factory_registry(str(KIC_REGISTRY_PATH), KIC_REGISTRY_PATH.stat().st_mtime_ns)
        return merge_registry(result, registry)
    return merge_registry(result, pd.DataFrame(columns=KIC_COLUMNS + EXTRA))


def render_kic_api_lookup(df):
    with st.expander('공식 API 조회 · 팩토리온 / 건축HUB', expanded=False):
        st.caption('실시간 등록공장 또는 건축인허가 원문 조회입니다. 조회 결과는 센터 입주일로 자동 확정하지 않습니다.')
        key = normalize_key(get_secret('DATA_GO_KR_API_KEY') or get_secret('KIC_SERVICE_KEY') or get_secret('APPLYHOME_SERVICE_KEY'))
        if not key:
            st.caption('서버 인증키 설정 필요: KIC_SERVICE_KEY 또는 기존 공공데이터포털 키')
            return
        a, b = st.tabs(['팩토리온 등록업체', '건축HUB 인허가'])
        with a:
            companies = sorted({str(v) for v in df['등록회사명'] if str(v) not in ('', '미확인')})
            company = st.selectbox('등록 회사명', ['직접 입력'] + companies, key='factory_company')
            with st.form('factory_api_lookup'):
                if company == '직접 입력':
                    company = st.text_input('회사명', key='factory_company_text')
                address = st.text_input('주소 조건 (선택)')
                page = st.number_input('조회 페이지', min_value=1, value=1, step=1, key='factory_api_page')
                submitted = st.form_submit_button('팩토리온 조회')
            if submitted:
                try:
                    rows, total = lookup_factory(key, company, address, page)
                    st.success(f'API 정상 응답 · 전체 {total:,}건 · 페이지 {page}')
                    fields = {'cmpnyNm': '회사명', 'rnAdres': '주소', 'cmpnyTelno': '회사전화번호', 'cvplChrgOrgnztNm': '관할기관'}
                    if rows:
                        st.dataframe(pd.DataFrame(rows).reindex(columns=fields).rename(columns=fields), hide_index=True, width='stretch')
                    else:
                        st.caption('일치하는 등록공장이 없습니다.')
                except APIError as exc:
                    st.warning(str(exc))
        with b:
            st.caption('법정동코드 앞 5자리(시군구), 뒤 5자리(법정동)를 입력합니다. 번지를 지정하면 해당 필지로 좁힙니다.')
            with st.form('permit_api_lookup'):
                x, y = st.columns(2)
                sigungu = x.text_input('시군구코드 (5자리)', max_chars=5)
                bjdong = y.text_input('법정동코드 (5자리)', max_chars=5)
                bun = x.text_input('본번 (선택)', max_chars=4)
                ji = y.text_input('부번 (선택)', max_chars=4)
                plat = st.selectbox('대지 구분', ['0', '1', '2'], format_func=lambda v: {'0':'대지','1':'산','2':'블록'}[v])
                page = st.number_input('조회 페이지', min_value=1, value=1, step=1, key='permit_api_page')
                submitted = st.form_submit_button('건축HUB 조회')
            if submitted:
                try:
                    rows, total = lookup_permit(key, sigungu.strip(), bjdong.strip(), bun.strip(), ji.strip(), plat, page)
                    st.success(f'API 정상 응답 · 전체 {total:,}건 · 페이지 {page}')
                    fields = {'bldNm':'건물명', 'platPlc':'대지 위치', 'mainPurpsCdNm':'주용도', 'archPmsDay':'허가일', 'stcnsSchedDay':'착공예정일', 'realStcnsDay':'실제 착공일', 'useAprDay':'사용승인일', 'totArea':'연면적'}
                    if rows:
                        st.dataframe(pd.DataFrame(rows).reindex(columns=fields).rename(columns=fields), hide_index=True, width='stretch')
                    else:
                        st.caption('조회된 인허가 정보가 없습니다.')
                except APIError as exc:
                    st.warning(str(exc))


def render_kic_notes(today):
    with st.expander('데이터 조회 및 수집 안내', expanded=False):
        st.caption('전국 · 향후 12개월 입주예정 우선 · 공사 중 신규 사업 포함 · 공식 근거 확인 자료만 등록')
        st.caption(f'조회 기간: {today} ~ {add_months(today, 12)} · 일자가 없는 YYYY-MM 자료는 월 단위로 판단합니다.')
        st.caption('전국 수집 범위를 지원합니다. 현재 등록 자료만 표시하며 전국 수집 완료를 의미하지 않습니다.')
        st.caption('준공예정일은 입주시작일이 아닙니다. 미확인 날짜는 추정하지 않습니다.')
        st.caption('일정 미확인 후보는 공식 자료에 사업이 확인됐으나 최신 현황·준공/입주일 재확인이 필요한 센터입니다.')
        st.caption('전국 원천자료: https://www.data.go.kr/data/15117154/fileData.do')
        st.caption(f'팩토리온 원천 목록 기준일: {BASIS}. 원천 상태는 현재 상태가 아니며, 등록회사명은 시행사와 다를 수 있습니다.')


def render_kic_db():
    st.title('🏭 전국 지식산업센터 입주예정 DB')
    today = pd.Timestamp.now(tz='Asia/Seoul').date()
    df = load_kic_db()
    if df.empty:
        st.info('공식 자료 검증을 완료한 지식산업센터가 아직 등록되지 않았습니다. knowledge_industry_centers.csv에 검증된 행을 추가하면 표시됩니다.')
        st.caption('과거 준공·입주 완료 센터를 임의로 포함하지 않습니다. 준공예정일과 실제 입주시작일은 별도로 관리합니다.')
        render_kic_notes(today)
        return

    metadata = df[EXTRA].copy()
    df = prepare_kic(df, today).join(metadata)
    df.loc[df['영업우선순위'].eq(9), '구분'] = '기간 외·완료'
    df['구분'] = df['구분'].replace('공사 중 · 일정 미확인', '신규 사업 후보 · 일정 미확인')
    with st.sidebar:
        st.header('🏭 지식산업센터 검색 조건')
        region = st.selectbox('시도', ['전체'] + SIDOS, key='kic_region')
        scope = st.selectbox('조회 범위', ['향후 12개월 + 미확인 후보', '향후 12개월', '일정 미확인 후보', '전체 보관자료'], key='kic_scope')
        status = st.selectbox('일정 구분', ['전체', '입주 예정', '준공 예정 · 입주일 미확인', '신규 사업 후보 · 일정 미확인'], key='kic_status')
        build_status = st.selectbox('원천 건축상태', ['전체', '건축중', '미착공', '미확인', '건축완료'], key='kic_build_status')
        year = st.selectbox('일정 연도', ['전체'] + sorted(set(df.loc[df['일정월'].str.match(r'\d{4}-\d{2}'), '일정월'].str[:4])), key='kic_year')
        month = st.selectbox('일정 월', ['전체'] + [f'{m:02d}' for m in range(1, 13)], key='kic_month')
        keyword = st.text_input('센터명·주소·시행사·시공사 검색', key='kic_keyword')
    if scope == '향후 12개월 + 미확인 후보':
        df = df[df['구분'].ne('기간 외·완료')]
    elif scope == '향후 12개월':
        df = df[df['구분'].isin(['입주 예정', '준공 예정 · 입주일 미확인'])]
    elif scope == '일정 미확인 후보':
        df = df[df['구분'].eq('신규 사업 후보 · 일정 미확인')]
    if build_status != '전체':
        df = df[df['원천 건축상태'].eq(build_status)]
    if year != '전체':
        df = df[df['일정월'].str[:4].eq(year)]
    if month != '전체':
        df = df[df['일정월'].str[5:7].eq(month)]
    if region != '전체':
        df = df[df['시도'].eq(region)]
    if status != '전체':
        df = df[df['구분'].eq(status)]
    if keyword.strip():
        cols = ['센터명', '주소', '시행사', '시공사', '등록회사명']
        df = df[df[cols].astype(str).apply(lambda c: c.str.contains(keyword.strip(), case=False, regex=False)).any(axis=1)]
    df = df.assign(_sort_date=df['입주시작일_dt'].fillna(df['준공예정일_dt']))
    df = df.sort_values(['_sort_date', '영업우선순위', '센터명'], na_position='last')
    c1, c2, c3, c4 = st.columns(4)
    c1.metric('조회 센터', f'{len(df):,}개')
    c2.metric('입주 예정', f"{df['구분'].eq('입주 예정').sum():,}개")
    c3.metric('준공 예정', f"{df['구분'].eq('준공 예정 · 입주일 미확인').sum():,}개")
    c4.metric('일정 미확인 후보', f"{df['구분'].eq('신규 사업 후보 · 일정 미확인').sum():,}개")
    render_kic_charts(df)
    st.subheader('지식산업센터 목록')
    view = df[['구분'] + KIC_COLUMNS + EXTRA].replace('', '미확인').drop(columns=['영업우선순위'])
    view.insert(0, '번호', range(1, len(view) + 1))
    view['위치'] = view.apply(lambda row: 'https://map.naver.com/p/search/' + quote(str(row['센터명']) + ' ' + str(row['주소']), safe=''), axis=1) if len(view) else pd.Series(dtype=str)
    kic_view = st.radio('보기 방식', ['📋 표 보기', '📱 모바일 보기'], horizontal=True, key='kic_view_mode')
    if view.empty:
        st.info('조회 조건에 맞는 센터가 없습니다.')
    else:
        page, pages, start, end = apartment_page(len(view), 'kic_list_page', (region, scope, status, build_status, year, month, keyword, kic_view))
        subset = view.iloc[start:end]
        if kic_view == '📱 모바일 보기':
            for _, row in subset.iterrows():
                with st.container(border=True):
                    st.markdown(f"**{row['번호']}번 · {html.escape(row['구분'])}**")
                    st.markdown(f"[{html.escape(row['센터명'])}]({row['위치']})")
                    st.write(row['주소'])
                    st.write('준공예정:', row['준공예정일'], ' / 입주시작:', row['입주시작일'])
                    st.write('시행사:', row['시행사'], ' / 시공사:', row['시공사'])
                    st.write('등록 회사:', row['등록회사명'], ' / 원천 기준일:', row['원천 기준일'])
                    st.caption(row['사업상태'] + ' · ' + row['검증상태'])
                    if row['출처URL'].startswith(('https://', 'http://')):
                        st.link_button('공식 출처 보기', row['출처URL'])
        else:
            cols = ['번호', '센터명', '구분', '시도', '시군구', '준공예정일', '입주시작일', '주소', '등록회사명', '시행사', '시공사', '연락처', '원천 건축상태', '원천 기준일', '사업상태', '검증상태', '위치', '출처URL']
            st.dataframe(subset[cols], hide_index=True, width='stretch', height=min(650, 80 + 35*len(subset)),
                         column_config={'위치': st.column_config.LinkColumn('네이버 지도', display_text='지도 보기'),
                                        '출처URL': st.column_config.LinkColumn('공식 출처', display_text='원문 보기')})
        apartment_pager(page, pages, 'kic_list_page')
    if st.button('⬇️ 지식산업센터 Excel 준비', key='kic_prepare_excel'):
        st.session_state['kic_excel_ready'] = True
    if st.session_state.get('kic_excel_ready'):
        st.download_button('⬇️ 검색결과 Excel 다운로드', excel_bytes(view, '지식산업센터'),
                           file_name=f'지식산업센터_입주예정_{date.today()}.xlsx',
                           mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                           width="stretch")
    render_kic_api_lookup(df)
    render_kic_notes(today)



PAGES = ['홈', '아파트 입주 DB', '신규 부동산 DB', '지식산업센터 DB']


def sync_navigation(source, target):
    # Streamlit callbacks execute before the next page is rendered.
    value = st.session_state.get(source, PAGES[0])
    if value in PAGES:
        st.session_state[target] = value


def open_page(page, region_mode=False):
    """Update both navigation controls before the next Streamlit render."""
    if page in PAGES:
        st.session_state['main_page'] = page
        st.session_state['mobile_page'] = page
        if region_mode:
            st.session_state['broker_group_mode_v2'] = '지역별 신규 등록'


def home_card(icon, name, description, button, page, key, region_mode=False):
    st.markdown(f'''<div class="home-card">
      <div class="home-card-icon" aria-hidden="true">{html.escape(icon)}</div>
      <div class="home-card-title">{html.escape(name)}</div>
      <div class="home-card-desc">{html.escape(description)}</div>
    </div>''', unsafe_allow_html=True)
    st.button(button, key=key, width='stretch', on_click=open_page,
              args=(page, region_mode))


def render_home():
    st.markdown('''<div class="home-hero">
        <div class="home-kicker">부동산 데이터 플랫폼</div>
        <h1 class="home-heading">전국입주 DB</h1>
        <div class="home-desc">아파트 입주 일정, 신규 부동산, 지식산업센터 정보를 한눈에 확인하세요.</div>
    </div>''', unsafe_allow_html=True)
    with st.container(key='home_primary'):
        c1, c2, c3 = st.columns(3)
        with c1:
            home_card('▥', '아파트 입주 DB', '입주 예정 단지와 일정을 조회합니다.',
                      '아파트 입주 DB 열기 →', '아파트 입주 DB', 'home_apt')
        with c2:
            home_card('⊞', '신규 부동산 DB', '신규 부동산 데이터를 조회합니다.',
                      '신규 부동산 DB 열기 →', '신규 부동산 DB', 'home_broker')
        with c3:
            home_card('▧', '지식산업센터 DB', '지식산업센터 정보를 조회합니다.',
                      '지식산업센터 DB 열기 →', '지식산업센터 DB', 'home_kic')
    st.markdown('<div class="home-section">빠른 메뉴</div>', unsafe_allow_html=True)
    with st.container(key='home_quick'):
        left, right = st.columns(2)
        with left:
            home_card('⌕', '입주 단지 검색', '아파트 입주 예정 단지를 찾습니다.',
                      '입주 단지 검색 →', '아파트 입주 DB', 'home_search')
        with right:
            home_card('◎', '지역별 조회', '지역별 신규 부동산 데이터를 조회합니다.',
                      '지역별 조회 →', '신규 부동산 DB', 'home_region', True)


def main():
    configure_page()
    if st.session_state.get('main_page') not in PAGES:
        st.session_state['main_page'] = PAGES[0]
    if st.session_state.get('mobile_page') not in PAGES:
        st.session_state['mobile_page'] = st.session_state['main_page']

    with st.sidebar:
        st.markdown('''<div class="sidebar-brand">
          <img class="brand-icon" src="data:image/webp;base64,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" alt="" style="object-fit:contain;background:transparent;border:0;">
          <div><div class="brand-title">APT-SUNHO</div>
            <div class="brand-subtitle">부동산 데이터 플랫폼</div></div>
        </div>''', unsafe_allow_html=True)
        page = st.radio(
            '메뉴', PAGES, index=None, key='main_page', label_visibility='collapsed',
            on_change=sync_navigation, args=('main_page', 'mobile_page')
        )
        if page != '홈':
            st.divider()

    # Visible on small screens, independently of whether the sidebar is open.
    with st.container(key='mobile_nav'):
        st.selectbox(
            '메뉴 바로가기', PAGES, index=None, key='mobile_page',
            on_change=sync_navigation, args=('mobile_page', 'main_page')
        )
        st.caption('검색 조건은 왼쪽 상단 메뉴 버튼에서 설정하세요.')

    if page == '홈':
        render_home()

    elif page == '아파트 입주 DB':
        render_apartment_db()
    elif page == '신규 부동산 DB':
        render_broker_db()
    elif page == '지식산업센터 DB':
        render_kic_db()

    st.caption('전국입주 DB · 공식/공공 원천데이터 기반')


if __name__ == '__main__':
    main()
