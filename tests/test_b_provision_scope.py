import json
from pathlib import Path
import unittest

from scripts import verify_release as verify
from src import court_b_sources as sources
from src.court_b_corrections import bind_rules, switched
from src.reciprocal_indexes import memberships

OLD = ['NDL_LAW_INDEX', '0000040210']


class ProvisionScopeTests(unittest.TestCase):
    def test_verified_supplementary_only(self):
        for case, suffix, expected in [
            ('054419', '65_1', 'supplementary'), ('054588', '74', 'supplementary'),
            ('051245', '74', 'unconfirmed'), ('054419', '65_2', 'unconfirmed'),
            ('054419', '63', None), ('061592', '64-2-1', 'unconfirmed')
        ]:
            row = sources.source(case, '323AC0000000123_' + suffix, 1, OLD)
            self.assertEqual(sources.base_scope(row), expected)

    def test_switch_both_law_and_branch(self):
        rules = bind_rules(json.loads((Path(__file__).resolve().parents[1] /
                                      'corrections/court-b.json').read_bytes()))
        row = sources.source('061592', '323AC0000000123_64-2-1_1', 1, OLD)
        self.assertEqual(switched(row, rules), (['NDL_LAW_INDEX','0000045719'], ['64_2','1',None], False))
        self.assertEqual(switched(row, {}), (OLD, ['64_2_1','1',None], False))

    def test_law_only_and_supplementary(self):
        args = ('s', '1', OLD, ['65', None, None])
        bare = verify.forward_b(*args)
        sup = verify.forward_b(*args, scope='supplementary')
        limited = verify.forward_b(*args, limited=True)
        unknown = verify.forward_b(*args, scope='unconfirmed')
        self.assertEqual(len({str(x[-1]) for x in (bare,sup,limited)}), 3)
        for row, count in [(sup,1), (unknown,0)]:
            index = memberships([row])
            self.assertEqual(len(index['law']), 1)
            self.assertEqual(len(index['article']), 0)
            self.assertEqual(len(index['address']), count)
