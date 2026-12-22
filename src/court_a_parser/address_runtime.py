"""Current S8 address construction and validation (no historic migration CLI)."""

from __future__ import annotations

from .path_serializer import to_json, UnsupportedAddress

from .strict_consumer import validate_source_address

UNRESOLVED_STATES = {'NO_PROVISION','UNPARSED','AMBIGUOUS'}

ALL_STATES = UNRESOLVED_STATES | {'EXACT','EXACT_MULTIPLE','RANGE','STRUCTURAL'}

def validate(obj):
    if type(obj)!=dict:raise ValueError('MIGRATED_NOT_OBJECT')
    if set(obj)=={'unresolved'}:
        u=obj['unresolved']
        if not isinstance(u,dict) or set(u)-{'reason','raw','detail'} or set(u)&{'reason','raw'}!={'reason','raw'}:raise ValueError('INVALID_UNRESOLVED_FIELDS')
        if not isinstance(u['reason'],str) or not u['reason'] or not isinstance(u['raw'],str):raise ValueError('INVALID_UNRESOLVED_VALUES')
        if 'detail' in u and (not isinstance(u['detail'],str) or not u['detail']):raise ValueError('INVALID_UNRESOLVED_DETAIL')
        return obj
    return validate_source_address(obj)

def make_address(ast,status):
    if type(ast)!=dict or status not in ALL_STATES:raise ValueError('INVALID_LEGACY_INPUT')
    raw=ast.get('raw','')
    if not isinstance(raw,str): raise ValueError('INVALID_LEGACY_RAW')
    if status in UNRESOLVED_STATES:
        reason=status;detail=None
        try: to_json(ast)
        except UnsupportedAddress as e:detail=e.reason
        u={'reason':reason,'raw':raw}
        if detail:u['detail']=detail
        return validate({'unresolved':u}),'unresolved',reason
    try:
        obj=validate(to_json(ast)); return obj,'resolved',''
    except UnsupportedAddress as e:
        return validate({'unresolved':{'reason':'SEMANTIC_UNRESOLVED','raw':raw,'detail':e.reason}}),'unresolved',e.reason
