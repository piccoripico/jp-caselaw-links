from datetime import date
import unittest

from scripts import build_release
from src.corrections import decisions, fingerprint, text_hash
from src.excel_rows import case_row, FIELDS


class DateReview(unittest.TestCase):
    def setUp(self):
        self.data = dict.fromkeys(FIELDS)
        self.data.update(saiban_nengappi='昭和57年8月11日',saiban_nengappi_iso='1982-08-11',
                         genshin_saiban_nengappi='昭和62年6月22日',genshin_saiban_nengappi_iso='1987-06-22',
                         detail_url='detail',zenbun_urls=['pdf'])
        self.rule = dict(before_sha256=text_hash('昭和62年6月22日'),date_wareki='昭和57年6月22日',
                         correction_basis='decision_text')

    def apply(self,rule):
        item = dict(hanrei_id='1',date_corrections={'genshin_saiban_nengappi':rule})
        decision = decisions([item])['1']
        build_release.apply_dates('1',self.data,decision['date_corrections'])
        return case_row('1',self.data,None)

    def test_both_dates_in_separate_columns(self):
        dates = dict(genshin_saiban_nengappi=self.rule, saiban_nengappi=dict(
            before_sha256=text_hash('昭和57年8月11日'), date_wareki='昭和57年8月12日',
            correction_basis='case_history'))
        decision = decisions([dict(hanrei_id='1',date_corrections=dates)])['1']
        build_release.apply_dates('1',self.data,decision['date_corrections'])
        row = case_row('1',self.data,None)
        self.assertEqual(row[14:22],[date(1982,8,11),date(1987,6,22),
            '昭和57年8月12日',date(1982,8,12),'審級履歴の記載',
            '昭和57年6月22日',date(1982,6,22),'当該裁判書の記載'])

    def test_original_and_correction_without_citations(self):
        row=self.apply(self.rule)
        self.assertEqual(row[14],date(1982,8,11))
        self.assertEqual(row[10],'昭和62年6月22日')
        self.assertEqual(row[15],date(1987,6,22))
        self.assertEqual(row[16:22],[None,None,None,'昭和57年6月22日',date(1982,6,22),'当該裁判書の記載'])
        self.assertEqual(self.data['date_corrections']['genshin_saiban_nengappi'],
                         dict(date_wareki='昭和57年6月22日',date_iso='1982-06-22',correction_basis='decision_text'))

    def test_unresolved_has_only_result(self):
        rule=self.unresolved()
        row=self.apply(rule)
        self.assertEqual(self.data['date_corrections'],{'genshin_saiban_nengappi':{'correction_basis':'unresolved_date_conflict'}})
        self.assertEqual(row[16:22],[None,None,None,None,None,'日付の矛盾・補正不能'])
        self.data['saiban_nengappi']='昭和58年8月11日'
        self.data['saiban_nengappi_iso']='1983-08-11'
        with self.assertRaises(ValueError):
            self.apply(rule)

    def test_reject_invalid_date_rule(self):
        for patch in [dict(before_sha256='0'*64),dict(correction_basis='unknown'),
                      dict(correction_basis='unresolved_date_conflict'),dict(date_wareki='昭和57年2月29日'),
                      dict(date_wareki='昭和62年6月22日'),dict(date_wareki='昭和58年6月22日'),
                      dict(date_note=''),dict(date_iso='1982-06-22')]:
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                self.apply(dict(self.rule,**patch))

    def unresolved(self):
        originals = {k:self.data[k] for k in ('saiban_nengappi','genshin_saiban_nengappi')}
        return dict(before_sha256=fingerprint(originals), correction_basis='unresolved_date_conflict')

    def test_mixed_review_in_either_order(self):
        self.data.update(genshin_saiban_nengappi='昭和2年7月29日',genshin_saiban_nengappi_iso='1927-07-29')
        upper = dict(before_sha256=text_hash(self.data['saiban_nengappi']),date_wareki='昭和57年8月12日',
                     correction_basis='decision_text')
        dates = dict(saiban_nengappi=upper,genshin_saiban_nengappi=self.unresolved())
        for rules in (dates,dict(reversed(list(dates.items())))):
            data = self.data.copy()
            build_release.apply_dates('1',data,rules)
            self.assertEqual(case_row('1',data,None)[16:22],
                             ['昭和57年8月12日',date(1982,8,12),'当該裁判書の記載',
                              None,None,'日付の矛盾・補正不能'])

    def test_upper_conflict_with_missing_counterpart(self):
        self.data.update(genshin_saiban_nengappi=None,genshin_saiban_nengappi_iso=None)
        rule = self.unresolved()
        build_release.apply_dates('1',self.data,{'saiban_nengappi':rule})
        self.assertEqual(self.data['date_corrections']['saiban_nengappi'],
                         {'correction_basis':'unresolved_date_conflict'})
        with self.assertRaises(ValueError):
            self.apply(rule)

    def test_unresolved_requires_both_originals(self):
        rule = self.unresolved()
        with self.assertRaises(ValueError):
            self.apply(dict(rule,before_sha256=self.rule['before_sha256']))
        self.data.update(genshin_saiban_nengappi='昭和62年6月23日',genshin_saiban_nengappi_iso='1987-06-23')
        with self.assertRaises(ValueError):
            self.apply(rule)

    def test_reversal_resolution_and_retirement(self):
        with self.assertRaises(ValueError):
            build_release.apply_dates('1',self.data,{})
        self.apply(self.unresolved())
        self.apply(self.rule)
        self.assertEqual(self.data['date_corrections']['genshin_saiban_nengappi']['date_iso'],'1982-06-22')
        fresh = dict(self.data,genshin_saiban_nengappi='昭和57年8月11日',genshin_saiban_nengappi_iso='1982-08-11')
        del fresh['date_corrections']
        build_release.apply_dates('1',fresh,{})
        self.assertNotIn('date_corrections',fresh)
