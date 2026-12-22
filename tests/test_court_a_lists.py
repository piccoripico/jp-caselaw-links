from contextlib import closing
import sqlite3
import unittest

from src.court_a_generation import references
from src.law_identity import Catalogue
from src.reciprocal_indexes import canonical, compare, create, memberships


class CitationLists(unittest.TestCase):
    def parse(self, text):
        catalogue = Catalogue([('0000000001', '刑法', '明治40年4月24日法律第45号')])
        return references('1', text, catalogue, decision_date='2002-01-01')

    def test_new_paragraph_resets_item(self):
        rows = self.parse('刑法19條1號2項')
        self.assertEqual([r['reference_index'] for r in rows], [0, 1])
        self.assertEqual(rows[0]['citation_key'], rows[1]['citation_key'])
        self.assertEqual([r['layer_3_provision']['path'] for r in rows], [
            [{'Article': {'Num': '19'}}, {'Item': {'Num': '1'}}],
            [{'Article': {'Num': '19'}}, {'Paragraph': {'Num': '2'}}]])
        self.assertEqual([r['source_text']['provision'] for r in rows], [['19條1號'], ['2項']])

    def test_same_field_two_paragraphs(self):
        rows = self.parse('刑法19条1項・2項')
        self.assertEqual([r['reference_index'] for r in rows], [0, 1])

    def test_parenthetical_article(self):
        rows = self.parse('刑法12条（13条）')
        self.assertEqual([r['source_text']['provision'] for r in rows], [['12条'], ['（13条）']])

    def test_article_endpoints_and_scope(self):
        def article(num):
            return {'path': [{'Article': {'Num': num}}]}
        loc = {'range': {'start': article('3'), 'end': article('6')}}
        other = {'grouped_locations': [article('4'), {'path': [{'SupplProvision': {}}, {'Article': {'Num': '5'}}]}]}
        index = memberships([('A', str(i), 1, 'n', 'law', a) for i, a in enumerate([loc, other])])
        self.assertEqual({key[-1] for key in index['article']}, {'3','4','6'})

    def test_article_and_table_excerpts(self):
        for text in ('刑法2条別表乙号','刑法2条別表乙号24','刑法2条別表第1'):
            with self.subTest(text=text):
                rows = self.parse(text)
                self.assertEqual([r['source_text']['provision'] for r in rows],
                                 [['2条'], [text[4:]]])
                self.assertEqual([r['layer_1_cited_law']['citation_text'] for r in rows], [text]*2)

    def test_supplementary_articles_in_lists(self):
        catalogue = Catalogue([
            ('0000040210', '麻薬取締法', '昭和23年7月10日法律第123号'),
            ('0000000001', '架空法', '昭和23年7月10日法律第124号'),
        ])
        for text, expected in [
            ('麻薬取締法65条', [('65', True)]),
            ('麻薬取締法74条', [('74', True)]),
            ('麻薬取締法65条74条', [('65', True), ('74', True)]),
            ('麻薬取締法6条74条', [('6', False), ('74', True)]),
            ('麻薬取締法附則65条', [('65', True)]),
            ('架空法65条74条', [('65', False), ('74', False)]),
        ]:
            with self.subTest(text=text):
                rows = references('1', text, catalogue, decision_date='1951-03-01')
                paths = [row['layer_3_provision']['path'] for row in rows]
                self.assertEqual(paths, [
                    ([{'SupplProvision': {}}] if supplementary else []) +
                    [{'Article': {'Num': number}}] for number, supplementary in expected])

    def test_parts_index_matches_reverse(self):
        def article(n):
            return {'path': [{'Article': {'Num': n}}]}
        loc = {'parts': [
            article('94'), article('94'), {'parts': [article('110')]},
            {'range': {'start': article('3'), 'end': article('6')}},
            {'path': [{'SupplProvision': {}}, {'Article': {'Num': '74'}}]},
            {'path': [{'Preamble': {}}]}, {'path': [{'AppdxTable': {}}]},
        ]}
        index = memberships([('A', 'a', 1, 'n', 'law', loc)])
        self.assertEqual(set(index['article']), {('n', 'law', n) for n in ('94','110','3','6')})
        with closing(sqlite3.connect(':memory:')) as db:
            create(db)
            db.execute("INSERT INTO linked VALUES ('A','a',1,'n','law',?,NULL)", (canonical(loc),))
            compare(db, index)
