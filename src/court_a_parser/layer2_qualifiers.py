"""Source-preserving, law_key-neutral Layer 2 qualifiers for citation parser.
No chronology inference; no SQL mutation; does not select an NDL law id.
"""

from __future__ import annotations

import re


_LAWNUM = r'(?P<lawnum>(?:明治|大正|昭和|平成|令和)[0-9０-９一二三四五六七八九十百元]+年?(?:法律|法)[第]?[0-9０-９一二三四五六七八九十百]+号?)'

_REPEAL = re.compile(r'^（' + _LAWNUM + r'(?P<form>により廃止|による廃止前のもの)）$')


_POPULAR_NAME = re.compile(
    r'(?P<note>（(?P<name>[^（）]+)）)'
    r'(?P<amendment>（' + _LAWNUM + r'による改正(?P<direction>前|後)のもの）)?'
)


def popular_name_qualifier(raw, parsed, law_aliases):
    law = parsed.get('law_designation_raw')
    expression = parsed.get('law_expression')
    if not law or not expression or not expression.startswith(law):
        return None
    if raw != expression + parsed['provision']['raw']:
        return None
    match = _POPULAR_NAME.fullmatch(expression, len(law))
    if not match or (law, match['name']) not in law_aliases:
        return None
    if not match['amendment']:
        return {'qualifier_text': match['note']}
    return {
        'relation': 'before_amendment' if match['direction'] == '前' else 'after_amendment',
        'qualifier_text': match['amendment'],
        'qualifier_span_in_fragment': list(match.span('amendment')),
    }

def parse_repeal(raw):
    if not isinstance(raw,str):return None
    m=_REPEAL.fullmatch(raw)
    if not m:return None
    form=m['form']
    return {'type':'qualifying_enactment','relation':'repeal','qualifier_law_number_raw':m['lawnum'],
            'reference_context':'before_repeal','source_form':form,'raw':raw,
            'effective_version_determined':False,'qualifier_ndl_id':None,
            'applied':False}
