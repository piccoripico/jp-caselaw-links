import json
import sqlite3
import unittest
from pathlib import Path
from src.court_a_generation import references
from src.law_identity import Catalogue


class TitleVariantsTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.execute('create table result_row(ndl_law_id,visible_row_text_raw)')
        self.db.execute("insert into result_row values('0000000001','［旧名称：甲、乙法］〔通称：甲、乙〕')")
        self.rows = [
            ('0000000001', '検察庁法', '昭和22年4月16日法律第61号'),
            ('0000000002', '建物保護ニ関スル法律', '明治42年5月1日法律第40号'),
            ('0000000003', '労働者法', '昭和23年法律第1号'),
        ]

    def catalogue(self, *extra):
        cat = Catalogue(self.rows + list(extra))
        cat.index_titles(self.db)
        return cat

    def test_former_titles_pair_with_each_alias_once_per_law(self):
        self.db.execute("insert into result_row values('0000000002','［旧名称：甲法, 甲法, 乙法］〔通称：略甲, 略乙〕')")
        cat = self.catalogue()
        self.assertEqual(cat.alias_pairs, {
            ('検察庁法', '甲、乙'), ('甲、乙法', '甲、乙'),
            ('建物保護ニ関スル法律', '略甲'), ('建物保護ニ関スル法律', '略乙'),
            ('甲法', '略甲'), ('甲法', '略乙'), ('乙法', '略甲'), ('乙法', '略乙'),
        })

    def test_shared_pair_does_not_remove_other_aliases_or_name_lookups(self):
        self.db.execute("insert into result_row values('0000000004','〔通称：甲、乙, 別称〕')")
        cat = self.catalogue(('0000000004', '検察庁法', None))
        self.assertNotIn(('検察庁法', '甲、乙'), cat.alias_pairs)
        self.assertIn(('検察庁法', '別称'), cat.alias_pairs)
        self.assertEqual(cat.by_name['甲、乙'], {'0000000001', '0000000004'})

    def test_former_title_conflicts_with_another_current_title(self):
        self.db.execute("insert into result_row values('0000000002','［旧名称：検察庁法］〔通称：甲、乙〕')")
        cat = self.catalogue()
        self.assertNotIn(('検察庁法', '甲、乙'), cat.alias_pairs)
        self.assertIn(('建物保護ニ関スル法律', '甲、乙'), cat.alias_pairs)

    def test_conflicting_titles(self):
        cat = self.catalogue(('0000000004','検察廳法','昭和60年4月1日法律第1号'))
        self.assertIsNone(cat.resolve('檢察廳法', decision_date='1950-01-01'))
        self.assertEqual(cat.resolve('検察庁法', decision_date='1950-01-01')[1], '0000000001')

    def test_no_guess(self):
        cat = self.catalogue()
        for text, day in [('檢察廳法',None), ('檢察廳法','1947-04-15'),
                          ('勞働者法','1950-01-01'), ('旧檢察廳法','1950-01-01')]:
            self.assertIsNone(cat.resolve(text, decision_date=day))
        self.assertIsNone(cat.resolve('檢察廳法','明治42年法律40号','1950-01-01'))
        self.assertEqual(cat.resolve('檢察廳法', decision_date='1947-04-16')[1], '0000000001')

    def test_prior_numbers(self):
        config = Path(__file__).resolve().parents[1] / 'config/court-a-designations.json'
        rules = json.loads(config.read_bytes())
        for name, number in [('刑訴法施行法','昭和23年法律第249号'),
                             ('刑訴規則施行規則','昭和23年最高裁判所規則第34号'),
                             ('旧民訴法','明治23年法律第29号')]:
            with self.subTest(name=name):
                self.assertEqual(rules.get(name), [number])
        self.assertNotIn('刑訴施工法', rules)


class HistoricalNames(unittest.TestCase):
    def setUp(self):
        self.cat = Catalogue([
            ('0000000001', '民事訴訟規則', '昭和31年最高裁判所規則第2号'),
            ('0000000002', '民事訴訟規則', '平成8年12月17日最高裁判所規則第5号'),
            ('0000000003', '衆議院議員選挙法', '大正14年5月5日法律第47号'),
            ('0000000004', '麻薬取締法', '昭和23年7月10日法律第123号'),
            ('0000000005', '都市計画法', '大正8年4月5日法律第36号'),
            ('0000000006', '土地区画整理法施行法', '昭和29年5月20日法律第120号'),
        ])
        self.cat.index_designations({'民訴規則': ['平成8年最高裁判所規則第5号']})

    def test_civil_rules(self):
        resolve = self.cat.resolve
        self.assertIsNone(resolve('民訴規則', decision_date='1956-12-31'))
        self.assertEqual(resolve('民訴規則', decision_date='1996-12-16')[1], '0000000001')
        self.assertEqual(resolve('民訴規則', decision_date='1996-12-17')[1], '0000000002')

    def test_boundaries(self):
        for title, start, end, law in [
            ('衆議院議員選舉法', '1947-05-03', '1950-05-01', '0000000003'),
            ('麻藥取締法', '1948-07-10', '1953-03-17', '0000000004'),
        ]:
            self.assertEqual(self.cat.resolve(title, decision_date=start), ['NDL_LAW_INDEX', law])
            self.assertIsNone(self.cat.resolve(title, decision_date=end))
            self.assertIsNone(self.cat.resolve(title, decision_date=start, qualified=True))
            self.assertIsNone(self.cat.resolve(title))
        self.assertIsNone(self.cat.resolve('麻藥取締法', decision_date='1948-07-09'))

    def test_title_and_serial(self):
        cat = Catalogue([('0000000001','別法','大正14年5月5日法律第47号')])
        self.assertIsNone(cat.resolve('衆議院議員選舉法', decision_date='1948-05-03'))
        self.cat.by_number['大正14年法律47号'].add('0000000001')
        self.assertIsNone(self.cat.resolve('衆議院議員選舉法', decision_date='1948-05-03'))

    def test_amendment(self):
        version = dict(relation='before_amendment', qualifier_text='（昭和29年法律120号による改正前）',
                       qualifying_laws=[dict(law_key=['NDL_LAW_INDEX','0000000006'])])
        self.assertEqual(self.cat.amendment_target('都市計画法',version,'1966-01-01'),
                         ['NDL_LAW_INDEX','0000000005'])
        version['relation'] = 'after_amendment'
        self.assertIsNone(self.cat.amendment_target('都市計画法',version,'1966-01-01'))


class CourtNamesTest(unittest.TestCase):
    def setUp(self):
        names = Path(__file__).resolve().parents[1] / 'config' / 'court-a-designations.json'
        self.names = json.loads(names.read_text(encoding='utf-8'))

    def test_short_titles_keep_original_text(self):
        cat = Catalogue([('0000000001', '法廷等の秩序維持に関する規則', '昭和27年9月1日最高裁判所規則第20号')])
        for name in ('法秩規則', '法廷秩序維持規則', '法秩法規則'):
            with self.subTest(name=name):
                self.assertIn(name, self.names)
                cat.index_designations({name: self.names[name]})
                raw = name + '18条'
                row, = references('1', raw, cat, decision_date='1981-04-10')
                self.assertEqual(row['layer_1_cited_law']['law_key'], ['NDL_LAW_INDEX', '0000000001'])
                self.assertEqual(row['layer_1_cited_law']['law_designation'], name)
                self.assertEqual(row['layer_3_provision']['path'], [{'Article': {'Num': '18'}}])
        self.assertIsNone(cat.resolve('法秩', decision_date='1981-04-10'))

    def test_treaty_and_agreement_are_distinct(self):
        titles = ['日本とアメリカ合衆国間の安全保障条約',
                  '日本国とアメリカ合衆国との相互協力及び安全保障条約',
                  '日本国とアメリカ合衆国との相互協力及び安全保障条約第6条に基づく施設及び区域並びに日本国における合衆国軍隊の地位に関する協定']
        self.assertEqual([self.names.get(n) for n in titles],
                         [['昭和27年条約6号'], ['昭和35年条約6号'], ['昭和35年条約7号']])

    def test_exact_historical_spelling(self):
        self.assertEqual(self.names.get('舊勞働組合法'), ['昭和20年法律51号'])
        self.assertEqual(self.names.get('飲食營業緊急措置令'), ['昭和22年政令118号'])
        self.assertEqual(self.names.get('人事院規則11‐4'), ['昭和27年人事院規則11―4'])
        self.assertNotIn('旧地方税法', self.names)
        self.assertNotIn('刑訴法458', self.names)

    def test_no_future_or_conflicting_enactment(self):
        name = '民訴印紙法'
        self.assertIn(name, self.names)
        cat = Catalogue([('0000000001', '民事訴訟用印紙法', '明治23年8月16日法律第65号')])
        cat.index_designations({name: self.names[name]})
        self.assertIsNone(cat.resolve(name, decision_date='1890-08-15'))
        self.assertIsNone(cat.resolve(name, '明治23年法律66号', '1962-11-30'))
        self.assertEqual(cat.resolve(name, decision_date='1962-11-30'), ['NDL_LAW_INDEX', '0000000001'])
