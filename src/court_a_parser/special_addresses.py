"""CP①-2: special *logical* locator grammar; never claims XML physical node existence.

The rules recognize exactly source-expressed category labels and explicit ordinals.
Tariff nomenclature codes, unlabeled terminal numbers, historically-qualified
compound references, and unconfirmed character-confusion labels remain unresolved.
No case-ID branching, no guesses of effective historical legal XML.
"""

from __future__ import annotations

from .syntax_guards import single_mention

import re

from .reference_field import parse_reference_field

from .address_runtime import validate

_LAW = r'(?P<law>[^0-9０-９（）・，,、\s]+?(?:法|令|規則))(?:（[^（）]+）)?'

SPECIES_RE = re.compile(
    _LAW + r'(?P<article>[1-9][0-9]*)条(?:(?P<paragraph>[1-9][0-9]*)項)?'
    r'(?P<kind>[1-9][0-9]*)種(?:(?P<class_label>[甲乙丙丁戊己庚辛壬癸])類)?'
    r'(?:(?P<item>[0-9]+)号)?$'
)

TABLE_CLASS_RE = re.compile(
    _LAW +
    r'別表(?:(?:第)(?P<table_number>[0-9]+))?第(?P<class_number>[0-9]+)類$'
)

ARTICLE_CLASS_RE = re.compile(
    _LAW + r'(?P<article>[0-9]+)条(?P<class_number>[0-9]+)類$'
)

def eligible(raw: str) -> dict | None:
    if not isinstance(raw, str):
        return None
    m = SPECIES_RE.fullmatch(raw)
    family = 'species' if m else None
    if m:
        d = m.groupdict()
        # A bare, unlabeled trailing decimal cannot be interpreted as a numbered Item.
        if d['class_label'] is None and d['item'] is None:
            return None
        p = [{'Article': {'Num': d['article']}}]
        if d['paragraph']:
            p.append({'Paragraph': {'Num': d['paragraph']}})
        p.append({'List': {'ListSentence': d['kind']+'種'}})
        if d['class_label']:
            p.append({'Sublist1': {'Sublist1Sentence': d['class_label']+'類'}})
        if d['item']:
            p.append({'Item': {'Num': str(int(d['item']))}})
    else:
        m = TABLE_CLASS_RE.fullmatch(raw)
        family = 'table_class' if m else None
        if m:
            d = m.groupdict()
            p = [{'AppdxTable': {'Num': str(int(d['table_number']))} if d['table_number'] else {}},
                 {'TableColumn': {'Text': '第'+d['class_number']+'類'}}]
        else:
            m = ARTICLE_CLASS_RE.fullmatch(raw)
            family = 'article_class' if m else None
            if not m:
                return None
            d = m.groupdict()
            p = [{'Article': {'Num':str(int(d['article']))}},
                 {'List': {'ListSentence':d['class_number']+'類'}}]
    # Ensure the existing reader recognizes one complete, unchanged source fragment.
    mentions = parse_reference_field(raw)
    if single_mention(raw, mentions) is None:
        return None
    parsed = mentions[0].parsed
    if mentions[0].parse_status != 'partial' or parsed is None:
        return None
    if parsed.get('law_designation_raw') != d['law']:
        return None
    # The parser already understands the top article/paragraph/table; never contradict it.
    prov = parsed.get('provision', {})
    if family == 'species':
        if prov.get('kind') != 'article' or prov.get('article') != d['article']:
            return None
        if d['paragraph'] and prov.get('paragraph') != d['paragraph']:
            return None
        if not d['paragraph'] and prov.get('paragraph'):
            return None
        if d['item'] and prov.get('item') != d['item']:
            return None
        if not d['item'] and prov.get('item'):
            return None
    elif family == 'article_class':
        if prov.get('kind') != 'article' or prov.get('article') != d['article']:
            return None
    else:
        if prov.get('kind') != 'table':
            return None
        # Old parser spuriously views 第35類 as an appendix table Num=35; it is a Class.
        # This is expected, but no numeral from that incorrect guess may be adopted.
        if d['table_number']:
            if prov.get('table') != d['table_number']:
                return None
        elif prov.get('table') != d['class_number']:
            return None
    result = {'path':p}
    validate(result)
    return result
