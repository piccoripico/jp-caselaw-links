import json
import unittest
from pathlib import Path
from src.court_a_generation import candidates, references, spans
from src.law_identity import Catalogue


class CompetingLaws(unittest.TestCase):
    def setUp(self):
        self.cat = Catalogue([
            ('0000000001', '法例', '明治23年10月7日法律第97号'),
            ('0000000002', '法例', '明治31年6月21日法律第10号'),
            ('0000000003', '関税法', '明治32年3月14日法律第61号'),
            ('0000000004', '関税法', '昭和29年4月2日法律第61号'),
            ('0000000005', '関税法の一部を改正する法律', '昭和25年4月30日法律第117号'),
            ('0000000006', '関税法の一部を改正する法律', '昭和27年6月16日法律第198号'),
            ('0000000007', '関税法の一部を改正する法律', '昭和26年1月1日法律第1号'),
            ('0000000008', '法人税法', '昭和22年3月31日法律第28号'),
            ('0000000009', '法人税法', '昭和40年3月31日法律第34号'),
            ('0000000010', '法人税法の一部を改正する法律', '昭和37年3月31日法律第45号'),
        ])
        self.cat.index_designations({'関税法':['昭和29年法律第61号'], '法人税法':['昭和40年法律第34号']})

    def test_never_effective(self):
        self.assertEqual(self.cat.resolve('法例', decision_date='1898-07-16')[1], '0000000002')
        self.assertIsNone(self.cat.resolve('法例', decision_date='1898-07-15'))
        self.assertIsNone(self.cat.resolve('法例', decision_date='1958-01-01', qualified=True))
        self.assertEqual(self.cat.resolve('法例','明治23年法律97号','1958-01-01')[1], '0000000001')
        self.cat.add_title('法例','0000000003')
        self.assertIsNone(self.cat.resolve('法例', decision_date='1958-01-01'))

    def parse(self, raw, day='1967-01-01'):
        row, = candidates('1',raw,spans(raw),self.cat,day)
        return row[2][0]


    def test_no_inference(self):
        for raw in ('関税法（昭和25年4月29日法律117号による改正前）83条',
                    '関税法（昭和26年法律1号による改正前）83条',
                    '関税法（昭和37年法律45号による改正前）83条',
                    '関税法83条（昭和25年法律117号による改正前のもの）'):
            with self.subTest(raw=raw):
                self.assertEqual(self.parse(raw)['layer_1_cited_law']['law_key'][1], '0000000004')


class NonIndexTests(unittest.TestCase):


    def test_catalogue_precedence(self):
        title = '大韓民国民法'
        cat = Catalogue([('0000000001',title,'平成10年法律第1号')])
        row, = references('123',title+'1条',cat)
        self.assertEqual(row['layer_1_cited_law']['law_key'], ['NDL_LAW_INDEX','0000000001'])

    def test_local_number_conflict(self):
        text = '大阪市屋外広告物条例（平成2年大阪市条例第6号）5条'
        cat = Catalogue([('0000000001','別の名称','平成2年大阪市条例第6号')])
        _, _, group = next(candidates('123', text, [[0,len(text)]], cat))
        self.assertIn('unresolved', group[0]['layer_1_cited_law']['law_key'])


class ContextualInstruments(unittest.TestCase):
    def setUp(self):
        self.cat = Catalogue([
            ('0000000001', '建築基準法', '昭和25年5月24日法律第201号'),
            ('0000000002', '建築基準法施行令', '昭和25年11月16日政令第338号'),
            ('0000000003', '建築基準法施行規則', '昭和25年11月16日建設省令第40号'),
            ('0000000004', '競馬法', '昭和23年7月13日法律第158号'),
            ('0000000005', '競馬法施行規則', '昭和29年9月13日農林省令第55号'),
            ('0000000006', '競馬法施行規則', '昭和11年9月19日農林省令第27号'),
        ])

    def last(self, text, day='1960-01-01'):
        rows = list(candidates('1', text, spans(text), self.cat, day))
        return rows[-1][2][0]['layer_1_cited_law']['law_key']

    def test_repeat_keeps_both_sources(self):
        raw = '建築基準法99条，同法施行令1条，同法施行令2条'
        refs = references('1', raw, self.cat, decision_date='1960-01-01')
        self.assertEqual([r['layer_1_cited_law']['law_key'][1] for r in refs],
                         ['0000000001', '0000000002', '0000000002'])
        self.assertEqual([r['layer_1_cited_law']['citation_text'] for r in refs], raw.split('，'))
        self.assertEqual(refs[-1]['layer_1_cited_law']['law_designation'], '同法施行令')
        self.assertEqual(len({r['citation_key'] for r in refs}), 3)

    def test_explicit_enactment(self):
        text = '競馬法6条，同法施行規則（昭和29年農林省令55号）1条の2'
        self.assertEqual(self.last(text), ['NDL_LAW_INDEX', '0000000005'])
        for wrong in ('昭和29年農林省令56号','昭和29年9月14日農林省令55号','昭和25年政令338号'):
            self.assertIsInstance(self.last(text.replace('昭和29年農林省令55号', wrong)), dict)

    def test_ambiguous_title(self):
        self.assertIsInstance(self.last('競馬法6条，同法施行規則1条'), dict)

    def test_same_law_article(self):
        refs = references('1', '建築基準法1條，同2條', self.cat, decision_date='1960-01-01')
        self.assertEqual(refs[1]['layer_1_cited_law']['law_key'], ['NDL_LAW_INDEX','0000000001'])
        self.assertEqual(refs[1]['layer_3_provision'], {'path':[{'Article':{'Num':'2'}}]})

    def test_no_article_inheritance_from_supplement(self):
        self.assertIsInstance(self.last('建築基準法附則1条，同2條'), dict)

    def test_explicit_previous_order(self):
        self.assertEqual(self.last('建築基準法施行令1条，同法施行令2条'), ['NDL_LAW_INDEX','0000000002'])


    def test_date_and_short_form(self):
        text = '建築基準法1条，同施行規則2条'
        self.assertEqual(self.last(text), ['NDL_LAW_INDEX','0000000003'])
        for day in (None, '1950-11-15'):
            self.assertIsInstance(self.last(text, day), dict)

    def test_no_crossing_field_boundary(self):
        text = '建築基準法1条。改行の後に同法施行令1条'
        parts = [(0,text.index('。')), (text.index('同法'), len(text))]
        last = list(candidates('1',text,parts,self.cat,'1960-01-01'))[-1]
        self.assertIsInstance(last[2][0]['layer_1_cited_law']['law_key'],dict)


class TestEvidence(unittest.TestCase):
    def setUp(self):
        self.cat = Catalogue([
            ('0000000001', '破産法', '大正11年4月25日法律第71号'),
            ('0000000002', '破産法', '平成16年6月2日法律第75号'),
            ('0000000003', '酒税法', '昭和15年3月29日法律第35号'),
            ('0000000004', '酒税法等の一部を改正する法律', '昭和24年4月30日法律第43号'),
            ('0000000005', '酒税法', '昭和28年2月28日法律第6号'),
            ('0000000006', '人事訴訟法', '平成15年7月16日法律第109号'),
            ('0000000007', '人事訴訟手続法', '明治31年6月21日法律第13号'),
            ('0000000008', '甲国との条約及び関係文書', '昭和27年4月28日条約第5号'),
            ('0000000009', '第三者法', '昭和38年7月12日法律第138号'),
            ('0000000010', '県制', '明治32年3月16日法律第64号'),
        ])

    def parse(self, text, day='2006-01-01'):
        row, = candidates('1',text,spans(text),self.cat,day)
        return row[2][0]


    def test_unverified_repeal(self):
        raw = '旧破産法（平成16年法律第75号による廃止前のもの）47条'
        for s in (raw.replace('廃止前','改正前'),raw.replace('75号','76号'),'旧破産法47条'):
            self.assertIn('unresolved',self.parse(s)['layer_1_cited_law']['law_key'])
        self.assertIn('unresolved',self.parse(raw,'2004-06-01')['layer_1_cited_law']['law_key'])

    def test_personal_status(self):
        resolve = self.cat.resolve
        self.assertEqual(resolve('人事訴訟法',decision_date='1960-01-01'),['NDL_LAW_INDEX','0000000007'])
        self.assertEqual(resolve('人事訴訟法',decision_date='2004-06-03')[1],'0000000006')
        self.assertIsNone(resolve('人事訴訟法',decision_date='1960-01-01',qualified=True))
        conf=json.loads((Path(__file__).parents[1]/'config/court-a-designations.json').read_bytes())
        self.cat.index_designations({'人訴法':conf['人訴法']})
        self.assertEqual(resolve('人訴法',decision_date='1960-01-01')[1],'0000000007')
        self.assertIsNone(resolve('人訴法',decision_date='2006-01-01'))

    def test_treaty(self):
        resolve = self.cat.resolve
        self.assertEqual(resolve('甲国との条約',decision_date='1960-01-01'),['NDL_LAW_INDEX','0000000008'])
        self.assertIsNone(resolve('甲国との条約',decision_date='1950-01-01'))
        self.assertIsNone(resolve('甲国との条約',decision_date='1960-01-01',qualified=True))
        self.cat.by_number['昭和27年条約5号'].add('0000000009')
        self.assertIsNone(resolve('甲国との条約',decision_date='1960-01-01'))

    def test_variants(self):
        self.assertEqual(self.cat.resolve('第3者法',decision_date='1965-01-01'),['NDL_LAW_INDEX','0000000009'])
        self.assertEqual(self.cat.resolve('縣制',decision_date='1965-01-01')[1],'0000000010')
        self.cat.add_title('第三者法','0000000010')
        self.assertIsNone(self.cat.resolve('第3者法',decision_date='1965-01-01'))
