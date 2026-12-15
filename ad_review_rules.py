# Internal editorial checklist, not a legal determination.
import re
import unicodedata

RULES = {
 '소재지': (r'소재지|위치', r'[가-힣]+(?:시|군|구|동|읍|면|리)'),
 '공급면적': (r'공급\s*(?:[/／]\s*전용\s*)?면적', r'\d+(?:\.\d+)?'),
 '전용면적': (r'전용\s*면적', r'\d+(?:\.\d+)?'),
 '가격': (r'가격|거래금액|매매가|전세가|보증금|매매|전세|월세', r'\d[\d,.]*\s*(?:억|만|원|[/／])'),
 '중개대상물 종류': (r'중개대상물\s*종류|매물\s*종류', r'공동주택|아파트|오피스텔|상가|공장|업무시설|근린생활시설|지식산업센터|주택|토지'),
 '거래형태': (r'거래\s*형태|거래\s*유형', r'매매|전세|월세|임대'),
 '관리비': (r'관리비(?!\s*(?:기준|포함))', r'\d[\d,.]*|없음|미부과|실비'),
 '관리비 포함 항목': (r'포함\s*항목(?:\s*\(사용료\))?|관리비\s*포함', r'공용|전기|수도|가스|난방|인터넷|TV|기타|없음|별도'),
 '관리비 기준': (r'관리비\s*기준', r'월평균|월\s*평균|실비|정액|관리규약|부과|해당|없음'),
 '해당층': (r'해당\s*층(?:\s*[/／]\s*총\s*층)?|층수', r'\d+|고|중|저|지하'),
 '총층': (r'총\s*층', r'\d+'),
 '입주가능일': (r'입주\s*가능일|입주일', r'즉시|협의|\d{1,4}[.\-/년월일]'),
 '사용승인일': (r'사용\s*승인일|행정기관\s*승인\s*일자|준공일', r'\d{4}\s*[.\-/년]\s*\d{1,2}\s*[.\-/월]\s*\d{1,2}'),
 '총 주차대수': (r'총\s*주차\s*대수|주차\s*대수', r'\d[\d,]*'),
 '방향': (r'방향', r'(?:남서|남동|북서|북동|동|서|남|북)향'),
 '방향 기준': (r'방향', r'거실|주된\s*출입구|주\s*출입구|현관|출입문'),
 '방 수': (r'방\s*수(?:\s*[/／]\s*욕실\s*수)?', r'\d+'),
 '욕실 수': (r'욕실\s*수|화장실\s*수', r'\d+'),
 '주차 가능 여부': (r'주차\s*가능\s*여부|주차\s*여부', r'가능|불가|없음'),
 '해당동': (r'해당\s*동', r'\d+\s*동|[A-Z]\s*동|없음|해당없음'),
 '매물 특징': (r'매물\s*특징', r'[가-힣]{2,}'),
 '대표자': (r'대표(?:자)?', r'[가-힣]{2,5}'),
 '등록번호': (r'등록\s*번호', r'\d{5}\s*-\s*\d{4}\s*-\s*\d{5}'),
 '중개사 주소': (r'주소', r'[가-힣]+(?:시|군|구|동|읍|면|길|로)'),
}
def review(title, body, kind='자동', incomplete=False):
    body=unicodedata.normalize('NFKC',body)
    if kind=='자동':
        kind='주거' if re.search('아파트|공동주택|빌라|주상복합|오피스텔',title+' '+body) else '비주거' if re.search('공장|상가|지식산업센터|업무시설',title+' '+body) else '미확정'
    labels='|'.join('(?:'+p[0]+')' for p in RULES.values() if p[0] not in ('대표(?:자)?','가격|거래금액|매매가|전세가|보증금|매매|전세|월세'))
    # Values are limited to the same or immediately following line.
    def value(label, pattern):
        for m in re.finditer(label,body):
            tail=body[m.end():].lstrip(' :：\t\n')
            tail='\n'.join(tail.splitlines()[:2])
            boundary=re.search(labels,tail)
            if boundary and boundary.start()==0:
                continue
            if boundary:
                tail=tail[:boundary.start()]
            if re.search(pattern,tail):
                return tail.strip()[:120]
        return ''
    values={k:value(*v) for k,v in RULES.items()}
    # Combined rows frequently occur in the supplied templates.
    for label, keys in [(r'공급\s*[/／]\s*전용\s*면적',('공급면적','전용면적')),(r'해당\s*층\s*[/／]\s*총\s*층',('해당층','총층')),(r'방\s*수\s*[/／]\s*욕실\s*수',('방 수','욕실 수'))]:
        m=re.search(label+r'\s*[:：]?\s*([\d.]+|고|중|저)\s*(?:m2|㎡|층|개)?\s*[/／]\s*([\d.]+)',body)
        if m:
            values[keys[0]]=m.group(1);values[keys[1]]=m.group(2)
    values['중개사 상호']=next(iter(re.findall(r'[가-힣A-Za-z0-9 ]{2,40}공인중개사사무소',body)), '')
    values['연락처']=next(iter(re.findall(r'0\d{1,2}[- ]?\d{3,4}[- ]?\d{4}',body)), '')
    values['건물명']=value(r'건물\s*명|단지\s*명',r'[가-힣]{2,}') or next(iter(re.findall(r'[가-힣A-Za-z0-9]{3,}(?:아파트|주상복합|밸리|더스카이)',title+' '+body)), '')
    required=list(values)
    if kind!='주거':
        required=[k for k in required if k not in ('방 수','해당동')]
    if kind=='주거':
        required.remove('주차 가능 여부')
    rows=[{'항목':k,'기재값':values[k], '결과':'기재 확인' if values[k] else ('확인 필요' if incomplete else '누락 의심')} for k in required]
    issues=[]
    deal=re.search(r'거래\s*(?:형태|유형)\s*[:：]?\s*(매매|전세|월세)',body)
    if deal:
        other=set(re.findall(r'매매|전세|월세',title+' '+values['매물 특징']))
        if len(other)==1 and deal.group(1) not in other:
            issues.append('거래형태: '+deal.group(1)+' → '+next(iter(other))+' 확인')
        if deal.group(1)=='매매' and re.search(r'\d[\d,]*\s*[/／]\s*\d',values['가격']):
            issues.append('거래형태: 매매 / 보증금·월세 형식 확인')
    missing=[x['항목'] for x in rows if not x['기재값']]
    return rows,issues,missing,kind
