from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.court_b_sources import read_rdf, law_metadata
from src.source_inputs import json_file


PROPERTY = b'http://ds.rois.ac.jp/caselaw/property/'


def predicate(name, full):
    return b'<' + PROPERTY + name + b'>' if full else b'caselawp:' + name


class PredicateForms(unittest.TestCase):
    def records(self, full=()):
        def prop(name):
            return predicate(name, name in full)
        rows = []
        for group in (b'D', b'J', b'T'):
            rows.extend([b'caselaw:' + group + b'000031', prop(b'id') + b' "000031";'])
        return rows + [
            prop(b'case') + b' caselaw:CourtABC; .',
            b'caselaw:CourtABC rdf:type caselawo:Case; rdfs:label "T#1"@ja; '
            + prop(b'casenumber') + b' caselaw:CABC; .',
            b'caselaw:D000031 ' + prop(b'reflaw') + b' law:X .',
            b'caselaw:D000031 ' + prop(b'reflawCore') + b' law:X . # note',
        ]

    def test_predicates_in_both_forms(self):
        from itertools import combinations
        names = (b'case', b'casenumber', b'reflaw', b'reflawCore', b'id')
        expected = ({31}, {(31,'X'):1}, {(31,'X')}, {31:['CABC']})
        for n in range(len(names)+1):
            for full in combinations(names,n):
                with self.subTest(full=full):
                    self.assertEqual(read_rdf(self.records(full),{31}),expected)

    def test_subject_comment(self):
        lines = self.records((b'case',))
        lines[0] += b' # id follows'
        self.assertEqual(read_rdf(lines,{31})[0],{31})

    def test_comments_literals_and_vocabulary(self):
        lines = self.records()
        lines.extend([
            b'# caselawp:case caselaw:CBad;',
            b'caselaw:D000031 rdfs:label "caselawp:reflaw law:Bad" .',
            b'rdfs:comment "a \\"quoted\\" caselawp:case #1" ;',
            b'rdfs:subPropertyOf caselawp:reflaw ;',
            b'caselawp:reflawCore a owl:ObjectProperty ;',
            b'caselawp:id', b'a owl:DatatypeProperty ;',
            b'caselawp:case', b'a owl:ObjectProperty ;',
            b'caselaw:D000031 caselawp:reflaw law:Y . # caselawp:reflawCore law:Y .',
        ])
        self.assertEqual(read_rdf(lines,{31}),({31},{(31,'X'):1,(31,'Y'):1},{(31,'X')},{31:['CABC']}))

    def test_line_number_for_unsupported_forms(self):
        for full in (False,True):
            for name,record in (
                (b'case', b'%s caselaw:CA, caselaw:CB; .'),
                (b'casenumber', b'caselaw:CA %s "unknown"; .'),
                (b'casenumber', b'caselaw:CA %s caselaw:C111, caselaw:C222; .'),
                (b'casenumber', b'caselaw:CA %s caselaw:C111,caselaw:C222; .'),
                (b'reflaw', b'caselaw:D000031 %s law:X, law:Y .'),
                (b'reflaw', b'caselaw:D000031 %s law:X,law:Y .'),
                (b'reflawCore', b'bad:D000031 %s law:X .'),
                (b'reflawCore', b'%s law:X ;'),
            ):
                with self.subTest(record=record,full=full), self.assertRaisesRegex(ValueError,'7行目'):
                    read_rdf(self.records()[:6]+[record % predicate(name,full)],{31})
            with self.assertRaisesRegex(ValueError,'2行目'):
                read_rdf([b'caselaw:D000031',predicate(b'id',full)+b' "999999";'],{31})

    def test_new_article_and_reference_reach_review(self):
        from scripts.review_update import compare_case
        from src.update_review import Review
        from src.court_b_sources import source
        def sample(lines):
            _,refs,core,numbers = read_rdf(lines,{31})
            items = []
            for pair,count in refs.items():
                code = pair[1]
                row = source('000031',code,count,None)
                ref = dict(source_id=row['source_id'],reflaw=code,base_law_key=None)
                if pair in core:
                    ref['reflawCore'] = code
                items.append(ref)
            return dict(case_numbers=numbers.get(31,[]),b=items)
        lines = self.records((b'reflaw',b'reflawCore'))
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with Review(root,['old','new']) as report:
                compare_case(report,'31',sample(lines[:6]),sample(lines),{})
            self.assertEqual(json_file(root/'summary.json')['domains'],
                             {'B事件通称・関連記事':1,'B出典順':1,'B出典':1})
            self.assertIn('"reflawCore"',(root/'joined.jsonl').read_text(encoding='utf8'))


class InputFormat(unittest.TestCase):
    def test_shared_id_and_all_reflaw_only(self):
        ids=[f'caselaw:{kind}000031\n\tcaselawp:id "000031";\n' for kind in 'DJT']
        rows=ids+['caselaw:D000031 caselawp:reflaw law:X_1 .\n']*2
        rows+=['caselaw:D000031 caselawp:reflawCore law:X_1 .\n',
               'law:X_1 a lawo:Clause; lawp:law law:X .\n',
               'caselaw:D000031 caselawp:reflaw law:X .\n']
        self.assertEqual(read_rdf(''.join(rows).encode().splitlines(),{31}),({31},{(31,'X_1'):2,(31,'X'):1},{(31,'X_1')},{}))
        with self.assertRaises(ValueError):
            read_rdf(''.join(rows[1:]).encode().splitlines(),{31})

    def test_whitespace_and_fail_closed(self):
        lines=[f' caselaw:{k}000031\n  caselawp:id\t"000031" ;' for k in 'DJT']
        head='\n'.join(lines).encode().splitlines()
        self.assertEqual(read_rdf(head+[b'  caselaw:D000031 caselawp:reflaw\tlaw:X_1 .',
                                       b'\tlaw:X_1 a lawo:Clause ; lawp:law\tlaw:X .'],{31})[1],
                         {(31,'X_1'):1})
        for row in [b'caselaw:D000031 caselawp:reflaw <bad> .',b'caselawp:reflaw law:X ;',
                    b'caselaw:D000031 caselawp:reflaw law:X, law:Y .']:
            with self.assertRaises(ValueError):
                read_rdf(head+[row],{31})

    def test_metadata_is_not_silently_dropped(self):
        entries={}
        list(law_metadata([b' law:X lawp:lawTitle\t"sample" ; lawp:lawNum  "no" .'],entries))
        self.assertEqual(entries,{'X':{'lawTitle':'sample','lawNum':'no'}})
        with self.assertRaises(ValueError):
            list(law_metadata([b'law:X lawp:lawNum invalid .'],{}))

    def test_repeated_metadata_preserves_all_distinct_fields(self):
        lines = [b'law:X lawp:lawTitle "A" .', b'law:Y lawp:lawTitle "B" .',
                 b'law:X lawp:lawTitle "A" ;', b'   lawp:lawNum "12" ; rdfs:label "C" .']
        entries = {}
        self.assertEqual(list(law_metadata(lines, entries)), lines)
        self.assertEqual(entries, {'X': {'lawTitle': 'A', 'lawNum': '12', 'label': 'C'},
                                   'Y': {'lawTitle': 'B'}})

    def test_metadata_conflicts_include_source_locations_without_overwrite(self):
        for prop in ('lawp:lawTitle', 'lawp:lawNum', 'rdfs:label'):
            key = prop.split(':')[1]
            with self.subTest(prop=prop):
                entries = {}
                lines = [f'law:X {prop} "old" .'.encode(), b'law:Y lawp:lawTitle "A" .',
                         f' law:X {prop} "new" .'.encode()]
                with self.assertRaisesRegex(ValueError, f'X.*{key}.*1.*old.*3.*new'):
                    list(law_metadata(lines, entries))
                self.assertEqual(entries['X'][key], 'old')

    def test_unfinished_law_fails_before_another_subject_or_eof(self):
        for tail in ([], [b'law:Y lawp:lawTitle "Y" .'], [b'law:X_1 a lawo:Clause .'],
                     [b'caselaw:D000001']):
            with self.subTest(tail=tail), self.assertRaisesRegex(ValueError, 'X.*2.*未完'):
                list(law_metadata([b'# heading', b'law:X lawp:lawNum "12" ;', *tail], {}))

    def test_review_stops_on_conflicting_law(self):
        import gzip
        from scripts.review_update import Snapshot
        from types import SimpleNamespace
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'input.ttl.gz'
            path.write_bytes(gzip.compress(b'law:X lawp:lawTitle "A" ; lawp:lawTitle "B" .'))
            snapshot = SimpleNamespace(paths={'rdf': path}, selection={31})
            with self.assertRaisesRegex(ValueError, 'X.*lawTitle.*A.*B'):
                Snapshot.metadata(snapshot)

    def test_comment_immediately_after_law_code(self):
        entries = {}
        list(law_metadata([b'law:X# heading.', b'lawp:lawTitle "A" .'], entries))
        self.assertEqual(entries, {'X': {'lawTitle': 'A'}})

    def test_law_comments_do_not_become_references_or_clauses(self):
        head = [f'caselaw:{k}000031\n caselawp:id "000031";' for k in 'DJT']
        rows = '\n'.join(head + ['law:X lawp:lawTitle "A#lawp:law" . # lawp:law law:Y',
                                 'law:X_1 a lawo:Clause ; lawp:law law:X . # note',
                                 'caselaw:D000031 caselawp:reflaw law:X_1 . # note'])
        entries = {}
        ids, refs, _, _ = read_rdf(law_metadata(rows.encode().splitlines(), entries), {31})
        self.assertEqual((ids, refs), ({31}, {(31, 'X_1'): 1}))
        self.assertEqual(entries, {'X': {'lawTitle': 'A#lawp:law'}})

    def test_identical_list_and_repeated_predicate_are_one_value(self):
        rows = [b'law:X lawp:lawTitle "A"@ja, "A" ; lawp:lawNum "1","1" .',
                b'law:X lawp:lawTitle "A" .']
        entries = {}
        list(law_metadata(rows, entries))
        self.assertEqual(entries, {'X': {'lawTitle': 'A', 'lawNum': '1'}})

    def test_all_values_must_agree_in_both_paths(self):
        import gzip
        from scripts.review_update import Snapshot
        from types import SimpleNamespace
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'input.ttl.gz'
            snapshot = SimpleNamespace(paths={'rdf': path}, selection={31})
            for prop in ('lawp:lawTitle', 'lawp:lawNum', 'rdfs:label'):
                with self.subTest(prop=prop):
                    line = f'law:X {prop} "A"@ja, "A", "B"@ja .'.encode()
                    error = 'X.*' + prop.split(':')[1] + '.*1.*A.*1.*B'
                    with self.assertRaisesRegex(ValueError, error):
                        list(law_metadata([line], {}))
                    path.write_bytes(gzip.compress(line))
                    with self.assertRaisesRegex(ValueError, error):
                        Snapshot.metadata(snapshot)

    def test_comment_cannot_end_unfinished_law(self):
        for last in ([], [b'law:Y lawp:lawTitle "B" .']):
            with self.subTest(last=last), self.assertRaisesRegex(ValueError, 'X.*1.*未完'):
                list(law_metadata([b'law:X lawp:lawNum "1";', b'# end.', *last], {}))

    def test_comments_do_not_add_values_or_hide_delimiters(self):
        rows = [b'law:X lawp:lawTitle "A#B, C; D."@ja ; # lawp:lawTitle "wrong" .',
                b' # rdfs:label "bad" .', b' lawp:lawNum "1" . # done']
        entries = {}
        list(law_metadata(rows, entries))
        self.assertEqual(entries, {'X': {'lawTitle': 'A#B, C; D.', 'lawNum': '1'}})

    def test_unrelated_literal_and_iri_do_not_supply_properties(self):
        rows = [b'law:X rdfs:seeAlso <http://example.org/#a> ;',
                b'lawp:historicalTitle "lawp:lawTitle"@ja ; rdfs:label "A" .']
        entries = {}
        list(law_metadata(rows, entries))
        self.assertEqual(entries, {'X': {'label': 'A'}})

    def test_incomplete_or_unsupported_value_is_never_partially_read(self):
        for value in [b'"A"@en .', b'"A"^^xsd:string .', b'"A" "B" .', b'"A", ;',
                      b'"A", invalid .', b'"A" ; garbage .', b'"A" . extra .',
                      b'"A\\"B" .', b'"A"@ja,', b'"A"@ja trailing .', b'"" .']:
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'X.*1'):
                list(law_metadata([b'law:X lawp:lawTitle ' + value], {}))
