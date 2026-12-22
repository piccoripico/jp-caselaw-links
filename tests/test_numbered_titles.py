import unittest
from src.court_a_generation import candidates, spans
from src.law_identity import Catalogue


class NumberedTitles(unittest.TestCase):
    def check_title(self, number, title, label, *, matches=True):
        catalogue = Catalogue([('0000000001', title, number)])
        expected = ['NDL_LAW_INDEX', '0000000001'] if matches else None
        self.assertEqual(catalogue.resolve(label, decision_date='1960-01-01'), expected)

    def test_old_characters(self):
        self.check_title('昭和21年厚生省令25号', '麻薬取締規則', '昭和21年厚生省令25號麻藥取締規則')

    def test_amendment(self):
        for suffix in ('の一部改正法律', '一部改正法律', '中改正法律', '改正法'):
            with self.subTest(suffix=suffix):
                self.check_title('昭和22年法律240号', '農地調整法の一部を改正する法律',
                                 '昭和22年法律240号農地調整法' + suffix)

    def test_treaty(self):
        self.check_title('昭和27年条約5号', '日本国との平和条約及び関係文書', '昭和27年条約5号日本国との平和条約')


    def test_qualified_amendment_requires_literal_title(self):
        number = '昭和23年法律179号'
        title = '地方自治法の一部を改正する法律'
        catalogue = Catalogue([('0000000001', title, number)])
        self.assertIsNone(catalogue.resolve(number + '地方自治法改正法', decision_date='1955-04-12', qualified=True))
        self.assertEqual(catalogue.resolve(number + title, decision_date='1955-04-12', qualified=True),
                         ['NDL_LAW_INDEX', '0000000001'])


class NumberedTitleEvidence(unittest.TestCase):
    def setUp(self):
        self.cat = Catalogue([
            ('0000000001', '甲法', '昭和23年12月20日法律第256号'),
            ('0000000002', '乙規則', '昭和26年9月15日最高裁判所規則第8号'),
            ('0000000003', '新名称', '昭和27年4月28日政令第125号'),
            ('0000000004', '昭和二十三年七月二十二日附書簡に基く政令', '昭和23年7月31日政令第201号'),
            ('0000000005', '丙法の一部を改正する法律', '昭和22年12月26日法律第240号'),
            ('0000000006', '丁規則', '昭和22年農林省令第62号'),
        ])
        self.cat.add_title('甲条約第三条に基く政令', '0000000003')

    def lookup(self, name, serial=None, day='1965-01-01'):
        return self.cat.resolve(name, serial, day)

    def test_month_requires_exact_catalogue_month(self):
        self.assertEqual(self.lookup('昭和23年12月法律256號甲法'), ['NDL_LAW_INDEX','0000000001'])
        self.assertIsNone(self.lookup('昭和23年11月法律256号甲法'))
        self.assertIsNone(self.lookup('昭和23年12月法律256号甲法', day='1948-12-19'))
        self.assertIsNone(self.lookup('昭和22年7月農林省令62号丁規則'))

    def test_year_marker(self):
        self.assertEqual(self.lookup('昭和23法律256号'), ['NDL_LAW_INDEX','0000000001'])
        self.assertIsNone(self.lookup('昭和23第法律256号'))
        self.assertIsNone(self.lookup('昭和23法律256号別法'))

    def test_court_regulation(self):
        self.assertEqual(self.lookup('乙規則','昭和26年最高裁規則8号'), ['NDL_LAW_INDEX','0000000002'])
        self.assertIsNone(self.lookup('乙規則','昭和26年最高裁規則9号'))


    def test_amendment(self):
        self.assertEqual(self.lookup('丙法の一部改正','昭和22年法律240号'), ['NDL_LAW_INDEX','0000000005'])
        self.assertIsNone(self.lookup('丙法','昭和22年法律240号'))
        self.assertIsNone(self.lookup('丙法等の一部改正','昭和22年法律240号'))

    def test_unresolved_qualifier_on_month_number(self):
        self.assertIsNone(self.cat.resolve('昭和23年12月法律256号', decision_date='1960-01-01', qualified=True))

    def test_treaty_title_across_revision(self):
        former = '日本国とアメリカ合衆国との間の安全保障条約'
        current = '日本国とアメリカ合衆国との間の相互協力及び安全保障条約'
        cat = Catalogue([('0000000007',current+'第六条に基づく政令','昭和27年4月28日政令第125号')])
        cat.add_title(former+'第三条に基く政令','0000000007')
        number = '昭和27年政令125号'
        old, new = former+'3条に基く政令', current+'6条に基づく政令'
        self.assertEqual(cat.resolve(old, number, '1960-06-22')[1],'0000000007')
        self.assertIsNone(cat.resolve(old, number, '1960-06-23'))
        self.assertIsNone(cat.resolve(new, number, '1960-06-22'))
        self.assertEqual(cat.resolve(new, number, '1960-06-23')[1],'0000000007')


class NumberedTitleTest(unittest.TestCase):
    def parse(self, tail, name='試験法', date='2001-01-01'):
        text = '平成10年法律1号（' + name + '）' + tail
        laws = Catalogue([('0000000001', '試験法', '平成10年4月1日法律第1号')])
        (_, _, (ref,)), = candidates('1', text, spans(text), laws, date)
        return ref['layer_2_version_qualifier']

    def test_whole_law(self):
        self.assertIsNone(self.parse(''))


    def test_unconfirmed(self):
        self.assertIn('unresolved', self.parse('1条', '別法'))
        self.assertIn('unresolved', self.parse('1条', date='1997-01-01'))
        self.assertIn('unresolved', self.parse('の13'))

    def test_trailing_amendment(self):
        laws = Catalogue([('0000000001', '試験法', '平成10年4月1日法律第1号'),
                          ('0000000002', '改正法', '平成12年4月1日法律第2号')])
        for number in ('2','3'):
            note = f'（平成12年法律{number}号による改正前のもの）'
            text = '試験法1条' + note
            (_, _, (ref,)), = candidates('1', text, spans(text), laws, '2001-01-01')
            if number == '2':
                self.assertEqual(ref['layer_2_version_qualifier']['qualifier_text'], note)
                self.assertEqual(ref['layer_3_provision'], {'path': [{'Article': {'Num': '1'}}]})
            else:
                self.assertEqual(ref['layer_3_provision']['annotations_raw'], [note])
