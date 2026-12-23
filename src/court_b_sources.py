"""Read RDF and resolve one source per distinct document and reflaw pair."""
from collections import Counter, defaultdict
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
PROPERTY_STR = 'http://ds.rois.ac.jp/caselaw/property/'
NAMES = rb'(case|casenumber|id|reflaw|reflawCore)'
EXTRA_NAMES_STR = (
    'judge|separateOpinion|separateOpinionKind|opinionKind|author|concurredBy|'
    'overrules|overruledBy|overrulesCase|citedcaselaw|'
    '不服申立ての対象判例|不服申立ての判例'
)
EXTRA_NAMES = ('(' + EXTRA_NAMES_STR + ')').encode('utf-8')
ALL_PROPERTY = re.compile(rb'<' + re.escape(PROPERTY) + rb'(' + NAMES[1:-1] + rb'|' + EXTRA_NAMES[1:-1] + rb')>')
ALL_PROPERTY_STR = re.compile(r'<' + re.escape(PROPERTY_STR) + r'(' + EXTRA_NAMES_STR + r'|id)>')
TARGET = re.compile(rb'caselawp:' + NAMES + rb'(?![\w-])')
EXTRA_TARGET = re.compile(rb'caselawp:' + EXTRA_NAMES + rb'(?![\w\x80-\xff-])')
LITERAL = re.compile(rb'"(?:[^"\\]|\\.)*"|<[^>]*>|#.*')
CASE_LINK = re.compile(rb'caselawp:case\s+caselaw:(C[^\s;,]+)\s*;?\s*\.?')
NUMBER = re.compile(rb'caselawp:casenumber\s+caselaw:(C[^\s;,]+)\s*;')
SUBJECT = re.compile(rb'caselaw:([DJT])([0-9]{6})')
SUBJECT_START = re.compile(rb'caselaw:([DJT])([0-9]{6})(?=\s|$|#)')
OPINION_START = re.compile(rb'caselaw:O([0-9]{6})_([0-9]+)(?=\s)')
CASE_ID = re.compile(rb'caselawp:id\s+"([0-9]{6})"\s*;')
REFERENCE = re.compile(rb'caselaw:D([0-9]{6})\s+caselawp:reflaw(Core)?\s+law:([^\s,;]+)\s+\.')
CLAUSE = re.compile(rb'law:(\S+)\s+a\s+lawo:Clause\s*;\s+lawp:law\s+law:(\S+)\s+\.')

OPINION_DEF = re.compile(
    r'^caselaw:O([0-9]{6})_([0-9]+)\s+(?:rdf:type|a)\s+caselawo:SeparateOpinion\s*;\s*'
    r'caselawp:opinionKind\s+caselawo:([^\s;]+)\s*;\s*'
    r'caselawp:id\s+"([0-9]{6})"\s*;\s*'
    r'rdfs:label\s+"(?:[^"\\]|\\.)*"@ja\s*\.(?:\s*#.*)?$'
)
OPINION_PERSON = re.compile(
    r'^caselaw:O([0-9]{6})_([0-9]+)\s+caselawp:(author|concurredBy)\s+caselaw:([^\s;,.]+)\s*\.(?:\s*#.*)?$'
)
JUDGE_LINE = re.compile(
    r'^(?:caselaw:T([0-9]{6})\s+)?caselawp:judge\s+'
    r'\[\s*caselawp:role\s+caselawo:([^\s;\]]+)\s*;\s*caselawp:person\s+caselaw:([^\s;\]]+)\s*\]\s*([;.])(?:\s*#.*)?$'
)
SEPARATE_OPINION_LINK = re.compile(
    r'^(?:caselaw:J([0-9]{6})\s+)?caselawp:separateOpinion\s+caselaw:O([0-9]{6})_([0-9]+)\s*([;.])(?:\s*#.*)?$'
)
SEPARATE_OPINION_KIND = re.compile(
    r'^(?:caselaw:J([0-9]{6})\s+)?caselawp:separateOpinionKind\s+caselawo:([^\s;,.]+)\s*([;.])(?:\s*#.*)?$'
)
DOC_LIST_PRED = re.compile(
    r'^(?:caselaw:D([0-9]{6})\s+)?caselawp:(overrules|overruledBy|citedcaselaw)\s+'
    r'(caselaw:D[0-9]{6}(?:\s*,\s*caselaw:D[0-9]{6})*)\s*([;.])(?:\s*#.*)?$'
)
OVERRULES_CASE_LINE = re.compile(
    r'^(?:caselaw:D([0-9]{6})\s+)?caselawp:overrulesCase\s+'
    r'(caselaw:C[^\s;,.]+(?:\s*,\s*caselaw:C[^\s;,.]+)*)\s*([;.])(?:\s*#.*)?$'
)
APPEAL_LINE = re.compile(
    r'^(?:caselaw:T([0-9]{6})\s+)?caselawp:(不服申立ての対象判例|不服申立ての判例)\s+'
    r'(caselaw:T[0-9]{6}(?:\s*,\s*caselaw:T[0-9]{6})*)\s*([;.])(?:\s*#.*)?$'
)
DOC_ID_RE = re.compile(r'caselaw:[DT]([0-9]{6})')
CASE_ID_RE = re.compile(r'caselaw:(C[^\s;,.]+)')
ONTOLOGY_DECL = re.compile(rb'caselawp:[^\s;,.]+\s+(?:a|rdf:type)\s+owl:')
BARE_PREDICATE = re.compile(rb'caselawp:[^\s;,.]+')


def structural_line(line):
    """Normalize property IRIs and shield literal text from predicate matching."""
    if PROPERTY in line:
        line = ALL_PROPERTY.sub(rb'caselawp:\1', line)
    if (b'"' in line or b'<' in line) and not re.match(rb'caselawp:id\s',line):
        return LITERAL.sub(lambda m: b'' if m[0].startswith(b'#') else b'""', line)
    return line.partition(b'#')[0]


def _resolve_subject(explicit, block_subject, expected_kind, line_no, label):
    if explicit is not None:
        return int(explicit)
    require(block_subject is not None and block_subject[0] == expected_kind,
            f'B {line_no}行目 {label} の主語が不明です')
    return block_subject[1]


def _is_ontology_line(struct, block_subject):
    if struct.startswith((b'rdfs:subPropertyOf ', b'@prefix ', b'owl:inverseOf ')):
        return True
    if ONTOLOGY_DECL.match(struct):
        return True
    return block_subject is None and BARE_PREDICATE.fullmatch(struct) is not None


def _build_extras(doc_cases, trials, judges, j_opinions, j_opinion_kinds, opinions,
                  overrules, overruled_by, overrules_cases,
                  cited_cases, appeal_targets, appealed_by):
    for cid in sorted(doc_cases):
        for target in overrules[cid]:
            require(target != cid, f'判例変更の自己参照 {cid}')
            require(cid in overruled_by[target], f'判例変更の双方向不一致 {cid} -> {target}')
        for src in overruled_by[cid]:
            require(src != cid, f'判例変更の自己参照 {cid}')
            require(cid in overrules[src], f'判例変更の双方向不一致 {src} -> {cid}')
        for target in appeal_targets[cid]:
            require(target != cid, f'不服申立ての自己参照 {cid}')
            require(cid in appealed_by[target], f'不服申立ての双方向不一致 {cid} -> {target}')
        for src in appealed_by[cid]:
            require(src != cid, f'不服申立ての自己参照 {cid}')
            require(cid in appeal_targets[src], f'不服申立ての双方向不一致 {src} -> {cid}')

    cited_by = defaultdict(set)
    for cid in doc_cases:
        for target in cited_cases[cid]:
            cited_by[target].add(cid)

    extras = {}
    for cid in sorted(doc_cases):
        defined_indices = set(opinions[cid])
        require(defined_indices == j_opinions[cid], f'個別意見ノードの参照不一致 {cid}')
        op_list = []
        for idx in sorted(defined_indices):
            op = opinions[cid][idx]
            require(op['kind'] is not None and len(op['authors']) >= 1,
                    f'個別意見の必須項目欠落 {cid}_{idx}')
            op_list.append(op)
        require({op['kind'] for op in op_list} == j_opinion_kinds[cid],
                f'個別意見種別の不一致 {cid}')
        known_overruled_cases = set()
        for target in overrules[cid]:
            for case_uri in trials.get(target, ()):
                known_overruled_cases.add(case_uri.decode('utf-8'))
        other_cases = sorted(
            c[1:] if c.startswith('C') else c
            for c in overrules_cases[cid]
            if c not in known_overruled_cases
        )
        extras[cid] = {
            'judges': judges[cid],
            'separate_opinions': op_list,
            'overrules': [str(t) for t in sorted(overrules[cid])],
            'overruled_by': [str(s) for s in sorted(overruled_by[cid])],
            'overrules_other_cases': other_cases,
            'cited_cases': [str(t) for t in sorted(cited_cases[cid])],
            'cited_by': [str(s) for s in sorted(cited_by[cid])],
            'same_court_appeal_targets': [str(t) for t in sorted(appeal_targets[cid])],
            'same_court_appealed_by': [str(s) for s in sorted(appealed_by[cid])],
        }
    return extras


def read_rdf_all(lines, cases):
    """Single-pass fail-closed RDF reader returning core references and v2 metadata."""
    case_set = set(cases)
    ids = {k: set() for k in (b'D', b'J', b'T')}
    refs = Counter()
    core = set()
    trials = {}
    numbers = {}
    trial = None
    parents = {}
    subject = None
    block_subject = None

    judges = defaultdict(list)
    judges_seen = defaultdict(set)
    j_opinions = defaultdict(set)
    j_opinion_kinds = defaultdict(set)
    opinions = defaultdict(dict)
    overrules = defaultdict(set)
    overruled_by = defaultdict(set)
    overrules_cases = defaultdict(set)
    cited_cases = defaultdict(set)
    appeal_targets = defaultdict(set)
    appealed_by = defaultdict(set)

    for line_no, raw_line in enumerate(lines, 1):
        line = raw_line.lstrip()
        if not line or line.startswith(b'#'):
            continue

        if OPINION_START.match(line):
            block_subject = None
            text = ALL_PROPERTY_STR.sub(r'caselawp:\1', line.decode('utf-8').strip())
            m = OPINION_DEF.fullmatch(text)
            if m:
                cid, idx, kind, id_str = int(m[1]), int(m[2]), m[3], m[4]
                require(m[1] == id_str, f'B {line_no}行目 個別意見IDが不一致です')
                if cid in case_set:
                    op = opinions[cid].setdefault(idx, {'kind': None, 'authors': [], 'concurred_by': []})
                    require(op['kind'] is None or op['kind'] == kind,
                            f'B {line_no}行目 個別意見種別が競合しています {cid}_{idx}')
                    op['kind'] = kind
                continue
            m = OPINION_PERSON.fullmatch(text)
            require(m, f'B {line_no}行目 個別意見ノードの構文が変更されています')
            cid, idx, prop, person = int(m[1]), int(m[2]), m[3], m[4]
            if cid in case_set:
                op = opinions[cid].setdefault(idx, {'kind': None, 'authors': [], 'concurred_by': []})
                bucket = op['authors'] if prop == 'author' else op['concurred_by']
                if person not in bucket:
                    bucket.append(person)
            continue

        if line.startswith(b'caselaw:'):
            subject = SUBJECT.fullmatch(line.partition(b'#')[0].strip())
            trial = int(subject[2]) if subject and subject[1] == b'T' else None
            start_match = SUBJECT_START.match(line)
            block_subject = (start_match[1], int(start_match[2])) if start_match else None
        elif line.startswith(b'law:'):
            block_subject = None

        if line.startswith(b'law:') and b'lawp:law' in line and re.search(rb'\blawp:law\b',line.split(b'"',1)[0]):
            match = CLAUSE.fullmatch(line.partition(b'#')[0].strip())
            require(match, f'B {line_no}行目 条項と親法令の構文が変更されています')
            code, law = (value.decode() for value in match.groups())
            require(parents.setdefault(code, law) == law, f'B {line_no}行目 親法令が不定 {code}')
            continue

        struct = structural_line(line).strip()
        try:
            if not struct or _is_ontology_line(struct, block_subject):
                continue

            extra_preds = EXTRA_TARGET.findall(struct)
            core_preds = TARGET.findall(struct) if (PROPERTY in line or TARGET.search(struct)) else []
            require(not (extra_preds and core_preds),
                    f'B {line_no}行目 対象述語が混在しています')

            if extra_preds:
                require(len(extra_preds) == 1, f'B {line_no}行目 拡張述語が複数あります')
                ename = extra_preds[0]
                text = ALL_PROPERTY_STR.sub(r'caselawp:\1', line.decode('utf-8').strip())
                if ename == b'judge':
                    m = JUDGE_LINE.fullmatch(text)
                    require(m, f'B {line_no}行目 judge の構文が変更されています')
                    cid = _resolve_subject(m[1], block_subject, b'T', line_no, 'judge')
                    if cid in case_set:
                        pair = (m[2], m[3])
                        if pair not in judges_seen[cid]:
                            judges_seen[cid].add(pair)
                            judges[cid].append({'role': pair[0], 'name': pair[1]})
                elif ename == b'separateOpinion':
                    m = SEPARATE_OPINION_LINK.fullmatch(text)
                    require(m, f'B {line_no}行目 separateOpinion の構文が変更されています')
                    cid = _resolve_subject(m[1], block_subject, b'J', line_no, 'separateOpinion')
                    require(cid == int(m[2]), f'B {line_no}行目 separateOpinion の文書IDが不一致です')
                    if cid in case_set:
                        j_opinions[cid].add(int(m[3]))
                elif ename == b'separateOpinionKind':
                    m = SEPARATE_OPINION_KIND.fullmatch(text)
                    require(m, f'B {line_no}行目 separateOpinionKind の構文が変更されています')
                    cid = _resolve_subject(m[1], block_subject, b'J', line_no, 'separateOpinionKind')
                    if cid in case_set:
                        j_opinion_kinds[cid].add(m[2])
                elif ename in (b'overrules', b'overruledBy', b'citedcaselaw'):
                    m = DOC_LIST_PRED.fullmatch(text)
                    require(m, f'B {line_no}行目 {ename.decode()} の構文が変更されています')
                    cid = _resolve_subject(m[1], block_subject, b'D', line_no, ename.decode())
                    if cid in case_set:
                        targets = [int(d) for d in DOC_ID_RE.findall(m[3])]
                        if ename == b'overrules':
                            for t in targets:
                                if t in case_set:
                                    overrules[cid].add(t)
                        elif ename == b'overruledBy':
                            for t in targets:
                                if t in case_set:
                                    overruled_by[cid].add(t)
                        else:
                            for t in targets:
                                if t in case_set and t != cid:
                                    cited_cases[cid].add(t)
                elif ename == b'overrulesCase':
                    m = OVERRULES_CASE_LINE.fullmatch(text)
                    require(m, f'B {line_no}行目 overrulesCase の構文が変更されています')
                    cid = _resolve_subject(m[1], block_subject, b'D', line_no, 'overrulesCase')
                    if cid in case_set:
                        overrules_cases[cid].update(CASE_ID_RE.findall(m[2]))
                elif ename in ('不服申立ての対象判例'.encode('utf-8'), '不服申立ての判例'.encode('utf-8')):
                    m = APPEAL_LINE.fullmatch(text)
                    require(m, f'B {line_no}行目 {ename.decode()} の構文が変更されています')
                    cid = _resolve_subject(m[1], block_subject, b'T', line_no, ename.decode())
                    if cid in case_set:
                        targets = [int(t) for t in DOC_ID_RE.findall(m[3])]
                        bucket = appeal_targets if m[2] == '不服申立ての対象判例' else appealed_by
                        for t in targets:
                            if t in case_set:
                                bucket[cid].add(t)
                else:
                    raise ValueError(f'B {line_no}行目 想定外の場所に出現した述語 {ename.decode()}')
                continue

            if not core_preds:
                continue
            require(len(core_preds) == 1, f'B {line_no}行目 対象述語が複数あります')
            name = core_preds[0]
            if name == b'id':
                key = CASE_ID.fullmatch(struct)
                require(subject and key and key[1] == subject[2], f'B {line_no}行目 文書の識別子と caselawp:id が一致しません')
                group = ids[subject[1]]
                case = int(key[1])
                require(case not in group, f'B {line_no}行目 caselawp:id が重複しています {case:06d}')
                group.add(case)
                subject = None
            elif name == b'case':
                link = CASE_LINK.fullmatch(struct)
                require(trial is not None and link, f'B {line_no}行目 事件対応が不明です')
                if trial in case_set:
                    trials.setdefault(trial,[]).append(link[1])
            elif name == b'casenumber':
                key = struct.split(maxsplit=1)[0].removeprefix(b'caselaw:')
                relation = NUMBER.search(struct)
                require(struct.startswith(b'caselaw:C') and relation and
                        numbers.setdefault(key,relation[1]) == relation[1], f'B {line_no}行目 事件番号が不定です')
            else:
                match = REFERENCE.fullmatch(struct)
                require(match, f'B {line_no}行目 {name.decode()} の参照構文が変更されています')
                case = int(match[1])
                if case in case_set:
                    pair = case, match[3].decode()
                    if match[2]:
                        core.add(pair)
                    else:
                        refs[pair] += 1
        finally:
            if struct.endswith(b'.'):
                block_subject = None

    require(ids[b'D'] and ids[b'D'] == ids[b'J'] == ids[b'T'], '判例の知識グラフのD・J・Tで caselawp:id の集合が一致しません')
    for case, code in refs:
        require(case in ids[b'D'], f'文書のないB出典 {case}')
        if '_' in code:
            require(parents.get(code) == code.split('_', 1)[0], f'条項の親法令不一致 {code}')
    require(core <= refs.keys(),'reflaw のない reflawCore があります')
    by_case = {case:list(dict.fromkeys(numbers[k].decode() for k in keys))
               for case,keys in trials.items()}
    doc_cases = ids[b'D'] & case_set
    extras = _build_extras(
        doc_cases, trials, judges, j_opinions, j_opinion_kinds, opinions,
        overrules, overruled_by, overrules_cases,
        cited_cases, appeal_targets, appealed_by,
    )
    return ids[b'D'], refs, core, by_case, extras


def read_rdf(lines, cases):
    return read_rdf_all(lines, cases)[:4]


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
