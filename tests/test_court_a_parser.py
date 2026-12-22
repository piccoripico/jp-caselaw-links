import unittest

from src.court_a_parser.reference_field import parse_reference_field
from src.court_a_parser.reference_parser import parse


class CourtAParser(unittest.TestCase):
    def test_supplementary_provision_is_structured(self):
        reference = parse('架空手続法附則第2項', law_aliases=set())
        self.assertEqual(reference['layer1'], {'law_designation': '架空手続法'})
        self.assertEqual(reference['layer3']['path'], [
            {'SupplProvision': {}}, {'Paragraph': {'Num': '2'}},
        ])

    def test_amendment_qualifier_is_preserved(self):
        raw = '架空資料法（令和4年法律第3号による改正前のもの）第5条'
        mention, = parse_reference_field(raw)
        self.assertEqual(mention.parsed['law_designation_raw'], '架空資料法')
        self.assertEqual(mention.parsed['version_qualifier_raw'], '（令和4年法律第3号による改正前のもの）')

    def test_popular_name_alone_is_a_note(self):
        result = parse('架空手続法（架手法）２条６項', law_aliases={('架空手続法', '架手法')})
        self.assertEqual(result['layer1'], {'law_designation': '架空手続法'})
        self.assertEqual(result['layer2'], {'qualifier_text': '（架手法）'})
        self.assertEqual(result['layer3']['path'], [{'Article': {'Num': '2'}}, {'Paragraph': {'Num': '6'}}])

    def test_only_second_parenthesis_is_the_version(self):
        prefix = '架空手続法（架手法）'
        for word, relation in [('前', 'before_amendment'), ('後', 'after_amendment')]:
            clause = f'（令和４年法律第６８号による改正{word}のもの）'
            result = parse(prefix + clause + '８９条１項１号', law_aliases={('架空手続法', '架手法')})
            self.assertEqual(result['layer2'], {
                'qualifier_text': clause, 'relation': relation,
                'qualifier_span_in_fragment': [len(prefix), len(prefix + clause)]})

    def test_unconfirmed_note_or_extra_condition_is_not_consumed(self):
        for note in ('（旧法）', '（別法）', '（架手法）（不明）',
                     '（架手法）（令和４年法律第６８号による改正前のもの）（注）'):
            with self.subTest(note=note):
                result = parse('架空手続法' + note + '３条',
                               law_aliases={('架空手続法', '架手法'), ('別の法律', '別法')})
                self.assertNotIn('layer2', result)
