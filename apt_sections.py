"""
전국입주 DB - 아파트 입주 DB 화면용 디자인 섹션
  1. 월별 입주 세대수
  2. 시·도별 입주 비중
  3. 입주 예정 단지 표

streamlit_app.py 의 render_apartment_db() 안에서 사용합니다.
    render_charts(f)   # 월별 그래프 + 시·도 비중
    render_table(f)    # 단지 표
CSS는 이 섹션들 안에서만 적용되고, 기존 화면에는 영향을 주지 않습니다.
"""
import html
from db_common import naver_search_url, naver_broker_search_url, naver_link_label, naver_search_term, NPAY_HOME

import altair as alt
import pandas as pd
import streamlit as st

# 데이터 컬럼 이름 (streamlit_app.py 의 입주 DB 컬럼과 동일)
COLS = {
    "month": "입주예정월",   # 'YYYY-MM'
    "sido": "시도",
    "sigungu": "시군구",
    "name": "단지명",
    "units": "세대수",
    "builder": "시공사",
    "source": "출처",       # 청약홈 / LH청약플러스 / 공식 보완DB
    "naver_name": "_naver_name_url",
    "naver_broker": "_naver_broker_url",
    "origin": "원문",        # 공식 원문 주소
}

ACCENT = "#9290C3"      # 라벤더
HIGHLIGHT = "#E2AF8B"   # 주황 (이번 달)
PAGE_SIZE = 20
TOP_REGIONS = 6

SOURCE_TAGS = {
    "청약홈": ("#DCDCEF", "#292957"),
    "LH청약플러스": ("#DCECE5", "#24583F"),
    "공식 보완DB": ("#F3E2D4", "#79401C"),
}
TAG_DEFAULT = ("#E2E2EF", "#3C405B")

# '인천광역시', '경기도' 등을 '인천', '경기'로 통일
SIDO_SHORT = {
    "서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천",
    "광주광역시": "광주", "대전광역시": "대전", "울산광역시": "울산", "세종특별자치시": "세종",
    "경기도": "경기", "강원도": "강원", "강원특별자치도": "강원", "충청북도": "충북",
    "충청남도": "충남", "전라북도": "전북", "전북특별자치도": "전북", "전라남도": "전남",
    "경상북도": "경북", "경상남도": "경남", "제주특별자치도": "제주", "제주도": "제주",
}

_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+KR:wght@400;500;600;700&family=IBM+Plex+Mono:wght@500;600&display=swap');

.st-key-apt_monthly, .st-key-apt_region, .st-key-apt_table,
.st-key-broker_monthly, .st-key-broker_region, .st-key-kic_chart_monthly, .st-key-kic_chart_region {{
  background:#151E3A; border:1px solid #303956; border-radius:14px; padding:22px;
  color:#EEEFF7;
}}
.st-key-apt_table {{ padding:0 0 14px; overflow:visible; }}
.st-key-apt_monthly, .st-key-apt_region, .st-key-apt_table,
.st-key-apt_monthly *, .st-key-apt_region *, .st-key-apt_table *,
.st-key-broker_monthly, .st-key-broker_region, .st-key-broker_monthly *, .st-key-broker_region *,
.st-key-kic_chart_monthly, .st-key-kic_chart_region, .st-key-kic_chart_monthly *, .st-key-kic_chart_region * {{
  font-family:'IBM Plex Sans KR', sans-serif;
}}
.st-key-apt_monthly .apt-mono, .st-key-apt_region .apt-mono, .st-key-apt_table .apt-mono {{
  font-family:'IBM Plex Mono', monospace;
}}

.apt-head {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:12px; }}
.apt-h2 {{ margin:0 !important; padding:0 !important; font-size:17px !important; font-weight:700 !important; color:#EEEFF7!important; }}
.apt-legend {{ display:flex; gap:14px; font-size:13px; color:#B9C0D6; }}
.apt-legend span {{ display:flex; align-items:center; gap:6px; }}
.apt-dot {{ width:10px; height:10px; border-radius:2px; display:inline-block; }}

.apt-region-row {{ margin-top:16px; }}
.apt-region-top {{ display:flex; justify-content:space-between; font-size:14px; }}
.apt-region-top b {{ font-weight:500; color:#EEEFF7; }}
.apt-region-top span {{ color:#B9C0D6; }}
.apt-track {{ height:8px; background:#303956; border-radius:4px; margin-top:6px; }}
.apt-fill {{ height:8px; background:{ACCENT}; border-radius:4px; }}

.apt-table-head {{ padding:18px 22px; border-bottom:1px solid #303956; }}
.apt-count {{ font-size:14px; font-weight:500; color:#B9C0D6; margin-left:6px; }}
.apt-scroll {{ overflow-x:auto; }}
.apt-table {{ width:100%; min-width:900px; border-collapse:collapse; font-size:14px; margin:0; }}
.apt-table th {{ background:#20294B; text-align:left; color:#B9C0D6; font-weight:600;
  font-size:13px; padding:12px; border:none; white-space:nowrap; }}
.apt-table td {{ padding:14px 12px; border:none; border-top:1px solid #303956; color:#EEEFF7; }}
.apt-table th:first-child, .apt-table td:first-child {{ padding-left:22px; }}
.apt-table th:last-child, .apt-table td:last-child {{ padding-right:22px; }}
.apt-table .num {{ text-align:right; white-space:nowrap; }}
.apt-table .sub {{ color:#B9C0D6; }}
.apt-table .strong {{ font-weight:600; }}
.apt-table .strong a {{ color:#EEEFF7!important; text-decoration:none; border-bottom:1px solid #535C91; }}
.apt-table .strong a:hover {{ color:{ACCENT}; border-color:{ACCENT}; }}
.apt-table .link a {{ color:#D6D4F1!important; font-size:13px; white-space:nowrap; }}
.apt-tag {{ display:inline-block; padding:4px 10px; border-radius:999px; font-size:12px; font-weight:600; white-space:nowrap; }}
.apt-empty {{ padding:28px 22px; color:#B9C0D6; font-size:14px; }}

.st-key-apt_table [data-testid="stHorizontalBlock"],
.st-key-apt_table [data-testid="stRadio"],
.st-key-apt_table [data-testid="stCaptionContainer"] {{ padding:0 22px; }}
</style>
"""


def _css():
    st.markdown(_CSS, unsafe_allow_html=True)


def _get(df, key, default=""):
    c = COLS.get(key)
    if c and c in df.columns:
        return df[c].fillna(default)
    return pd.Series(default, index=df.index)


def _prepare(df: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame(index=df.index)
    month = _get(df, "month").astype(str).str.strip()
    month = month.str.replace(r"[./]", "-", regex=True).str[:7]
    out["month"] = month.where(month.str.fullmatch(r"\d{4}-\d{2}"))
    sido = _get(df, "sido").astype(str).str.strip()
    out["sido"] = sido.map(lambda s: SIDO_SHORT.get(s, s))
    out["sigungu"] = _get(df, "sigungu").astype(str).str.strip()
    out["name"] = _get(df, "name").astype(str)
    out["units"] = pd.to_numeric(
        _get(df, "units", 0).astype(str).str.replace(",", ""), errors="coerce"
    ).fillna(0).astype(int)
    out["builder"] = _get(df, "builder").astype(str)
    out["source"] = _get(df, "source").astype(str)
    out["naver_name"] = _get(df, "naver_name").astype(str)
    out["naver_broker"] = _get(df, "naver_broker").astype(str)
    out["origin"] = _get(df, "origin").astype(str)
    return out.dropna(subset=["month"])


def _esc(x) -> str:
    return html.escape("" if x is None or (isinstance(x, float) and pd.isna(x)) else str(x))


def _safe_url(u: str) -> str:
    u = str(u or "").strip()
    return html.escape(u, quote=True) if u.startswith(("http://", "https://")) else ""


# ─────────────────────────────────────────────────────────────
# 1. 월별 입주 세대수
# ─────────────────────────────────────────────────────────────
def _render_monthly(d: pd.DataFrame):
    this_month = pd.Timestamp.now(tz="Asia/Seoul").strftime("%Y-%m")
    m = d.groupby("month", as_index=False)["units"].sum().sort_values("month")
    m["label"] = m["month"].str[2:].str.replace("-", ".")
    m["k"] = (m["units"] / 1000).round(1).astype(str) + "k"
    m["is_now"] = m["month"] == this_month

    with st.container(key="apt_monthly"):
        st.markdown(
            f"""<div class="apt-head">
              <h3 class="apt-h2">월별 입주 세대수</h3>
              <div class="apt-legend">
                <span><i class="apt-dot" style="background:{HIGHLIGHT}"></i>이번 달</span>
                <span><i class="apt-dot" style="background:{ACCENT}"></i>예정</span>
              </div></div>""",
            unsafe_allow_html=True,
        )
        if m.empty:
            st.caption("표시할 데이터가 없습니다.")
            return

        many = len(m) > 18
        x = alt.X("label:N", sort=None, title=None,
                  axis=alt.Axis(labelAngle=-45 if many else 0, labelFont="IBM Plex Mono",
                                labelFontSize=11, labelColor="#B9C0D6", ticks=False,
                                domainColor="#535C91", labelOverlap=True))
        bars = alt.Chart(m).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
            x=x,
            y=alt.Y("units:Q", title=None, axis=None),
            color=alt.condition("datum.is_now", alt.value(HIGHLIGHT), alt.value(ACCENT)),
            tooltip=[alt.Tooltip("month:N", title="입주월"),
                     alt.Tooltip("units:Q", title="세대수", format=",")],
        )
        chart = bars
        if not many:
            labels = alt.Chart(m).mark_text(dy=-8, font="IBM Plex Mono", fontSize=11,
                                            color="#B9C0D6").encode(x=x, y="units:Q", text="k:N")
            chart = bars + labels
        st.altair_chart(chart.properties(height=260).configure_view(strokeWidth=0).configure(background="#151E3A", axis={"titleColor": "#D5D8E9", "labelColor": "#B9C0D6"}, legend={"labelColor": "#B9C0D6", "titleColor": "#D5D8E9"}),
                        width="stretch", theme=None)


# ─────────────────────────────────────────────────────────────
# 2. 시·도별 입주 비중
# ─────────────────────────────────────────────────────────────
def _render_region(d: pd.DataFrame):
    r = d[d["sido"] != ""].groupby("sido")["units"].sum().sort_values(ascending=False)
    total = r.sum()
    with st.container(key="apt_region"):
        if total == 0:
            st.markdown('<h3 class="apt-h2">시·도별 입주 비중</h3>', unsafe_allow_html=True)
            st.caption("표시할 데이터가 없습니다.")
            return
        top = r.head(TOP_REGIONS)
        rest = r.iloc[TOP_REGIONS:].sum()
        items = list(top.items()) + ([("기타", rest)] if rest > 0 else [])
        maxv = max(v for _, v in items)
        rows = "".join(
            f'<div class="apt-region-row"><div class="apt-region-top"><b>{_esc(name)}</b>'
            f'<span class="apt-mono">{v / total * 100:.0f}%</span></div>'
            f'<div class="apt-track"><div class="apt-fill" style="width:{v / maxv * 100:.1f}%"></div></div></div>'
            for name, v in items
        )
        st.markdown(f'<h3 class="apt-h2">시·도별 입주 비중</h3>{rows}', unsafe_allow_html=True)


def render_charts(df: pd.DataFrame):
    """월별 입주 세대수 + 시·도별 비중 (가로 2:1 배치)"""
    _css()
    d = _prepare(df)
    left, right = st.columns([2, 1], gap="small")
    with left:
        _render_monthly(d)
    with right:
        _render_region(d)


def broker_chart_data(recent, today, days):
    """Count the same registration records as the recent-new metric."""
    today = pd.Timestamp(today).normalize()
    start = today - pd.Timedelta(days=int(days) - 1)
    dates = pd.to_datetime(recent["개설등록일자_dt"], errors="coerce")
    valid = dates.between(start, today)
    periods = pd.period_range(start, today, freq="M")
    counts = dates[valid].dt.to_period("M").value_counts().reindex(periods, fill_value=0)
    monthly = pd.DataFrame({"month": counts.index.astype(str), "count": counts.values})
    monthly["is_now"] = monthly["month"].eq(today.strftime("%Y-%m"))
    monthly["label"] = monthly["month"].str[2:].str.replace("-", ".", regex=False)
    regions = recent.loc[valid, "시도"].fillna("").astype(str).str.strip()
    regions = regions.map(lambda v: SIDO_SHORT.get(v, v if v in SIDO_SHORT.values() else "지역 미확인"))
    regional = regions.value_counts().sort_values(ascending=False)
    return monthly, regional


def render_broker_charts(recent, today, days):
    """Monthly new-office counts and province shares, styled like apartment charts."""
    _css()
    monthly, regional = broker_chart_data(recent, today, days)
    total = int(regional.sum())
    left, right = st.columns([2, 1], gap="small")
    with left, st.container(key="broker_monthly"):
        st.markdown(
            f"""<div class="apt-head">
              <h3 class="apt-h2">월별 신규 부동산 등록 수</h3>
              <div class="apt-legend">
                <span><i class="apt-dot" style="background:{HIGHLIGHT}"></i>이번 달</span>
                <span><i class="apt-dot" style="background:{ACCENT}"></i>신규 등록</span>
              </div></div>""", unsafe_allow_html=True)
        if not total:
            st.caption("선택 기간에 조회된 신규 등록이 없습니다.")
        else:
            x = alt.X("label:N", sort=None, title=None,
                      axis=alt.Axis(labelAngle=-45 if len(monthly) > 8 else 0,
                                    labelFontSize=11, labelColor="#B9C0D6",
                                    ticks=False, domainColor="#535C91"))
            y = alt.Y("count:Q", title=None, axis=alt.Axis(
                      labelColor="#B9C0D6", gridColor="#303956",
                      tickMinStep=1, format=",d"), scale=alt.Scale(zero=True))
            bars = alt.Chart(monthly).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
                x=x, y=y,
                color=alt.condition("datum.is_now", alt.value(HIGHLIGHT), alt.value(ACCENT)),
                tooltip=[alt.Tooltip("month:N", title="등록월"),
                         alt.Tooltip("count:Q", title="신규 업체 수", format=",d")])
            labels = alt.Chart(monthly).mark_text(dy=-8, fontSize=11, color="#D5D8E9").encode(
                x=x, y=y, text=alt.Text("count:Q", format=",d"))
            st.altair_chart((bars + labels).properties(height=260)
                            .configure_view(strokeWidth=0).configure(background="#151E3A", axis={"titleColor": "#D5D8E9", "labelColor": "#B9C0D6"}, legend={"labelColor": "#B9C0D6", "titleColor": "#D5D8E9"}),
                            width="stretch", theme=None)
    with right, st.container(key="broker_region"):
        st.markdown('<h3 class="apt-h2">시·도별 신규 부동산 비중</h3>', unsafe_allow_html=True)
        if not total:
            st.caption("선택 기간에 조회된 신규 등록이 없습니다.")
        else:
            top = regional.head(TOP_REGIONS)
            rest = int(regional.iloc[TOP_REGIONS:].sum())
            items = list(top.items()) + ([("기타", rest)] if rest else [])
            maxv = max(v for _, v in items)
            rows = "".join(
                f'<div class="apt-region-row"><div class="apt-region-top"><b>{_esc(name)}</b>'
                f'<span class="apt-mono">{v:,}개 · {v / total * 100:.1f}%</span></div>'
                f'<div class="apt-track"><div class="apt-fill" style="width:{v / maxv * 100:.1f}%"></div></div></div>'
                for name, v in items)
            st.markdown(rows, unsafe_allow_html=True)
    st.caption(f"최근 {days}일 전체 신규 등록 기준 · 동일 주소지·지역별 최소 업체 수는 상세 목록에 적용")


# ─────────────────────────────────────────────────────────────
# 3. 입주 예정 단지 표
# ─────────────────────────────────────────────────────────────
def render_kic_charts(df):
    """Monthly confirmed schedule types and regional counts, including candidates."""
    _css()
    schedule_types = ["입주 예정", "준공 예정 · 입주일 미확인"]
    scheduled = df[df["구분"].isin(schedule_types) & df["일정월"].str.fullmatch(r"\d{4}-\d{2}", na=False)]
    counts = scheduled.groupby(["일정월", "구분"]).size().reset_index(name="센터 수")
    if not counts.empty:
        counts["일정월"] = counts["일정월"].str[2:].str.replace("-", ".", regex=False)
    region = df["시도"].fillna("").map(lambda v: SIDO_SHORT.get(v, v or "미확인")).value_counts()
    left, right = st.columns([2, 1], gap="small")
    with left, st.container(key="kic_chart_monthly"):
        st.markdown('<h3 class="apt-h2">월별 입주·준공 예정 센터</h3>', unsafe_allow_html=True)
        if counts.empty:
            st.caption("확인된 월별 일정이 없습니다.")
        else:
            chart = alt.Chart(counts).mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
                x=alt.X("일정월:N", sort="ascending", title=None, axis=alt.Axis(labelColor="#B9C0D6", labelAngle=-45)),
                y=alt.Y("센터 수:Q", title=None, axis=alt.Axis(labelColor="#B9C0D6", tickMinStep=1, gridColor="#303956")),
                color=alt.Color("구분:N", scale=alt.Scale(domain=schedule_types, range=[ACCENT, HIGHLIGHT]),
                                legend=alt.Legend(title=None, orient="top", labelColor="#B9C0D6")),
                tooltip=["일정월:N", "구분:N", "센터 수:Q"])
            st.altair_chart(chart.properties(height=260).configure_view(strokeWidth=0).configure(background="#151E3A", axis={"titleColor": "#D5D8E9", "labelColor": "#B9C0D6"}, legend={"labelColor": "#B9C0D6", "titleColor": "#D5D8E9"}), width="stretch", theme=None)
    with right, st.container(key="kic_chart_region"):
        st.markdown('<h3 class="apt-h2">시·도별 조회 센터</h3>', unsafe_allow_html=True)
        total = int(region.sum())
        if not total:
            st.caption("조회된 센터가 없습니다.")
        else:
            top = list(region.head(TOP_REGIONS).items())
            remaining = int(region.iloc[TOP_REGIONS:].sum())
            items = top + ([("기타", remaining)] if remaining else [])
            maximum = max(v for _, v in items)
            rows = "".join(
                f'<div class="apt-region-row"><div class="apt-region-top"><b>{_esc(name)}</b>'
                f'<span class="apt-mono">{v:,}개 · {v / total * 100:.1f}%</span></div>'
                f'<div class="apt-track"><div class="apt-fill" style="width:{v / maximum * 100:.1f}%"></div></div></div>'
                for name, v in items)
            st.markdown(rows, unsafe_allow_html=True)


def apartment_page(total, key, context):
    """Return a clamped page and reset to page 1 when the search/sort changes."""
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    if st.session_state.get(f"{key}_context") != context:
        st.session_state[f"{key}_context"] = context
        st.session_state[key] = 1
    page = min(max(1, st.session_state.get(key, 1)), pages)
    st.session_state[key] = page
    start = (page - 1) * PAGE_SIZE
    end = min(start + PAGE_SIZE, total)
    if total:
        st.caption(f"전체 {total:,}개 중 {start + 1:,}~{end:,}번 · {page}/{pages}페이지")
    return page, pages, start, end


def apartment_pager(page, pages, key):
    """Numbered page selector and previous/next navigation below each list."""
    if pages <= 1:
        return
    selector = f"{key}_selector"

    def select_page():
        st.session_state[key] = st.session_state[selector]

    def move_page(target):
        st.session_state[key] = target

    st.divider()
    prev, middle, nxt = st.columns([1, 2, 1])
    prev.button("‹ 이전", disabled=page <= 1, key=f"{key}_prev",
                on_click=move_page, args=(page - 1,), use_container_width=True)
    st.session_state[selector] = page
    middle.selectbox("페이지 번호", list(range(1, pages + 1)), index=None,
                     format_func=lambda n: f"{n} / {pages} 페이지",
                     key=selector, on_change=select_page, label_visibility="collapsed")
    nxt.button("다음 ›", disabled=page >= pages, key=f"{key}_next",
               on_click=move_page, args=(page + 1,), use_container_width=True)


def render_table(df: pd.DataFrame, context=()):
    _css()
    d = _prepare(df)
    with st.container(key="apt_table"):
        st.markdown(
            f'<div class="apt-table-head"><h3 class="apt-h2">입주 예정 단지'
            f'<span class="apt-count apt-mono">{len(d):,}건</span></h3></div>',
            unsafe_allow_html=True,
        )
        if d.empty:
            st.markdown('<div class="apt-empty">조건에 맞는 단지가 없습니다.</div>', unsafe_allow_html=True)
            return

        order = st.radio("정렬", ["입주월순", "세대수순"], horizontal=True,
                         label_visibility="collapsed", key="apt_sort")
        if order == "입주월순":
            d = d.sort_values(["month", "units"], ascending=[True, False])
        else:
            d = d.sort_values("units", ascending=False)

        page, pages, start, end = apartment_page(len(d), "apt_table_page", (context, order))
        view = d.iloc[start:end]

        body = []
        for number, row in enumerate(view.itertuples(index=False), start=start + 1):
            bg, fg = SOURCE_TAGS.get(row.source, TAG_DEFAULT)
            region = f"{row.sido} {row.sigungu}".strip()
            name_url = _safe_url(row.naver_name or naver_search_url(row.name, row.sido, row.sigungu))
            raw_url = row.naver_broker or naver_broker_search_url(row.name, row.sido, row.sigungu)
            broker_url = _safe_url(raw_url)
            link_label = naver_link_label(raw_url)
            name = (f'<a href="{name_url}" target="_blank" rel="noopener noreferrer" '
                    f'title="아파트 단지 검색">{_esc(row.name)} ↗</a>') if name_url else _esc(row.name)
            broker_link = (f'<a href="{broker_url}" target="_blank" rel="noopener noreferrer" title="{link_label}">중개 ↗</a>') if broker_url else ""
            if raw_url == NPAY_HOME or row.naver_name == NPAY_HOME:
                term = _esc(naver_search_term(row.name, row.sido, row.sigungu))
                name += f'<div class="sub">직접 검색: {term}</div>'
            if raw_url == NPAY_HOME:
                broker_link = f'<a href="{broker_url}" target="_blank" rel="noopener noreferrer">직접 검색 ↗</a>'
            origin = _safe_url(row.origin)
            origin_link = f'<a href="{origin}" target="_blank" rel="noopener noreferrer">공식 원문</a>' if origin else ""
            tag = f'<span class="apt-tag" style="background:{bg};color:{fg}">{_esc(row.source)}</span>' if row.source else ""
            body.append(
                "<tr>"
                f'<td class="num apt-mono">{number:,}</td>'
                f'<td class="apt-mono">{_esc(row.month.replace("-", "."))}</td>'
                f'<td class="sub">{_esc(region)}</td>'
                f'<td class="strong">{name}</td>'
                f'<td class="num apt-mono">{row.units:,}</td>'
                f'<td class="sub">{_esc(row.builder)}</td>'
                f"<td>{tag}</td>"
                f'<td class="link">{broker_link}</td>'
                f'<td class="link">{origin_link}</td>'
                "</tr>"
            )
        st.markdown(
            '<div class="apt-scroll"><table class="apt-table"><thead><tr>'
            '<th class="num">번호</th><th>입주예정월</th><th>지역</th><th>단지명</th>'
            '<th class="num">세대수</th><th>시공사</th><th>출처</th><th>중개</th><th>원문</th>'
            f"</tr></thead><tbody>{''.join(body)}</tbody></table></div>",
            unsafe_allow_html=True,
        )

        apartment_pager(page, pages, "apt_table_page")
        st.write("")
