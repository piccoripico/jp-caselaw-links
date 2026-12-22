import unittest
from scripts import build_release as build

MAIN = ('NDL_LAW_INDEX','0000000001')
EARLY = ('NDL_LAW_INDEX_EARLY_MEIJI','00000001')
URL = 'https://hourei.ndl.go.jp/simple/detail?lawId=0000000001'
OLD = 'https://dajokan.ndl.go.jp/simple/detail?current=-1&lawId=00000001'


class LawOutput(unittest.TestCase):
    def test_detail_url_requires_exact_identity_and_destination(self):
        for url in (URL+'2', URL+'&lawId=0000000001', URL.replace('detail','search'),
                    URL.replace('hourei','dajokan'), URL.replace('lawId','otherlawId')):
            with self.subTest(url=url), self.assertRaises(ValueError):
                build.wire_law(MAIN,('甲法',None,url),set(),set())

    def test_scoped_links_order_and_namespaces(self):
        links = {('egov','123AC0000000001'):MAIN[1],('nagoya','123a0001'):MAIN[1],
                 ('nagoya','124a0001'):'0000000002',('nagoya','124a0002'):'0000000002'}
        def rows():
            return list(build.law_rows({EARLY,MAIN},{MAIN[1]:('甲法','（甲）')},{MAIN[1]:URL},
                                       {EARLY[1]:['乙令',None,OLD]},links))
        main,early=rows()
        self.assertEqual([main['law_key'],early['law_key']],[list(MAIN),list(EARLY)])
        self.assertEqual(main['egov_law_url'],'https://laws.e-gov.go.jp/law/123AC0000000001')
        self.assertEqual(main['nagoya_law_database_url'],'https://jahis.law.nagoya-u.ac.jp/lawdb/l/123a0001')
        self.assertEqual(main['ndl_law_index_url'],'https://hourei.ndl.go.jp/#/detail?lawId=0000000001')
        self.assertEqual(early['ndl_law_index_url'],'https://dajokan.ndl.go.jp/#/detail?lawId=00000001')
        self.assertIsNone(early['egov_law_id'])
        self.assertIsNone(early['nagoya_law_database_url'])
        links['nagoya','123a0002']=MAIN[1]
        with self.assertRaisesRegex(ValueError,'複数'):
            rows()
