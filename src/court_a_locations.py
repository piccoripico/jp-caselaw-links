"""Map one cited enactment to its ordered, independent locations."""
import re
from .law_identity import SUPPLEMENTARY_ARTICLE_LAWS, decimal, number_key

# A title may itself enumerate articles. Require the full title and a unique serial.
_ORDER = re.compile(r'(.+省令)（(昭和\d+年大蔵省令第?\d+号)）')
_REPEAT = re.compile(r'(?P<title>[一-龥]+)(?:第?\d+[条條](?:第?\d+項)?(?:（[^）]+）)?|\d+)'
                     r'(?P<sep>[・，]?)(?P=title)(?=第?\d+[条條])')


def order_identity(raw, catalogue):
    found = _ORDER.fullmatch(raw)
    if not found:
        return None
    ids = catalogue.by_number.get(number_key(found[2]), ())
    if len(ids) == 1:
        key, = ids
        name = re.sub(r'[一二三四五六七八九十百千]+(?=条)', decimal, catalogue.laws[key][0])
        if re.sub('[第、，]', '', name) == re.sub('[第、，]', '', found[1]):
            return ['NDL_LAW_INDEX', key]


def citation_ranges(text, ranges, catalogue):
    result = []
    for a, b in ranges:
        if result and text[result[-1][1]:a] == '、' and text[a:b].endswith('号）'):
            if order_identity(text[result[-1][0]:b], catalogue):
                result[-1] = [result[-1][0], b]
                continue
        match = _REPEAT.match(text[a:b])
        if match:
            result.append([a, a + match.start('sep')])
            a += match.end('sep')
        result.append([a, b])
    return result


_TOKEN = re.compile(r'第?(\d+)([条條項号號])(?:[のノ](\d+))?(本文|後段)?')
_LEVEL = {'条':0, '條':0, '項':1, '号':2, '號':2}
_NAMES = ('Article','Paragraph','Item')


def enumeration(body):
    """Close the previous location when a sibling or higher level starts."""
    path = {}
    rows = []
    start = end = 0
    notes = []
    for m in _TOKEN.finditer(body):
        if body[end:m.start()] not in ('','・'):
            return []
        level = _LEVEL[m[2]]
        if not path and level:
            return []
        if path and level <= max(path):
            rows.append((start, end, location(path, notes)))
            start = m.start()
            path = {k:v for k,v in path.items() if k < level}
            notes = []
        path[level] = m[1] + ('_'+m[3] if m[3] else '')
        if m[4]:
            notes.append(dict(raw=m[4], after_path_index=len(path)-1,
                              sentence_part_type='main' if m[4]=='本文' else 'second'))
        end = m.end()
    if not path or end != len(body):
        return []
    return rows + [(start, end, location(path, notes))]


def location(path, notes):
    result = {'path': [{_NAMES[i]: {'Num': n}} for i,n in path.items()]}
    if notes:
        result['sentence_parts'] = notes
    return result


def locations(raw, name, qualifier):
    """Return offsets within the citation along with each structured address."""
    if name and not raw.startswith(name) and qualifier and qualifier+'の' in raw:
        name = name.replace('（','（'+qualifier+'の',1)
    if not name or not raw.startswith(name):
        return []
    a, b = len(name), len(raw)
    if qualifier:
        if raw.startswith(qualifier, a):
            a += len(qualifier)
        elif raw.endswith(qualifier):
            b -= len(qualifier)
    while a < b and raw[a].isspace():
        a += 1
    body = raw[a:b]
    paren = re.fullmatch(r'(.+?)（(\d+条(?:\d+項)?)）',body)
    if paren:
        main, extra = map(enumeration, paren.groups())
        if len(main) == len(extra) == 1:
            cut = a + paren.end(1)
            return [(a,cut,main[0][2]),(cut,b,extra[0][2])]
    if body.startswith('前文') and name in ('憲法','日本国憲法'):
        rest = enumeration(body[2:])
        if len(rest)==1:
            return [(a,a+2,{'path':[{'Preamble':{}}]}),(a+2,b,rest[0][2])]
    parts = enumeration(body)
    if len(parts)>1:
        return [(a+s,a+e,p) for s,e,p in parts]
    return []


# Only these amendment contexts establish a branch and rule out a paragraph.
_BRANCH = {
    ('0000043692','0000052261','after_amendment'): ('128','3','2'),
    ('0000052161','0000060719','before_amendment'): ('117','2','1'),
}


def refine(raw, values, catalogue):
    return [_classify_provision(row) for row in _split_locations(raw, values, catalogue)]


def _classify_provision(row):
    law_key = row['layer_1_cited_law']['law_key']
    rule = SUPPLEMENTARY_ARTICLE_LAWS.get(tuple(law_key)) if isinstance(law_key, list) else None
    if rule:
        provision = row['layer_3_provision'] or {}
        path = provision.get('path', [])
        if path and path[0].get('Article', {}).get('Num') in rule['confirmed_articles']:
            return dict(row, layer_3_provision=dict(provision, path=[{'SupplProvision': {}}] + path))
    return row


def _split_locations(raw, values, catalogue):
    ref = values[0]
    law = ref['layer_1_cited_law']
    key = law['law_key']
    name = law['law_designation']
    q = ref['layer_2_version_qualifier'] or {}
    p = ref['layer_3_provision'] or {}
    if raw.endswith('号）') and (order := order_identity(raw, catalogue)):
        return [dict(layer_1_cited_law=dict(law_designation=raw,law_key=order),
                     layer_2_version_qualifier=None, layer_3_provision=None)]
    if not name:
        return values
    parts = locations(raw, name, q.get('qualifier_text'))
    # An unresolved amendment prefix is not a law designation.
    qualified_name = isinstance(key, dict) and '改正' in name
    if parts and not qualified_name and (len(values)>1 or p.get('unresolved') or p.get('parts') or
                                         p.get('unstructured') or len(p.get('path',[]))>1):
        return [dict(ref,layer_3_provision=address) for _,_,address in parts]
    if 'parts' in p and len(p['parts'])==2 and 'AppdxTable' in (p['parts'][1].get('path') or [{}])[0]:
        return [dict(ref,layer_3_provision={k:v for k,v in part.items() if k not in ('law','raw','start','end')})
                for part in p['parts']]
    if len(values)!=1:
        return values
    path = p.get('path',[])
    if q.get('qualifying_laws') and isinstance(key,list):
        amendment = q['qualifying_laws'][0]['law_key']
        branch = _BRANCH.get((key[1],amendment[1],q.get('relation'))) if amendment else None
        if branch and raw.endswith('{}条{}第{}号'.format(*branch)):
            p = location({0:branch[0]+'_'+branch[1],2:branch[2]},[])
    if p.get('heading') and path and 'Section' in path[-1]:
        tail = re.search(r'\d+節([^（）\d]+)(?:（\d+条以下）)?$',raw)
        if tail:
            p = dict(p,heading=tail[1].strip())
    if p:
        return [dict(ref,layer_3_provision=p)]
    return values
