import unittest
from src.court_a_generation import candidates, references, spans
from src.court_a_parser.address_runtime import make_address
from src.court_a_parser.compound import special_address
from src.court_a_parser.reference_field import parse_reference_field
from src.law_identity import Catalogue


def parse(text):
    mention, = parse_reference_field(text)
    parsed = mention.parsed
    return parsed['law_designation_raw'], make_address(parsed['provision'], 'EXACT')[0]


class ArticleAndPart(unittest.TestCase):


    def test_part_spelling(self):
        for ending in ['第3章家庭裁判所', '第1章第2節', '第3章公判（271条以下）']:
            with self.subTest(ending=ending):
                old = parse('裁判所法第3篇' + ending)
                self.assertEqual(old, parse('裁判所法第3編' + ending))
                self.assertEqual(old[1]['path'][0], {'Part': {'Num': '3'}})

    def test_title_containing_part_character(self):
        title = '警察予備隊の部隊の編成及び組織に関する規程'
        self.assertEqual(parse(title + '18条'), (title, {'path': [{'Article': {'Num': '18'}}]}))


class BareArticleTest(unittest.TestCase):
    date = '2002-01-01'

    def setUp(self):
        self.cat = Catalogue([('0000000001', '刑法', '明治40年4月24日法律第45号')])

    def parse(self, text, *, date=None):
        return references('1', text, self.cat, decision_date=date or self.date)

    def test_equivalent_to_explicit_article(self):
        for number in ('10', '１３'):
            with self.subTest(number=number):
                raw = '刑法' + number
                actual, = self.parse(raw)
                explicit, = self.parse(raw + '条')
                self.assertEqual(actual['layer_1_cited_law']['citation_text'], raw)
                self.assertEqual(actual['layer_1_cited_law']['law_designation'], '刑法')
                self.assertEqual(actual['layer_1_cited_law']['law_key'], explicit['layer_1_cited_law']['law_key'])
                self.assertEqual(actual['layer_3_provision'], explicit['layer_3_provision'])

    def test_repeated_source(self):
        first, second = self.parse('刑法10條，刑法10')
        self.assertNotEqual(first['citation_key'], second['citation_key'])
        self.assertEqual(first['layer_3_provision'], second['layer_3_provision'])


    def test_full_title_has_priority(self):
        self.cat.add_title('刑法10', '0000000001')
        row, = self.parse('刑法10')
        self.assertEqual(row['layer_1_cited_law']['law_designation'], '刑法10')
        self.assertIsNone(row['layer_3_provision'])


def address(text):
    return special_address(text,parse_reference_field(text)[0].parsed)


class CompoundTests(unittest.TestCase):


    def test_no_implicit_law(self):
        self.assertIsNone(address('同条1項'))


class ParentAddressTest(unittest.TestCase):
    def paths(self, text):
        laws = Catalogue([('0000000001', '試験法', '平成10年4月1日法律第1号'),
                          ('0000000002', '別法', '平成10年4月1日法律第2号')])
        return [ref['layer_3_provision']['path'] for _, _, (ref,) in
                candidates('1', text, spans(text), laws, '2003-06-01')]

    def test_parent_article(self):
        first, second = self.paths('試験法24条1項，試験法3項')
        self.assertEqual(second, [first[0], {'Paragraph': {'Num': '3'}}])

    def test_supplement_chain(self):
        paths = self.paths('試験法附則3項，試験法4項，試験法11項')
        self.assertEqual(paths[-1], [{'SupplProvision': {}}, {'Paragraph': {'Num': '11'}}])

    def test_bare_item(self):
        first, second = self.paths('試験法2条1項1号，2号')
        self.assertEqual(second, first[:2] + [{'Item': {'Num': '2'}}])

    def test_no_inference(self):
        for text in ('試験法7条，試験法8号', '試験法7条1号，別法3号',
                     '試験法7条1項，試験法7条2号', '試験法7条1項，試験法1項'):
            with self.subTest(text=text):
                self.assertEqual(len(self.paths(text)[-1]), 2 if text.endswith('7条2号') else 1)
