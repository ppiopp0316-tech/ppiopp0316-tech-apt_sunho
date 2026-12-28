"""Exercise ranking and default-page presentation without a Streamlit server."""
import ast
import unittest
from pathlib import Path
from types import SimpleNamespace
import pandas as pd

APP = Path(__file__).resolve().parents[1] / 'streamlit_app.py'
CODE = ast.parse(APP.read_text(encoding='utf-8'))

class UI:
    def __init__(self, choice='지역 선택'):
        self.choice = choice
        self.tables = []
        self.column_config = SimpleNamespace(NumberColumn=lambda **kw: kw, TextColumn=lambda **kw: kw)
        self.cache_data = lambda **kw: lambda fn: fn
    def subheader(self, *args): pass
    def info(self, *args): pass
    def dataframe(self, data, **kw): self.tables.append(data.copy())
    def selectbox(self, label, options, **kw):
        assert options[0] == '지역 선택'
        return self.choice
    def expander(self, *args, **kw): return self
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def button(self, *args, **kw): return False
    session_state = {}

def functions(ui):
    names = {'broker_area_stats', 'render_broker_region_main'}
    extracted = ast.Module(body=[n for n in CODE.body if isinstance(n, ast.FunctionDef) and n.name in names], type_ignores=[])
    namespace = {'pd': pd, 'st': ui, 'apartment_page': lambda total, key, context, page_size: (1, max(1,(total+page_size-1)//page_size), 0, min(total,page_size)), 'apartment_pager': lambda *args: None}
    exec(compile(extracted, str(APP), 'exec'), namespace)
    return namespace

class BrokerMainTests(unittest.TestCase):
    def data(self):
        today = pd.Timestamp.now(tz='Asia/Seoul').tz_localize(None).normalize()
        rows = []
        for i in range(12):
            for j in range(3+i):
                rows.append({'지역':f'지역{i}', '시도':'서울특별시', '시군구':'구', '읍면동':f'동{i}', '개설등록일자_dt':today-pd.Timedelta(days=10+i), '중개사무소명':f'업체{j}', '개설등록일자':'2026-12-01','대표자명':'','전화번호':'','주소':'주소'})
        rows += [{'지역':'제외','시도':'서울특별시','시군구':'구','읍면동':'제외','중개사무소명':'A','개설등록일자_dt':today}]
        return pd.DataFrame(rows)
    def test_rank_and_compact_default(self):
        ui = UI()
        f = functions(ui)
        stats, recent = f['broker_area_stats'](self.data(),183,3)
        self.assertEqual(len(stats), 12)
        self.assertEqual(stats.iloc[0]['신규수'],14)
        f['render_broker_region_main'](stats,recent,183,3,'전체')
        self.assertEqual(len(ui.tables),1)
        self.assertEqual(list(ui.tables[0].columns),['순위','지역','신규 업체 수','최근 등록일'])
        self.assertEqual(len(ui.tables[0]),10)
    def test_selected_region_only(self):
        ui = UI('지역3')
        f = functions(ui)
        stats,recent = f['broker_area_stats'](self.data(),183,3)
        f['render_broker_region_main'](stats,recent,183,3,'전체')
        self.assertEqual(len(ui.tables),2)
        self.assertEqual(len(ui.tables[1]),6)
        self.assertEqual(set(ui.tables[1]['지역']),{'지역3'})
    def test_default_setting(self):
        fn = next(n for n in CODE.body if isinstance(n,ast.FunctionDef) and n.name=='render_broker_db')
        controls = [n for n in ast.walk(fn) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute)]
        radio = next(n for n in controls if n.func.attr=='radio')
        self.assertEqual(ast.literal_eval(radio.args[1])[0],'지역별 신규 등록')
        minimum = next(n for n in controls if n.func.attr=='number_input' and n.args[0].value=='지역별 최소 신규 수')
        self.assertEqual(next(k.value.value for k in minimum.keywords if k.arg=='value'),3)
