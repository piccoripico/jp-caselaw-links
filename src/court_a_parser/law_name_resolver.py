"""S8 name candidates, source-qualified supplement relations, old-law qualifiers.

No Accepted law ID is an input to name search or grammatical parsing.
Name provenance and temporal qualifiers are preserved for downstream Layer1/2;
there is no branch that resolves a historically ambiguous ID within this module.
"""

from __future__ import annotations

from contextvars import ContextVar

import re


EXTRA_LAW_ALIASES = ContextVar('law_aliases', default={})


_DESIGNATOR_NUM = r'[0-9０-９〇零一二三四五六七八九十百千萬万元]+'

_DESIGNATOR_ERA = rf'(?:明治|大正|昭和|平成|令和|[明大昭平令]){_DESIGNATOR_NUM}'

_DESIGNATOR_DATE = rf'年?(?:{_DESIGNATOR_NUM}月(?:{_DESIGNATOR_NUM}日)?|[・.．]{_DESIGNATOR_NUM}[・.．]{_DESIGNATOR_NUM})?'

_DESIGNATOR_KIND = r'(?:法律|政令|勅令|閣令|府令|省令|庁令|条約|法令|布告|[一-龯々ヶヵぁ-ゖァ-ヺー]{0,22}(?:省令|府令|庁令|規則|条例|告示|訓令|達|指令|条約|布告))'

_DESIGNATOR_SERIAL = rf'第?{_DESIGNATOR_NUM}[号號]'

_DOCUMENT_NUMBER = re.compile(rf'{_DESIGNATOR_ERA}{_DESIGNATOR_DATE}(?:公布)?{_DESIGNATOR_KIND}{_DESIGNATOR_SERIAL}\Z')

_CIRCULAR_NUMBER = re.compile(rf'{_DESIGNATOR_ERA}{_DESIGNATOR_DATE}(?:[一-龯々ヶヵのあて]+通達{_DESIGNATOR_NUM}[一-龯々ヶヵ]{{0,12}}{_DESIGNATOR_SERIAL}|[一-龯々ヶヵ]+{_DESIGNATOR_SERIAL}[一-龯々ヶヵのあて]+通達)\Z')

_DESIGNATOR_BRACKET = re.compile(r'[（(][^（）()]+[）)]')

_DESIGNATOR_CONDITION = re.compile(r'改正(?:前|後|された|により)|による|に依る|施行(?:前|後)|適用(?:前|後)|廃止(?:前|後)|以前|以後|当時|いずれも')

def cited_document_designator(source, name):
    """Return the literal adjacent designator boundary, or no safe boundary.

    Keep source spelling, including spacing and even mismatched delimiters.
    The canonical title and law law_key are not outputs of this function.
    """
    if not isinstance(source, str) or not isinstance(name, str) or not name:
        return None
    prefix = len(source) - len(source.lstrip(' \u3000\t'))
    if not source.startswith(name, prefix):
        return None
    end_name = prefix + len(name)
    start = end_name + len(source[end_name:]) - len(source[end_name:].lstrip(' \u3000\t'))
    match = _DESIGNATOR_BRACKET.match(source, start)
    if match is None:
        return None
    raw = match.group()
    body = re.sub(r'[ \u3000\t]', '', raw[1:-1])
    if (_DESIGNATOR_CONDITION.search(body) or source.count(raw) != 1
            or not (_DOCUMENT_NUMBER.fullmatch(body) or (
                _CIRCULAR_NUMBER.fullmatch(body) and not re.search(r'条|項|によ|関する|について', body)))):
        return None
    return source[prefix:match.end()], raw, start, match.end()
