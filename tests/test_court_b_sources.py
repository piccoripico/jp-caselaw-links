import unittest

from src.court_b_sources import law_metadata, provider_laws, resolved_sources, source
from src.law_identity import Catalogue


class CourtBRdfTests(unittest.TestCase):
    def test_metadata(self):
        entries = {}
        text = [b'law:123\n',b'  lawp:lawTitle "test"@ja;\n',b'  lawp:lawNum "num"@ja .\n']
        self.assertEqual(list(law_metadata(text,entries)),text)
        self.assertEqual(entries['123']['lawNum'],'num')

    def test_unused_rule(self):
        with self.assertRaises(ValueError):
            list(resolved_sources({}, {}, {'a':{}}))

    def test_source(self):
        refs = {(123, 'code_1'): 2}
        catalogue = Catalogue([('0000000001', '甲法', '平成元年法律第1号')])
        laws = provider_laws(refs, {'code': {'lawNum': '平成元年法律第1号'}}, catalogue, {}, {})
        result, = resolved_sources(refs, laws, {})
        self.assertEqual(result['law_key'], ['NDL_LAW_INDEX', '0000000001'])
        self.assertEqual(result['raw'],'code_1')
        self.assertEqual(result['rdf_count'],2)

    def test_unknown(self):
        with self.assertRaises(ValueError):
            list(resolved_sources({(123,'law'):1},{},{}))

    def test_conflict_requires_identity_for_each_source(self):
        refs = {(123, 'code_1'): 1, (123, 'code_2'): 2}
        catalogue = Catalogue([('0000000001', '甲法', '平成元年法律第1号'),
                               ('0000000002', '乙法', '平成元年法律第2号')])
        entries = {'code': {'lawTitle': '乙法', 'lawNum': '平成元年法律第1号'}}
        laws = provider_laws(refs, entries, catalogue, {}, {})
        rules = {}
        for case, raw in refs:
            row = source(str(case).zfill(6), raw, refs[case, raw], None)
            rule = {k: row[k] for k in ('source_id', 'source_sha256', 'hanrei_id', 'document_id')}
            rule.update(correction_reason='reference_identified_from_court_record',
                        law_key=['NDL_LAW_INDEX', '0000000002'])
            rules[row['source_id']] = rule
        rows = list(resolved_sources(refs, laws, rules))
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row['baseline_ndl'], '0000000001')
            self.assertEqual(row['law_key'], ['NDL_LAW_INDEX', '0000000002'])
        del rule['law_key']
        rule['address'] = ['3', None, None]
        with self.assertRaisesRegex(ValueError, 'Unresolved provider law'):
            list(resolved_sources(refs, laws, rules))
        del rules[rule['source_id']]
        with self.assertRaisesRegex(ValueError, 'Unresolved provider law'):
            list(resolved_sources(refs, laws, rules))
