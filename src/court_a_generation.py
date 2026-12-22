"""Build citations from the selected court field and approved exceptions."""
from collections import Counter, defaultdict
import re

from .court_a_locations import citation_ranges, locations as split_locations, refine
from .court_a_fields import validate
from .court_a_source_spans import law_designation_spans, ordered_qualifier, source_spans
from .corrections import boundaries, citation_key, replace_group, text_hash
from .court_a_parser.address_runtime import make_address
from .court_a_parser.compound import special_address
from .court_a_parser.layer2_qualifiers import parse_repeal, popular_name_qualifier
from .court_a_parser.layer3_partial import source_heading_note, source_scope_note
from .court_a_citations import ARTICLE, SEPARATOR, single_path, supplementary_address
from .court_a_parser.reference_field import ParseContext, Segment, parse_segment, segment_reference_text
from .source_inputs import require
from .law_identity import PARENTHETICAL_NUMBER, normalized, number_key, promulgated, title_key


DATE = r'(?:明治|大正|昭和|平成|令和)(?:元|\d+)年(?:\d+月(?:\d+日)?)?'
SERIAL = re.compile(fr'({DATE})([一-龥ぁ-んァ-ヶ]+?)(第?\d+号)')
ABBREVIATED = re.compile(fr'({DATE})?同([一-龥]*?)(第?\d+号)')


def expanded_designation(first, phrase):
    short = ABBREVIATED.search(phrase)
    if not short:
        return None
    date, suffix, number = short.groups()
    prefix, found, _ = normalized(first['citation_text']).partition(short[0])
    if not found:
        return None
    if suffix.startswith('県'):
        prefecture = re.match(r'.{2,3}?県', first['law_designation'])
        if prefecture and date:
            return date + prefecture[0] + suffix[1:] + number
    prior = SERIAL.findall(prefix)
    if prior:
        year, authority, _ = prior[-1]
        if authority.endswith(suffix):
            return (date or year) + authority + number


def complete_designations(rows):
    """Resolve abbreviated local instruments within one case, preserving the source fragments."""
    previous = designation = None
    for row in rows:
        first = row['layer_1_cited_law']
        qualifier = row['layer_2_version_qualifier'] or {}
        laws = qualifier.get('qualifying_laws', [])
        if len(laws) != 1 or laws[0]['law_key'] or 'law_designation' in laws[0]:
            previous = designation = None
            continue
        context = first['law_designation'].split('（')[0], qualifier.get('relation')
        phrase = normalized(qualifier.get('qualifier_text'))
        if phrase:
            value = expanded_designation(first, phrase)
            numbers = list(SERIAL.finditer(phrase))
            designation = value or (numbers[0][0] if len(numbers)==1 else None)
        else:
            value = designation if context == previous and not row['source_text']['qualifier'] else None
            designation = value
        if value:
            laws[0]['law_designation'] = value
        previous = context


def targets(provision):
    for field in ('paragraph', 'item'):
        many = field + 's'
        if len(provision.get(many, [])) > 1:
            for number in provision[many]:
                yield {**{k:v for k,v in provision.items() if k != many}, field:number}
            return
    yield provision


def spans(text):
    result = []
    context = ParseContext()
    for seg in segment_reference_text(text):
        m, context = parse_segment(seg, context)
        result.extend([seg.start, seg.end] for _ in targets(m.parsed['provision']))
    return result


_VERSION = re.compile(
    r'[（(](?P<number>.+?[号號])(?:'
    r'(?P<before>(?:によ[るり])?(?:改正以?|改定)前(?:のもの)?。?)|'
    r'(?P<after>(?:による)?改正以?後(?:のもの)?|によ[るり]改正(?:(?:追加)?されたもの|のもの))|'
    r'(?P<both>による改正前(?:のもの)?(?:、|及び|および|と)(?:改正)?後(?:のもの)?)'
    r')[）)]')


# The first number identifies the cited enactment, the second its amendment.
_NUMBER = r'(?:明治|大正|昭和|平成|令和)[0-9０-９]+年[一-龥]+[0-9０-９]+号'
_EDIT_NUMBER = r'(?:明治|大正|昭和|平成|令和|同)[0-9０-９]+年(?:[0-9０-９]+月(?:[0-9０-９]+日)?)?[一-龥]+[0-9０-９]+号'
_DESIGNATED_AMENDMENT = re.compile(
    rf'（(?P<base>{_NUMBER})[。、―−・]?'
    rf'(?:(?:で|にして、)(?=同))?(?P<phrase>(?:(?:ただし|但し)、?)?(?P<amendment>{_EDIT_NUMBER})'
    r'(?:(?P<before>による改[正定]前(?:のもの)?)|(?P<repeal>による廃止前のもの)|による改正後のもの|により改正(?:されたもの|のもの))。?)）')


_DATED_NUMBER = _NUMBER.replace('年', '年(?:[0-9０-９]+月[0-9０-９]+日)?')
_AFTER = re.compile(
    r'(?P<phrase>(?P<amendment>(?:明治|大正|昭和|平成|令和)[0-9０-９]+年法律第?[0-9０-９]+[号號])'
    r'に[よ依]る改正後の)(?P<title>[^（）]+)')
_PREFIX = re.compile(
    rf'(?P<phrase>(?P<amendment>{_DATED_NUMBER})(?P<before>による改正前の))'
    rf'(?P<title>[^（）]+)(?:（(?P<base>{_NUMBER})）)?')
_REVERSE_NUMBER = _NUMBER.replace('[0-9０-９]', '[0-9０-９〇一二三四五六七八九]')
_REVERSED = re.compile(
    rf'(?P<title>[^（）]+)（(?P<phrase>(?P<amendment>{_REVERSE_NUMBER})'
    rf'(?:(?P<before>による改正前)(?=の)|により改正された))の?(?P<base>{_REVERSE_NUMBER})）')


def designated_identity(catalogue, name, number, decision_date):
    law_key = catalogue.resolve(name, number, decision_date)
    if not law_key and name.startswith(('旧', '舊')):
        law_key = catalogue.resolve(name[1:], number, decision_date)
    return law_key


def designated_amendment(name, match, catalogue, decision_date):
    serial = normalized(match['amendment']).replace('號', '号')
    if serial.startswith('同'):
        if match['repeal']:
            return None
        serial = match['base'][:2] + serial[1:]
    month = re.search(r'年([0-9]+)月(?![0-9])', serial)
    lookup = serial[:month.start(1)] + serial[month.end():] if month else serial
    amendment = catalogue.by_number.get(number_key(lookup), ())
    if len(amendment) != 1 or not decision_date:
        return None
    edit, = amendment
    offset = len(name) if match.re is _DESIGNATED_AMENDMENT else 0
    if not offset:
        name = match['title']
    if match.re is _AFTER:
        version = {'relation': 'after_amendment', 'qualifier_text': match['phrase'],
                   'qualifier_span_in_fragment': list(match.span('phrase')),
                   'qualifying_laws': [{'qualifier_index': 0, 'law_key': ['NDL_LAW_INDEX', edit]}]}
        parent = catalogue.amendment_target(title_key(name), version, decision_date)
        return (name, parent, version) if parent else None
    number = match['base']
    if number:
        base = catalogue.by_number.get(number_key(number), ())
        law_key = designated_identity(catalogue, name, number, decision_date)
        if len(base) != 1 or not law_key or law_key[1] not in base:
            return None
        if match.re is not _PREFIX:
            name += '（' + number + '）'
    else:
        law_key = catalogue.resolve(name, decision_date=decision_date, qualified=True)
        if not law_key:
            return None
    law = law_key[1]
    first = promulgated(catalogue.laws[law][1])
    second = promulgated(catalogue.laws[edit][1])
    if not first or not second:
        return None
    if month:
        if second[5:7] != month[1].zfill(2):
            return None
    elif '月' in serial:
        try:
            if promulgated(serial) != second:
                return None
        except ValueError:
            return None
    # A year alone cannot establish order within the same year.
    if first[:4] == second[:4] and (len(first) == 4 or len(second) == 4):
        return None
    if first >= second or second > decision_date or second == decision_date[:4]:
        return None
    start, end = match.span('phrase')
    qualifier = {
        'qualifier_text': match['phrase'],
        'qualifier_span_in_fragment': [offset + start, offset + end],
        'qualifying_laws': [{'qualifier_index': 0, 'law_key': ['NDL_LAW_INDEX', edit]}],
        'relation': 'before_amendment' if match['before'] else 'after_amendment',
    }
    if match.re is _DESIGNATED_AMENDMENT and match['repeal']:
        qualifier.update(relation='repeal', reference_context='before_repeal')
    return name, law_key, qualifier


def version(raw, qualifier, catalogue):
    if not qualifier:
        return None
    start = raw.find(qualifier)
    repeal = parse_repeal(qualifier)
    match = _VERSION.fullmatch(qualifier)
    if start < 0 or not (match or repeal):
        return {'unresolved': qualifier}
    number = match['number'] if match else repeal['qualifier_law_number_raw']
    # Full dates in ordinary numbers already follow the catalogue's number key.
    number = normalized(number)
    date = re.search(r'(?<=年)[0-9]+月(?:[0-9]+日)?', number)
    if date and ('日' not in date[0] or number.endswith('號')):
        number = number[:date.start()] + number[date.end():]
    else:
        date = None
    laws = catalogue.by_number.get(number_key(number.replace('號', '号')), ())
    if len(laws) != 1:
        return {'unresolved': qualifier}
    law, = laws
    if date and '年' + date[0] not in normalized(catalogue.laws[law][1]):
        return {'unresolved': qualifier}
    result = {
        'qualifier_text': qualifier,
        'qualifier_span_in_fragment': [start, start + len(qualifier)],
        'qualifying_laws': [{'qualifier_index': 0, 'law_key': ['NDL_LAW_INDEX', law]}],
    }
    if repeal:
        result.update(relation='repeal', reference_context='before_repeal')
    elif match['both']:
        result.update(condition_operator='union', version_conditions=[
            {'qualifier_index': 0, 'relation': relation}
            for relation in ('before_amendment', 'after_amendment')])
    else:
        result['relation'] = 'before_amendment' if match['before'] else 'after_amendment'
    return result


# Other titles can end in a schedule entry or an instrument number.
BARE_ARTICLE = re.compile(r'(憲法|刑法|民法|刑訴法|民訴法|商法|舊刑訴法?)([1-9１-９][0-9０-９]*)')
INSTRUMENT = re.compile(r'同(政令|法|令|制)?(施行令|施行規則|施行法)')


def instrument_identity(match, number, parent_id, catalogue, decision_date):
    kind, suffix = match.groups()
    title = catalogue.laws[parent_id][0]
    stem = title.removesuffix(suffix)
    if stem.endswith(('施行令', '施行規則', '施行法')):
        return None
    ending = ('法', '法律') if kind == '法' else kind or ('法', '法律', '令', '制')
    if not stem.endswith(ending):
        return None
    label = stem + suffix
    keys = catalogue.by_name.get(normalized(label), set())
    if number:
        numbered = catalogue.by_number.get(number_key(number), set())
        if len(numbered) != 1:
            return None
        keys = keys & numbered
    if len(keys) != 1:
        return None
    key, = keys
    repeated = title == label
    if repeated != (key == parent_id):
        return None
    published = promulgated(catalogue.laws[key][1])
    if not published or published > decision_date or published == decision_date[:4]:
        return None
    if number and '日' in number:
        try:
            if published != promulgated(number):
                return None
        except ValueError:
            return None
    return ['NDL_LAW_INDEX', key]


def contextual_identity(raw, name, number, previous, gap, catalogue, decision_date):
    parent = previous['layer_1_cited_law']['law_key']
    if not isinstance(parent, list) or previous['layer_2_version_qualifier'] or not decision_date or not SEPARATOR.fullmatch(gap):
        return None
    if name == '同' and re.fullmatch(rf'同{ARTICLE}', normalized(raw).replace('條', '条')):
        path = single_path(previous['layer_3_provision'])
        return parent if path and 'Article' in path[0] else None
    match = INSTRUMENT.fullmatch(name)
    if match:
        return instrument_identity(match, number, parent[1], catalogue, decision_date)
    return None


def continuation_address(text, span, current, previous):
    """Carry a single parent across adjacent citations in the same scope."""
    if not previous or not single_path(current['layer_3_provision']) or set(current['layer_3_provision']) != {'path'}:
        return current
    _, (_, end), prior, effective = previous
    start, stop = span
    path = current['layer_3_provision']['path']
    parent = single_path(effective['layer_3_provision'])
    if (not path or not parent or not SEPARATOR.fullmatch(text[end:start]) or
            current['layer_1_cited_law'] != prior['layer_1_cited_law'] or current['layer_2_version_qualifier'] != prior['layer_2_version_qualifier']):
        return current
    raw = normalized(text[start:stop]).replace('號', '号')
    if 'Paragraph' in path[0]:
        if (len(parent) < 2 or not ('Article' in parent[0] or 'SupplProvision' in parent[0])
                or 'Paragraph' not in parent[1] or parent[1] == path[0]
                or (len(parent) > 2 and len(path) > 1)):
            return current
        result = parent[:1] + path
    elif 'Article' in parent[0] and re.fullmatch(r'第?[0-9]+号', raw):
        if (len(path) != 2 or path[0] != parent[0] or 'Item' not in path[1]
                or len(parent) != 3 or 'Paragraph' not in parent[1] or 'Item' not in parent[2]):
            return current
        result = parent[:2] + path[1:]
    elif 'Article' in parent[0] and 'Item' in path[0]:
        name = current['layer_1_cited_law']['law_designation']
        if not name or not re.fullmatch(re.escape(normalized(name)) + r'第?[0-9]+号[イ-ン]?', raw):
            return current
        article = parent[0]['Article']['Num']
        if article.isdecimal() and path[0]['Item'].get('Num') == str(int(article) + 1):
            return current
        if len(parent) == 1:
            separator = SEPARATOR.match(text, stop)
            if not separator or not re.match(re.escape(name) + r'第?[0-9０-９]+[号號]', text[separator.end():]):
                return current
            result = parent + path
        elif 'Item' in parent[-1] and parent[-1] != path[0]:
            result = parent[:-1] + path
        else:
            return current
    else:
        return current
    return {**current, 'layer_3_provision': {'path': result}}


PREFECTURE = (
    r'(?:北海道|東京都|大阪府|京都府|(?:青森|岩手|宮城|秋田|山形|福島|茨城|栃木|群馬|埼玉|千葉|神奈川|'
    r'新潟|富山|石川|福井|山梨|長野|岐阜|静岡|愛知|三重|滋賀|兵庫|奈良|和歌山|鳥取|島根|岡山|広島|'
    r'山口|徳島|香川|愛媛|高知|福岡|佐賀|長崎|熊本|大分|宮崎|鹿児島|沖縄)県)'
)
LOCAL_RULE = re.compile(
    r'([^()]+(?:条例|規則|細則|規程|学則))'
    r'\(((?:昭和|平成|令和)(?:元|[0-9]+)年(?:[0-9]+月[0-9]+日)?'
    rf'(?:{PREFECTURE}|[一-龥々ヶ]{{1,6}}[市区町村])'
    r'(?:公安委員会|教育委員会|人事委員会)?(?:条例|規則)第?[0-9]+号)\)'
)
PREFECTURAL_RULE = re.compile(PREFECTURE + r'[^()]+(?:条例|規則|細則)')
FOREIGN_LAWS = {'大韓民国民法', '中華民国民法', 'アメリカ合衆国特許法'}


def outside_index(name, catalogue):
    title = normalized(name)
    local = LOCAL_RULE.fullmatch(title)
    if local:
        title, number = local.groups()
        if catalogue.by_number.get(number_key(number)):
            return False
    elif title not in FOREIGN_LAWS and not PREFECTURAL_RULE.fullmatch(title):
        return False
    return not ('改正' in title or catalogue.by_name.get(title) or catalogue.title_variants.get(title_key(title)))


def _segments(case, text, ranges, catalogue, decision_date=None):
    digest = text_hash(text)
    context = ParseContext()
    ordinals = Counter()
    previous = None
    for a,b in ranges:
        raw = text[a:b]
        ordinals[a,b] += 1
        order = ordinals[a,b]
        if order == 1:
            m, context = parse_segment(Segment(a,b,raw), context)
            parsed = m.parsed
            parts = list(targets(parsed['provision']))
        key = citation_key(case,digest,a,b,order)
        name = parsed['law_designation_raw']
        if raw == name and raw.endswith('全文') and SEPARATOR.match(text, b):
            name = raw[:-2].rstrip()
        qualifier = parsed.get('version_qualifier_raw') or ''
        qualified = bool(qualifier) or '（' in raw or '(' in raw
        explicit = bool(name and raw.startswith(name) and re.match(r'第?[0-9０-９]+[条條編]', raw[len(name):]))
        law_key = catalogue.resolve(name, decision_date=decision_date, qualified=qualified,
                                     explicit_provision=explicit)
        clause = parts[order-1] if order <= len(parts) else None
        if clause is None:
            address = {'unresolved':'target'}
        elif clause['kind']=='none':
            address = None
        else:
            address = make_address(clause, 'EXACT')[0]
        if len(parts)==1 and order==1:
            address = special_address(raw,parsed) or address
        if isinstance(address, dict) and address.get('path') and address.get('annotations_raw'):
            address = source_scope_note(raw, address)
            address = source_heading_note(raw, name or '', address)
        note = popular_name_qualifier(raw,parsed,catalogue.alias_pairs)
        designation = re.fullmatch(r'[（(]((?:明治|大正|昭和|平成|令和)[^（）()]+号)[）)]',qualifier)
        attached = name and raw.startswith(name + qualifier)
        if designation and attached:
            law_key = designated_identity(catalogue, name, designation[1], decision_date)
            name += qualifier
            layer2 = None
        elif note and not note.get('relation'):
            layer2 = dict(note,qualifying_laws=[])
        else:
            phrase = note['qualifier_text'] if note else parsed.get('version_qualifier_raw')
            layer2 = version(raw,phrase,catalogue)
            if layer2 and name and raw.startswith(name + phrase):
                law_key = catalogue.amendment_target(name, layer2, decision_date) or law_key
        # A registered title after a serial is not an amending enactment.
        if (attached and law_key and qualifier.startswith('（') and qualifier.endswith('）')
                and layer2 == {'unresolved': qualifier}
                and (raw == name + qualifier or single_path(address))):
            serial = normalized(name).replace('號', '号')
            if (PARENTHETICAL_NUMBER.fullmatch(serial)
                    and catalogue.numbered_identity(serial, normalized(qualifier[1:-1]),
                                                     decision_date, qualified=True) == law_key):
                layer2 = None if raw == name + qualifier else {
                    'qualifier_text': qualifier, 'qualifying_laws': []}
        if not law_key and previous and not layer2 and raw.startswith('同') and name and raw.startswith(name):
            law_key = contextual_identity(raw, parsed['law_designation_raw'], designation[1] if designation else None,
                                           previous[3], text[previous[1][1]:a], catalogue, decision_date)
        if decision_date and not law_key and address is None and raw == name:
            bare = BARE_ARTICLE.fullmatch(raw)
            if bare and (resolved := catalogue.resolve(bare[1], decision_date=decision_date)):
                name, law_key = bare[1], resolved
                address = {'path': [{'Article': {'Num': normalized(bare[2])}}]}
        if (single_path(address) and layer2 and layer2.get('qualifying_laws')
                and (note_text := layer2.get('qualifier_text')) and raw.endswith(note_text)
                and address.get('annotations_raw') == [note_text]):
            address = {k: v for k, v in address.items() if k != 'annotations_raw'}
        baseline = {'layer_1_cited_law':{'law_designation':name,'law_key':law_key or
                            {'unresolved':sorted(catalogue.by_name.get(normalized(name),()))}},
                    'layer_2_version_qualifier':layer2,'layer_3_provision':address}
        if (baseline['layer_1_cited_law']['law_key'] == {'unresolved': []} and not layer2
                and name and raw.startswith(name) and single_path(address)
                and address.keys() <= {'path', 'sentence_parts'}
                and 'Article' in address['path'][0] and outside_index(name, catalogue)):
            baseline['layer_1_cited_law']['law_key'] = None
        result = supplementary_address(text,raw,[a,b],baseline,previous)
        result = continuation_address(text, (a, b), result, previous)
        previous = (raw,[a,b],baseline,result)
        # Infer continuation addresses in the original scope before splitting the two numbers.
        pair = _DESIGNATED_AMENDMENT.fullmatch(qualifier) if attached else None
        if attached and not layer2 and not law_key and ((single_path(address) and 'Article' in address['path'][0])
                or (_REVERSED.fullmatch(name) and split_locations(raw, name, None))):
            pair = _PREFIX.fullmatch(name) or _REVERSED.fullmatch(name) or _AFTER.fullmatch(name)
        if pair:
            split = designated_amendment(name, pair, catalogue, decision_date)
            if split:
                title, law, amendment = split
                result = {'layer_1_cited_law': {'law_designation': title, 'law_key': law},
                          'layer_2_version_qualifier': amendment, 'layer_3_provision': result['layer_3_provision']}
        # A heading between repeated citations belongs to the original wording.
        address = result['layer_3_provision'] or {}
        if (text[b:].startswith('・'+(name or '')) and address.get('path')
                and [n['reason'] for n in address.get('unstructured',[])] == ['SUPPLEMENTARY_TEXT']):
            result = dict(result, layer_3_provision={k:v for k,v in address.items() if k!='unstructured'})
        yield key, raw, result


def candidates(case, text, ranges, catalogue, decision_date=None):
    """Process each interval once, retaining the original target order."""
    from itertools import groupby
    segments = _segments(case, text, ranges, catalogue, decision_date)
    for (a,b), group in groupby(ranges):
        parsed = [next(segments) for _ in group]
        key, raw, first = parsed[0]
        values = refine(raw, [row for _,_,row in parsed], catalogue)
        yield key, raw, values


def ordered_keys(value):
    if isinstance(value, dict):
        return {key: ordered_keys(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [ordered_keys(part) for part in value]
    return value


def field_positions(start, end, ranges):
    result = []
    previous = 0
    for left, right in ranges:
        require(previous <= left < right <= end-start, 'Invalid citation source position')
        result.append([start+left, start+right])
        previous = right
    return result


def references(case, field, catalogue, decision=None, *, decision_date=None, history=None, positions=None):
    text = field or ''
    rules = decision or {}
    require(not rules or rules['field_sha256']==text_hash(text), 'Court field changed')
    pending = defaultdict(list)
    for row in rules.get('references',[]):
        pending[row['citation_key']].append(row)
    ranges = boundaries(text, spans(text), rules.get('boundaries',[]),history)
    ranges = citation_ranges(text, ranges, catalogue)
    output = []
    groups = candidates(case, text, ranges, catalogue, decision_date)
    counts = Counter(map(tuple, ranges))
    distinct = list(counts)
    repeats = {k for k,v in counts.items() if v>1}
    for (start,end), (key, raw, before) in zip(distinct, groups, strict=True):
        matches = sorted(pending.pop(key, []),key=lambda r:r['reference_index'])
        values = replace_group(before, matches, raw, text)
        if matches and history is not None:
            reasons = [r['correction_reason'] for r in matches]
            history.append(dict(citation_key=key,before=before,after=values,reasons=reasons))
        for index, ref in enumerate(values):
            require(not isinstance(ref['layer_1_cited_law']['law_key'],dict) and
                    'unresolved' not in (ref['layer_2_version_qualifier'] or {}) and
                    'unresolved' not in (ref['layer_3_provision'] or {}), f'Unresolved reference {case} / {key}')
            try:
                validate(ref)
                qualifier = ordered_qualifier(raw,ref['layer_2_version_qualifier'],catalogue)
            except ValueError as error:
                raise ValueError(f'{case} / {key} / {index}: {error}') from error
            first = ref['layer_1_cited_law']
            phrase = (ref['layer_2_version_qualifier'] or {}).get('qualifier_text')
            pieces = split_locations(raw, first['law_designation'], phrase) if len(values)>1 else []
            repeated = (start,end) in repeats
            modifiers, provisions = source_spans(
                raw, ref['layer_1_cited_law']['law_designation'], ref['layer_2_version_qualifier'],
                ref['layer_3_provision'], ordinal=index+1 if repeated else None,
                split_index=index if len(values) > 1 and not repeated else None)
            if len(pieces) == len(values):
                provisions = [pieces[index][:2]]
            elif len(values) == 2 and len(provisions) == 1:
                paths = [(v['layer_3_provision'] or {}).get('path', []) for v in values]
                if all(paths) and 'Article' in paths[0][0] and 'AppdxTable' in paths[1][0]:
                    left, right = provisions[0]
                    table = raw.find('別表', left, right)
                    if left < table:
                        provisions = [(left, table) if index == 0 else (table, right)]
            names = law_designation_spans(raw, ref['layer_1_cited_law']['law_designation'], modifiers, provisions)
            parts_by_layer = dict(law_designation=names, qualifier=modifiers, provision=provisions)
            if matches:
                parts_by_layer.update(matches[index].get('source_spans',{}))
            locations = {name:field_positions(start,end,parts) for name,parts in parts_by_layer.items()}
            source = {name:[text[i:j] for i,j in parts] for name,parts in locations.items()}
            if positions is not None:
                positions.append(dict(hanrei_id=case, citation_key=key, reference_index=index,
                                      citation_span=[start, end],
                                      law_designation_spans=locations['law_designation'],
                                      qualifier_spans=locations['qualifier'],
                                      provision_spans=locations['provision']))
            output.append({'citation_key':key,'reference_index':index,**ref,
                           'layer_1_cited_law':dict(citation_text=raw, **ordered_keys(ref['layer_1_cited_law'])),
                           'source_text':source,
                           'layer_2_version_qualifier':ordered_keys(qualifier),
                           'layer_3_provision':ordered_keys(ref['layer_3_provision'])})
    require(not pending, 'Unused reference decision')
    return output
