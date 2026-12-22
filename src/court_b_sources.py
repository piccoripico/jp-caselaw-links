"""Read RDF and resolve one source per distinct document and reflaw pair."""
from collections import Counter
import re
from .corrections import text_hash
from .court_b_corrections import apply
from .law_identity import SUPPLEMENTARY_ARTICLE_LAWS, normalized, provider_identity
from .source_inputs import require


def source(document, raw, count, law_key):
    require(re.fullmatch('[0-9]{6}',document) and int(document)>0, 'Bad RDF document')
    require(type(count) is int and count>0, 'Bad occurrence count')
    parts = raw.split('_')
    require(len(parts) <= 4 and all(parts) and '\0' not in raw, 'Invalid clause code')
    case = str(int(document))
    source_id = text_hash(f'jcl-external-reference-v1\0{case}\0D{document}\0{raw}\0')
    article,paragraph,item = parts[1:] + [None]*(4-len(parts))
    namespace,key = law_key or (None,None)
    return dict(hanrei_id=case,document_id=document,provider_id=parts[0],
                source_id=source_id,source_sha256=text_hash(raw),
                raw=raw,rdf_count=count,article=article,paragraph=paragraph,item=item,
                baseline_namespace=namespace,baseline_ndl=key)


# Only these reviewed document/code pairs identify a supplementary provision.
SUPPLEMENTARY = {
    '54419': '65', '54588': '74', '68156': '74',
    '70786': '65', '71713': '65', '72124': '74',
}


def base_scope(row):
    article = row['article']
    rule = SUPPLEMENTARY_ARTICLE_LAWS.get((row['baseline_namespace'], row['baseline_ndl']))
    if not rule or not article or int(article.split('-')[0]) < rule['start_article']:
        return None
    if article == SUPPLEMENTARY.get(row['hanrei_id']):
        code = f"{rule['egov_law_id']}_{article}"
        if row['raw'] in (code, code + '_1'):
            return 'supplementary'
    return 'unconfirmed'


PROPERTY = b'http://ds.rois.ac.jp/caselaw/property/'
NAMES = rb'(case|casenumber|id|reflaw|reflawCore)'
FULL_PROPERTY = re.compile(rb'<' + re.escape(PROPERTY) + NAMES + rb'>')
TARGET = re.compile(rb'caselawp:' + NAMES + rb'(?![\w-])')
LITERAL = re.compile(rb'"(?:[^"\\]|\\.)*"|<[^>]*>|#.*')
CASE_LINK = re.compile(rb'caselawp:case\s+caselaw:(C[^\s;,]+)\s*;?\s*\.?')
NUMBER = re.compile(rb'caselawp:casenumber\s+caselaw:(C[^\s;,]+)\s*;')
SUBJECT = re.compile(rb'caselaw:([DJT])([0-9]{6})')
CASE_ID = re.compile(rb'caselawp:id\s+"([0-9]{6})"\s*;')
REFERENCE = re.compile(rb'caselaw:D([0-9]{6})\s+caselawp:reflaw(Core)?\s+law:([^\s,;]+)\s+\.')
CLAUSE = re.compile(rb'law:(\S+)\s+a\s+lawo:Clause\s*;\s+lawp:law\s+law:(\S+)\s+\.')


def structural_line(line):
    """Normalize property IRIs and shield literal text from predicate matching."""
    if PROPERTY in line:
        line = FULL_PROPERTY.sub(rb'caselawp:\1', line)
    if (b'"' in line or b'<' in line) and not re.match(rb'caselawp:id\s',line):
        return LITERAL.sub(lambda m: b'' if m[0].startswith(b'#') else b'""', line)
    return line.partition(b'#')[0]


def read_rdf(lines, cases):
    ids = {k: set() for k in (b'D', b'J', b'T')}
    refs = Counter()
    core = set()
    trials = {}
    numbers = {}
    trial = None
    parents = {}
    subject = None
    for line_no, line in enumerate(lines, 1):
        line = line.lstrip()
        if line.startswith(b'caselaw:'):
            subject = SUBJECT.fullmatch(line.partition(b'#')[0].strip())
            trial = int(subject[2]) if subject and subject[1] == b'T' else None
        if line.startswith(b'law:') and b'lawp:law' in line and re.search(rb'\blawp:law\b',line.split(b'"',1)[0]):
            match = CLAUSE.fullmatch(line.partition(b'#')[0].strip())
            require(match, f'B {line_no}行目 条項と親法令の構文が変更されています')
            code, law = (value.decode() for value in match.groups())
            require(parents.setdefault(code, law) == law, f'B {line_no}行目 親法令が不定 {code}')
            continue
        if PROPERTY not in line and not TARGET.search(line):
            continue
        line = structural_line(line).strip()
        if line.startswith((b'rdfs:subPropertyOf ', b'@prefix ')) or re.match(rb'caselawp:\w+\s+a\s+owl:',line):
            continue
        if line in (b'caselawp:case', b'caselawp:id') and trial is None and subject is None:
            continue  # Declaration of the property itself.
        predicates = TARGET.findall(line)
        if not predicates:
            continue
        require(len(predicates) == 1, f'B {line_no}行目 対象述語が複数あります')
        name = predicates[0]
        if name == b'id':
            if line.startswith(b'caselaw:O'):
                continue  # Separate opinions are outside the D/J/T document groups.
            key = CASE_ID.fullmatch(line)
            require(subject and key and key[1] == subject[2], f'B {line_no}行目 文書の識別子と caselawp:id が一致しません')
            group = ids[subject[1]]
            case = int(key[1])
            require(case not in group, f'B {line_no}行目 caselawp:id が重複しています {case:06d}')
            group.add(case)
            subject = None
        elif name == b'case':
            link = CASE_LINK.fullmatch(line)
            require(trial is not None and link, f'B {line_no}行目 事件対応が不明です')
            if trial in cases:
                trials.setdefault(trial,[]).append(link[1])
        elif name == b'casenumber':
            key = line.split(maxsplit=1)[0].removeprefix(b'caselaw:')
            relation = NUMBER.search(line)
            require(line.startswith(b'caselaw:C') and relation and
                    numbers.setdefault(key,relation[1]) == relation[1], f'B {line_no}行目 事件番号が不定です')
        else:
            match = REFERENCE.fullmatch(line)
            require(match, f'B {line_no}行目 {name.decode()} の参照構文が変更されています')
            case = int(match[1])
            if case in cases:
                pair = case, match[3].decode()
                if match[2]:
                    core.add(pair)
                else:
                    refs[pair] += 1
    require(ids[b'D'] and ids[b'D'] == ids[b'J'] == ids[b'T'], '判例の知識グラフのD・J・Tで caselawp:id の集合が一致しません')
    for case, code in refs:
        require(case in ids[b'D'], f'文書のないB出典 {case}')
        if '_' in code:
            require(parents.get(code) == code.split('_', 1)[0], f'条項の親法令不一致 {code}')
    require(core <= refs.keys(),'reflaw のない reflawCore があります')
    by_case = {case:list(dict.fromkeys(numbers[k].decode() for k in keys))
               for case,keys in trials.items()}
    return ids[b'D'], refs, core, by_case


LAW_SUBJECT = re.compile(rb'law:([^\s#]+)')
LAW_FIELDS = {b'lawp:lawTitle': 'lawTitle', b'lawp:lawNum': 'lawNum', b'rdfs:label': 'label'}
PREDICATE = re.compile(rb'(a|[\w-]+:[\w-]+)\s+')
LAW_VALUE = re.compile(rb'"([^"\\]+)"(?:@ja)?\s*(?P<end>[,;.])')
# Skip unrelated properties as whole values, including typed dates and fragment IRIs.
OTHER_VALUE = re.compile(rb'(?:"[^"\\]*"(?:@ja|\^\^(?:<[^>]+>|xsd:date))?|<[^>]+>|[^\s"<>#,;.]+)\s*(?P<end>[,;.])')


def read_law_line(text, code, line_no, entries, first_line):
    """Read complete properties in one line. Return whether the law ends here."""
    key = None
    end = b';'
    while text and not text.startswith(b'#'):
        if end != b',':
            prop = PREDICATE.match(text)
            if not prop or end == b'.':
                raise ValueError(f'B法令 {code} {line_no}行目の未対応の記述: {text.decode()}')
            key = LAW_FIELDS.get(prop[1])
            text = text[prop.end():]
        value = (LAW_VALUE if key else OTHER_VALUE).match(text)
        if not value:
            raise ValueError(f'B法令 {code} {line_no}行目 {key or "項目"} の未対応の値: {text.decode()}')
        if key:
            current = value[1].decode()
            fields = entries.setdefault(code, {})
            first = first_line.setdefault((code, key), line_no)
            if key in fields and fields[key] != current:
                raise ValueError(f'B法令 {code} {key} が競合しました。'
                                 f'{first}行目「{fields[key]}」、{line_no}行目「{current}」')
            fields[key] = current
        end = value['end']
        text = text[value.end():].lstrip()
    if end == b',':
        raise ValueError(f'B法令 {code} {line_no}行目 {key or "項目"} の値の列挙が未完了です')
    return end == b'.'


def law_metadata(lines, entries):
    first_line = {}
    subject = None
    for line_no, line in enumerate(lines, 1):
        stripped = line.lstrip()
        if subject and stripped.startswith((b'law:', b'caselaw:')):
            raise ValueError(f'B法令 {subject} {start}行目からの記述が未完了です（{line_no}行目に次の主語）')
        if stripped.startswith(b'law:'):
            match = LAW_SUBJECT.match(stripped)
            if not match:
                raise ValueError(f'B法令 {line_no}行目の法令コードがありません')
            subject = None if b'_' in match[1] else match[1].decode()
            start = line_no
            stripped = stripped[match.end():]
        if subject and read_law_line(stripped.strip(), subject, line_no, entries, first_line):
            subject = None
        yield line
    if subject:
        raise ValueError(f'B法令 {subject} {start}行目からの記述が未完了です（ファイル末尾）')


def provider_laws(refs, metadata_rows, catalogue, xml, early):
    result = {}
    for code in {raw.split('_')[0] for _,raw in refs}:
        row = metadata_rows.get(code,{})
        title = row.get('lawTitle',row.get('label',''))
        number = row.get('lawNum','')
        key, basis = provider_identity(catalogue,title,number,xml.get(code))
        namespace = 'NDL_LAW_INDEX'
        if not key and number and normalized(number)==normalized(code) and '第' in number:
            candidates = [k for k,(name,law,_) in early.items()
                          if title==name and normalized(law).startswith(normalized(number).split('年')[0]+'年')
                          and '第'+normalized(number).split('第')[-1] in normalized(law)]
            if len(candidates)==1:
                key = candidates[0]
                namespace = 'NDL_LAW_INDEX_EARLY_MEIJI'
        baseline = [namespace, key] if key else None
        result[code] = baseline, basis == 'conflict'
    return result


def resolved_sources(refs, laws, rules):
    pending = dict(rules)
    for (case,raw),count in sorted(refs.items()):
        baseline, conflict = laws.get(raw.split('_')[0], (None, False))
        row = source(str(case).zfill(6),raw,count,baseline)
        rule = pending.pop(row['source_id'],None)
        if baseline is None or conflict:
            require(rule is not None and 'law_key' in rule, f'Unresolved provider law: {case} / {raw}')
        law_key,address,limited = apply(row,rule)
        yield dict(row, law_key=law_key,address=address,limited=limited)
    require(not pending,'Unused Court B decisions')
