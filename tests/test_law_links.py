import unittest
from src.law_links import link, xml_number
from src.law_identity import Catalogue


class LinkTests(unittest.TestCase):
    def test_explicit_link(self):
        from src.law_links import resolve
        db = Catalogue([('0000000002','登記法','明治19年法律第1号')])
        rule = {'provider':'nagoya','document':'abc','candidate':None,'ndl_id':'0000000002'}
        self.assertEqual(resolve(db,[('nagoya','abc',None)],[rule]),{('nagoya','abc'):'0000000002'})
        with self.assertRaises(ValueError):
            resolve(db,[('nagoya','abc','明治19年法律第1号')],[rule])
        with self.assertRaises(ValueError):
            resolve(db,[],[rule])
        with self.assertRaises(ValueError):
            resolve(db,[],[rule,rule])

    def test_subtype_and_rule(self):
        xml = '<Law Era="Meiji" Year="40" LawType="MilitaryOrdinance" LawSubtype="軍令陸" Num="1">'
        self.assertEqual(xml_number(xml.encode()),'明治40年軍令陸第1号')
        db = Catalogue([('0000000003','規則','（昭和24年1月1日人事院規則1―2）')])
        self.assertEqual(link(db,'昭和二十四年人事院規則一―二'),'0000000003')

    def test_law_number(self):
        data = b'<Law Era="Meiji" Year="19" LawType="Act" Num="1">'
        self.assertEqual(xml_number(data),'明治19年法律第1号')
        db = Catalogue([('0000000002','登記法','明治19年法律第1号')])
        self.assertEqual(link(db,xml_number(data)),'0000000002')
        self.assertIsNone(link(db,'昭和21年憲法'))

    def test_nonunique(self):
        db = Catalogue([('0000000002','名','平成元年法律1号'),('0000000003','別名','平成元年法律1号')])
        self.assertIsNone(link(db,'平成元年法律1号'))
