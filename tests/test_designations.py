import unittest

from src.law_identity import Catalogue
from src.court_a_generation import references


class DesignationTest(unittest.TestCase):
    def test_explicit_number_with_year_only(self):
        db = Catalogue([('0000000068','利息制限法','（明治10年太政官布告第66号）'),
                        ('0000046978','利息制限法','（昭和29年5月15日法律第100号）')])
        db.index_designations({'利息制限法':['昭和29年法律第100号']})
        number = '明治10年太政官布告66号'
        self.assertEqual(db.resolve('利息制限法',number,'1955-03-01'),['NDL_LAW_INDEX','0000000068'])
        self.assertIsNone(db.resolve('利息制限法',number,'1877-03-01'))
        self.assertIsNone(db.resolve('利息制限法',number,'1876-03-01'))

    def setUp(self):
        self.cat = Catalogue([
            ('0000017597','刑事訴訟法','（大正11年5月5日法律第75号）'),
            ('0000040192','刑事訴訟法','（昭和23年7月10日法律第131号）'),
            ('0000009467','刑法','（明治40年4月24日法律第45号）'),
            ('0000000001','刑法','（明治13年7月17日太政官布告第36号）'),
        ])
        self.cat.index_designations({
            '刑訴法':['大正11年法律75号','昭和23年法律131号'],
            '旧刑訴法':['大正11年法律第75号'],
            '刑法':['明治四十年法律第四十五号'],
        })

    def identify(self, text, date):
        row, = references('123',text,self.cat,decision_date=date)
        return row['layer_1_cited_law']['law_key'][1]


    def test_source_conflict(self):
        with self.assertRaises(ValueError):
            self.cat.index_designations({'別名':['該当なし']})
