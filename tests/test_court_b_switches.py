import unittest

from src.court_b_sources import source


class CourtBSwitchTests(unittest.TestCase):
    def test_disabled_address_is_not_a_new_build(self):
        from src.court_b_corrections import switched, apply
        base = ['NDL_LAW_INDEX','0000009467']
        row = source('050241','140AC0000000045_56_1-5',1,base)
        rule = {k:row[k] for k in ('source_id','source_sha256','hanrei_id','document_id')}
        rule.update(correction_reason='reference_identified_from_court_record',
                    address=['56','1',None])
        self.assertEqual(switched(row,{}),(base,None,False))
        self.assertEqual(switched(row,{row['source_id']:rule}),(base,['56','1',None],False))
        with self.assertRaises(ValueError):
            apply(row,None)


    def test_numbers(self):
        from src.law_identity import number_key
        self.assertEqual(number_key('平成元年法律第九十一号'),number_key('（平成元年12月22日法律第91号）'))
        self.assertEqual(number_key('昭和三十二年法務省・建設省令第一号'),number_key('昭和32年法務省、建設省令第1号'))
        self.assertNotEqual(number_key('昭和21年法律第86号'),number_key('昭和21年勅令第86号'))

    def test_parts_and_occurrences(self):
        row = source('000123','123AC0000000029_409-2_1',3,None)
        self.assertEqual(row['hanrei_id'],'123')
        self.assertEqual(row['document_id'],'000123')
        self.assertEqual(row['article'],'409-2')
        self.assertEqual(row['paragraph'],'1')
        self.assertEqual(row['rdf_count'],3)
        self.assertEqual(row['source_id'],source('000123',row['raw'],4,None)['source_id'])

    def test_shapes(self):
        for doc,raw in [('123','abc'),('000123','abc_1_2_3_4'),('000123','abc__1')]:
            with self.assertRaises(ValueError):
                source(doc,raw,1,None)

    def test_source_id_preserves_document_and_raw_bytes(self):
        raw = '123AC0000000029_409-2_1'
        row = source('000123', raw, 3, None)
        self.assertEqual(row['source_id'], '467e670fe05435c8c6bb9d4ec39b94f6144aa0c5f2724ad1362bf970a0d876c3')
        base = ['NDL_LAW_INDEX', '0000000001']
        self.assertEqual(row['source_id'], source('000123', raw, 7, base)['source_id'])
        self.assertNotEqual(row['source_id'], source('000124', raw, 3, None)['source_id'])
        self.assertNotEqual(row['source_id'], source('000123', raw.lower(), 3, None)['source_id'])
        self.assertEqual(source('000123', '昭和二年規則_1', 1, None)['source_id'],
                         '8ed521cbe75f4150cb3bbe529fed07cf1dc4fb56f138a3509b1e1c2ddc914fa9')

    def test_reject_source_separator_in_raw_code(self):
        with self.assertRaises(ValueError):
            source('000123', 'code\0_1', 1, None)
