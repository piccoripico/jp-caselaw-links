"""Source-verbatim *syntactic* class labels following an explicit species.

Parses only the explicit Article -> species -> one-character category + 類 syntax.
The glyph is copied verbatim: NO 戌/戊 correction, no authoritative legal
category existence claim, no historical XML binding. Any disagreement is an
independent source/law_key question, for eventual evidence-based correction.
"""

from __future__ import annotations

from .syntax_guards import single_mention

import re

from .reference_field import parse_reference_field

from .address_runtime import validate

PATTERN=re.compile(r'^(?P<law>[^0-9０-９（）・，,、\s]+?(?:法|令|規則))(?:（[^（）]+）)?(?P<article>[1-9][0-9]*)条(?P<species>[1-9][0-9]*)種(?P<label>[\u3400-\u9fff])類$')

def eligible(raw):
    if not isinstance(raw,str):return None
    m=PATTERN.fullmatch(raw)
    if not m:return None
    citations=parse_reference_field(raw)
    row=single_mention(raw, citations)
    if row is None:return None
    if row.parse_status!='partial' or not row.parsed:return None
    p=row.parsed
    if p.get('law_designation_raw')!=m['law']:return None
    prov=p.get('provision') or {}
    if prov.get('kind')!='article' or prov.get('article')!=m['article']:return None
    if prov.get('unparsed_tail') != m['species']+'種'+m['label']+'類':return None
    if prov.get('item') or prov.get('paragraph') or prov.get('annotations_raw'):return None
    addr={'path':[{'Article':{'Num':m['article']}},{'List':{'ListSentence':m['species']+'種'}},
                  {'Sublist1':{'Sublist1Sentence':m['label']+'類'}}]}
    validate(addr)
    return addr
