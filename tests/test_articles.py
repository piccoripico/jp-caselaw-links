import unittest
from src.court_b_sources import read_rdf
from src.court_b_articles import case_articles, law_articles

PREFIX = '@prefix dbp: <http://ja.dbpedia.org/resource/> .'
ARTICLE = """caselaw:C甲
rdf:type caselawo:CaseNumber;
rdfs:label "C甲"@ja;
rdfs:comment "原文  1"@ja;
caselawp:popularname "甲事件"@ja;
owl:sameAs dbp:甲事件;
."""
HEAD = [line.encode() for group in "DJT" for line in
        (f"caselaw:{group}000031", 'caselawp:id "000031";')]


class ArticleTests(unittest.TestCase):
    def test_article_pairs_and_related_only(self):
        data = case_articles([PREFIX, *ARTICLE.splitlines(),
                              *ARTICLE.replace('甲事件','乙事件').replace('1','2').splitlines(),
                              'caselaw:C乙 rdf:type caselawo:CaseNumber; rdfs:seeAlso dbp:関連_%28記事%29 .'])
        self.assertEqual([r['label'] for r in data['C甲']['sameAs']], ['甲事件', '乙事件'])
        self.assertTrue(all(set(r) == {'label', 'uri', 'wikipedia_url'} for r in data['C甲']['sameAs']))
        self.assertEqual(data['C乙'], dict(casenumber='C乙',sameAs=[],seeAlso=[
            dict(label='関連 (記事)',uri='http://ja.dbpedia.org/resource/関連_%28記事%29',
                 wikipedia_url='https://ja.wikipedia.org/wiki/関連_%28記事%29')]))
        with self.assertRaises(ValueError):
            case_articles([PREFIX,*ARTICLE.replace('dbp:甲','dbp:乙').splitlines()])

    def test_law_conflict(self):
        row = 'law:123 owl:sameAs dbp:甲法 .'
        self.assertEqual(law_articles([PREFIX,row])['123'],
                         ('http://ja.dbpedia.org/resource/甲法','https://ja.wikipedia.org/wiki/甲法'))
        with self.assertRaises(ValueError):
            law_articles([PREFIX,row,row.replace('甲','乙')])

    def test_trial_and_orphan(self):
        link = '<http://ds.rois.ac.jp/caselaw/property/case> caselaw:C裁判所甲; .'.encode()
        number = 'caselaw:C裁判所甲 rdf:type caselawo:Case; caselawp:casenumber caselaw:C甲;'.encode()
        self.assertEqual(read_rdf(HEAD+[link,link,number],{31})[3],{31:['C甲']})
        full = number.replace(b'caselawp:casenumber', b'<http://ds.rois.ac.jp/caselaw/property/casenumber>')
        self.assertEqual(read_rdf(HEAD+[link,full],{31})[3],{31:['C甲']})
        with self.assertRaises(ValueError):
            read_rdf(HEAD+[b'caselaw:D000031 caselawp:reflawCore law:X .'],{31})
