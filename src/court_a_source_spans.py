"""Locate the original wording within an already delimited court citation."""
import re

from .court_a_fields import qualifiers
from .law_identity import normalized, promulgated
from .source_inputs import require

from .court_a_parser.reference_field import _find_parse_provision_start


def _qualifiers(text, law, qualifier, split_index):
    if not qualifier:
        return []
    literal = qualifier.get('qualifier_text') or ''
    amendments = list(re.finditer(r'（[^（）]*改正[^（）]*）', text))
    if literal:
        literal = literal.replace('） （', '）（') if literal not in text else literal
        if text.count(literal) != 1:
            return []
        a = text.index(literal)
        b = a + len(literal)
        if a and text[a-1] in '（(' and text[b:b+3] in ('もの）', 'もの)'):
            a, b = a-1, b+3
        ranges = [(a,b)]
        if qualifier.get('condition_operator') == 'intersection':
            ranges[:0] = [m.span() for m in amendments if m.end() <= a]
            lead = re.match(r'[^（）]+改正前の', text)
            if lead and text[lead.end():].startswith(law):
                ranges.insert(0, lead.span())
        return ranges

    # Some conditions carry only a date or a law key.
    if split_index == 0 and amendments:
        return [m.span() for m in amendments]
    for pattern in (r'(?:昭和|平成|大正|明治|令和)\d+年\d+月\d+日廃止前のもの', r'(?:昭和|平成|大正|明治|令和)\d+年\d+月\d+日以前においては',
                    r'(?:昭和|平成|大正|明治|令和)[^（）]*?改正前(?=の(?:昭和|平成|大正|明治|令和)\d+年)'):
        matches = [m.span() for m in re.finditer(pattern, text)]
        if matches:
            return matches
    if law and 'の'+law in text:
        end = text.index('の'+law)
        if text[:end].endswith(('改正前','改正後')):
            return [(0,end)]
    return [m.span() for m in amendments]


def _parts(text, parts):
    ranges = []
    for part in parts:
        end = part['end']
        value = text[part['start']:end].lstrip(' ・、，　').removeprefix(part.get('law','')).lstrip(' ・、，　')
        value = re.sub(r'^[（(](?:昭和|平成|明治|大正|令和)[^（）)]+[）)](?=.)','',value)
        ranges.append((end-len(value),end))
    if all(not text[j:k].strip(' 、,・，　') for (_,j),(k,_) in zip(ranges,ranges[1:])):
        return [(ranges[0][0],ranges[-1][1])]
    return ranges


def _provisions(text, law, provision, modifiers, ordinal, split_index):
    if provision is None:
        # A year and issuing authority alone can introduce a misprinted serial number.
        designation = re.fullmatch(r'(?:昭和|平成|大正|明治|令和)\d+年[^0-9]*(?:令|規則|告示|法律)', law)
        if law and not designation and text.startswith(law) and re.fullmatch(r'\d+[条條](?:\d+項)?',text[len(law):]):
            return [(len(law),len(text))]
        return []
    if provision.get('parts'):
        return _parts(text, provision['parts'])
    if any(x['reason']=='AMBIGUOUS_LOCATOR' for x in provision.get('unstructured',[])) and text.count('（')!=text.count('）'):
        return []
    if split_index is not None:
        articles = list(re.finditer(r'第?\d+[条條](?:の\d+)?(?:第?\d+項)?(?:第?\d+号)?',text))
        if len(articles)==2 and split_index < 2:
            return [articles[split_index].span()]

        if modifiers and '（' in text and text.endswith('）') and '以前においては' in text:
            if split_index:
                return [(modifiers[-1][1],len(text)-1)]
            return [(modifiers[-1][1],text.rindex('（'))]

    # A qualifier between a heading and its number divides the locator.
    heading = re.search(r'(附則|別表)（[^（）]*改正[^（）]*）(?=\d)',text)
    if heading:
        return [heading.span(1),(heading.end(),len(text))]
    if len(modifiers)>1 and law and text.count(law)==len(modifiers):
        clauses = list(re.finditer(re.escape(law)+r'（[^（）]*）([^，]+)',text))
        if len(clauses)==len(modifiers):
            return [m.span(1) for m in clauses]

    a = len(law) if law and text.startswith(law) else _find_parse_provision_start(text) or 0
    b = len(text)
    for left,right in modifiers:
        if right == b:
            b = left
        elif right < b and text[right:].strip() and right >= a:
            a = right
            if text[a] in '）)':
                a += 1
    if re.match(r'の(?:昭和|平成|大正|明治|令和)[^（）]+号。?）', text[a:b]):
        a = text.index('）',a)+1
    suffix = text[a:b]
    title = re.match(r'(?:の一部を改正する法律)?[（(][^（）)]*(?:号|號|法|規程|令|条例|日)[）)](?=.)',suffix)
    if title:
        a += title.end()
    note = re.search(r'（[^（）]*(?:による改正前(?:のもの)?|省令\d+号)）$',text[a:b])
    if note and note.start():
        b = a+note.start()
    if re.match(r'^\d+[号號][^\d]+|^別冊|^.*（[^（）]+号\d+条）$', text[a:b]):
        tail = re.search(r'((?:附則)?\d+[条項])）?$',text[a:b])
        if tail:
            return [(a+tail.start(1),a+tail.end(1))]
    value = text[a:b].strip().strip('，,').removeprefix('ないし').strip().rstrip('。「')
    value = re.sub(r'^の(?=\d+$)|　同法$', '',value)
    if '「' not in value:
        value = value.rstrip('」')
    if not value:
        return []
    offset = text.rindex(value,a,b)
    if ordinal:
        match = re.fullmatch(r'(.+?[項号號])・?(第?\d+[項号號])',value)
        if not match or ordinal > 2:
            return []
        return [(offset+match.start(ordinal),offset+match.end(ordinal))]
    return [(offset,offset+len(value))]


def source_spans(text, law, qualifier, provision, *, ordinal=None, split_index=None):
    law = law or ''
    modifiers = _qualifiers(text,law,qualifier,split_index)
    return modifiers, _provisions(text,law,provision,modifiers,ordinal,split_index)


def law_designation_spans(text, law, modifiers, provisions):
    """Locate only wording present in this citation, never a name inherited from another."""
    if not law:
        return []
    matches = [m.span() for m in re.finditer(re.escape(law), text)]
    if len(matches) == 1:
        # A compound citation may repeat the title in abbreviated form between articles.
        for (_,end),(start,_) in zip(provisions,provisions[1:]):
            gap = text[end:start]
            alias = re.fullmatch(r'\s+([^\s、（）]+(?:法|令|規則))', gap)
            if alias and matches[-1][1] <= end:
                matches.append((end+alias.start(1),start))
        return matches
    if matches:
        outside = [(i,j) for i,j in matches if not any(i < b and a < j for a,b in modifiers)]
        if len(provisions) > 1 or len(outside) == 1:
            return outside
        if provisions and len(outside) == 2:
            return [span for span in outside if span[1] <= provisions[0][0]][-1:]
        return []

    # A designation in the parsed name can differ from what the court printed.
    occupied = sorted(modifiers + provisions)
    start = 0
    for a,b in occupied:
        if a > start:
            break
        start = max(start,b)
    if start == len(text):
        return []
    stem = law.partition('（')[0]
    if stem and stem in text:
        i = text.index(stem)
        return [(i,i+len(stem))]
    if text.startswith('同法'):
        return [(0,2)]
    end = min((a for a,b in occupied if a > start), default=len(text))
    prefix = re.split('[（(]',text[start:end],maxsplit=1)[0].strip()
    if not prefix or re.fullmatch(r'(?:昭和)?\d+・\d+・\d+附',prefix):
        return []
    i = text.index(prefix,start)
    return [(i,i+len(prefix))]


def ordered_qualifier(text, qualifier, catalogue):
    """Apply source order after corrections, preserving the link from each condition to its law."""
    if not qualifier:
        return qualifier
    raw = qualifier.get('qualifier_text','')
    date_match = re.fullmatch(r'（((?:明治|大正|昭和|平成|令和)(?:元|\d+)年\d+月\d+日)施行）',raw)
    if date_match and raw in text:
        result = dict(qualifier,effective_date=promulgated(date_match[1]))
        qualifiers(result, stored=False)
        return result
    laws = qualifier['qualifying_laws']
    if len(laws) < 2 or 'version_conditions' not in qualifier:
        return qualifier

    rules = qualifier['version_conditions']
    require(sorted(r['qualifier_index'] for r in rules)==list(range(len(laws))),
            'Ambiguous modifier conditions')
    by_index = {r['qualifier_index']:r for r in rules}
    require(all(row['law_key'] is not None for row in laws), 'Cannot order unidentified qualifying laws')
    keys = [row['law_key'][1] for row in laws]
    if len(set(keys)) == 1:
        order = [r['qualifier_index'] for r in rules]
    else:
        # A shared designation at the end of a series follows the locally cited one.
        numbers = [re.search(r'(\d+)[号號]',normalized(catalogue.laws[k][1])) for k in keys]
        require(all(numbers) and len({n[1] for n in numbers})==len(keys),'Ambiguous modifier number')
        source = normalized(text)
        offsets = []
        for number in numbers:
            hits = list(re.finditer(r'(?<!\d)'+number[1]+'[号號]',source))
            require(len(hits) <= 1,'Repeated modifier number')
            offsets.append(hits[0].start() if hits else len(source))
        require(len(set(offsets))==len(keys),'Unclear modifier order')
        order = sorted(range(len(laws)),key=offsets.__getitem__)
    return dict(qualifier,
                qualifying_laws=[dict(laws[i],qualifier_index=j) for j,i in enumerate(order)],
                version_conditions=[dict(by_index[i],qualifier_index=j) for j,i in enumerate(order)])
