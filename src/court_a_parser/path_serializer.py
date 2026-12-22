"""Strict S8 logical-address serializer.

Single current serializer implementation. Grammar-specific stages are private
functions, preserving explicit source/AST evidence and strict rejection.
Does not assert physical XML node law_key or edition correctness.
"""

from __future__ import annotations

import copy

import re

from .common_numbers import FULLWIDTH_DIGITS

class UnsupportedAddress(ValueError):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason

META_ONLY = {'raw','inherited_context','kind','article_branch','article_branches',
             'article','paragraph','item','item_branches','subitem','item_group','items'}

def _num(value, branches=()):
    if not isinstance(value, str) or not value:
        raise UnsupportedAddress('MISSING_NUM')
    if not re.fullmatch(r'[0-9]+(?:_[0-9]+)*', value):
        raise UnsupportedAddress('NONCANONICAL_NUM')
    b = [str(x) for x in (branches or ())]
    if any(not re.fullmatch(r'[0-9]+', x) for x in b):
        raise UnsupportedAddress('NONCANONICAL_BRANCH')
    return '_'.join([value,*b])

def _article_branches(ast):
    branches = ast.get('article_branches')
    if branches:
        explicit = ast.get('article_branch', '')
        if explicit and explicit.replace('.', '_') != '_'.join(branches):
            raise UnsupportedAddress('CONFLICTING_BRANCH')
        return branches
    explicit = ast.get('article_branch', '')
    return explicit.split('.') if explicit else []

def to_path(ast:dict)->dict:
    if not isinstance(ast, dict):
        raise UnsupportedAddress('NOT_OBJECT')
    k = ast.get('kind')
    if k not in {'article','paragraph','item'}:
        raise UnsupportedAddress('UNSUPPORTED_KIND:' + str(k))
    # Contradictory branch formats, ranges, nested axes, qualifiers, table
    # structure and future AST additions are blocked, never quietly omitted.
    for key, value in ast.items():
        if key not in META_ONLY and value is not None and value != '' and value != []:
            raise UnsupportedAddress('UNMAPPED_FIELD:' + key)
    if 'items' in ast and ast['items'] not in (None,[], ''):
        raise UnsupportedAddress('MULTIPLE_ITEMS')
    branches = _article_branches(ast)
    path = []
    if ast.get('article'):
        path.append({'Article': {'Num':_num(ast['article'],branches)}})
    if ast.get('paragraph'):
        path.append({'Paragraph':{'Num':_num(ast['paragraph'])}})
    if ast.get('item'):
        if ast.get('item_group'):
            # Category in the Court citations is a List label, never XML Class by default.
            if ast['item_group'] not in ('甲類','乙類'):
                raise UnsupportedAddress('UNKNOWN_CLASS_TITLE')
            path.append({'List':{'ListSentence':ast['item_group']}})
        path.append({'Item':{'Num':_num(ast['item'],ast.get('item_branches'))}})
    elif ast.get('item_group'):
        raise UnsupportedAddress('CLASS_WITHOUT_ITEM')
    if ast.get('subitem'):
        if not ast.get('item'):
            raise UnsupportedAddress('SUBITEM_WITHOUT_ITEM')
        path.append({'Subitem1':{'Subitem1Title':ast['subitem']}})
    if not path:
        raise UnsupportedAddress('NO_HIERARCHY')
    return {'path':path}

_HIERARCHY = {'編':'Part','篇':'Part','章':'Chapter','節':'Section','款':'Subsection','目':'Division'}

_SUPPORTED_META = {'kind','raw','inherited_context','annotations_raw','sentence_part','sentence_part_raw','sentence_number','sentence_parts'}

_SENTENCE_KINDS = {'first','second','main','proviso','chapeau','nth'}

def _hierarchy_nodes(seq):
    if not isinstance(seq, list) or not seq:
        raise UnsupportedAddress('EMPTY_HIERARCHY')
    nodes = []
    for member in seq:
        if not isinstance(member, dict) or set(member) - {'kind', 'number', 'branch'}:
            raise UnsupportedAddress('UNKNOWN_HIERARCHY_MEMBER')
        tag = _HIERARCHY.get(member.get('kind'))
        if not tag:
            raise UnsupportedAddress('UNKNOWN_HIERARCHY_TYPE')
        branches = [member['branch']] if member.get('branch') else []
        nodes.append({tag: {'Num': _num(member.get('number'), branches)}})
    return nodes

def _sentence(ast: dict):
    kind=ast.get('sentence_part')
    if not kind: return None
    if kind not in _SENTENCE_KINDS:raise UnsupportedAddress('UNKNOWN_SENTENCE_KIND')
    raw=ast.get('sentence_part_raw')
    if not isinstance(raw,str) or not raw: raise UnsupportedAddress('SENTENCE_RAW_REQUIRED')
    obj={'sentence_part_type':kind,'raw':raw}
    if kind=='nth':
        num=ast.get('sentence_number')
        if not isinstance(num,str) or not re.fullmatch(r'[1-9][0-9]*',num): raise UnsupportedAddress('NTH_SENTENCE_NUMBER_REQUIRED')
        obj['number']=num  # logical sentence index, NEVER XML Sentence@Num
    elif ast.get('sentence_number'):
        raise UnsupportedAddress('SENTENCE_NUMBER_UNEXPECTED')
    return obj

def _meta_guard(ast,allowed):
    for key,value in ast.items():
        if key not in allowed and value not in (None,'',[],{}):
            raise UnsupportedAddress('UNMAPPED_FIELD:'+key)
    if ast.get('unparsed_tail'):
        raise UnsupportedAddress('UNPARSED_TAIL')

def _base_address(ast: dict) -> dict:
    if not isinstance(ast,dict): raise UnsupportedAddress('NOT_OBJECT')
    kind=ast.get('kind')
    if kind in {'article','paragraph','item'}:
        # v019 is already strict about unknown fields and multi-axes. Temporarily
        # exclude sentence locators for construction, but never suppress other fields.
        core={k:v for k,v in ast.items() if k not in ('sentence_part','sentence_part_raw','sentence_number','sentence_parts','annotations_raw')}
        o=to_path(core)
    elif kind=='supplementary':
        allowed=_SUPPORTED_META|{'article','article_branch','article_branches','paragraph','item','item_branches'}
        _meta_guard(ast,allowed)
        p=[{'SupplProvision':{}}] # SupplProvision has NO Num in v3 XSD
        if ast.get('article'):
            branches = _article_branches(ast)
            p.append({'Article':{'Num':_num(ast['article'],branches)}})
        elif ast.get('article_branch') or ast.get('article_branches'):
            raise UnsupportedAddress('BRANCH_WITHOUT_ARTICLE')
        if ast.get('paragraph'):p.append({'Paragraph':{'Num':_num(ast['paragraph'])}})
        if ast.get('item'):
            if not (ast.get('paragraph') or ast.get('article')): raise UnsupportedAddress('ITEM_PARENT_UNVERIFIED')
            p.append({'Item':{'Num':_num(ast['item'],ast.get('item_branches'))}})
        elif ast.get('item_branches'):
            raise UnsupportedAddress('BRANCH_WITHOUT_ITEM')
        o={'path':p}
    elif kind=='table':
        allowed=_SUPPORTED_META|{'table','table_branches'}
        _meta_guard(ast,allowed)
        n=ast.get('table'); b=ast.get('table_branches') or []
        if n:
            obj={'Num':_num(n,b)}
        else:
            if b:raise UnsupportedAddress('TABLE_BRANCH_NO_BASE')
            obj={} # v3 AppdxTable@Num optional; unnamed table is not uniquely resolved
        o={'path':[{'AppdxTable':obj}]}
    elif kind=='preamble':
        _meta_guard(ast,_SUPPORTED_META)
        o={'path':[{'Preamble':{}}]}
    elif kind=='hierarchy':
        _meta_guard(ast,_SUPPORTED_META|{'hierarchy','label_raw'})
        o={'path': _hierarchy_nodes(ast.get('hierarchy'))}
        if ast.get('label_raw'):o['heading']=ast['label_raw']
    else: raise UnsupportedAddress('UNSUPPORTED_KIND:'+str(kind))
    if ast.get('annotations_raw'):
        # Retain exact text only, without falsely classifying temporal/citation scope.
        a=ast['annotations_raw']
        if not isinstance(a,list) or not all(isinstance(x,str) for x in a):raise UnsupportedAddress('BAD_ANNOTATIONS')
        o['annotations_raw']=a
    if (s:=_sentence(ast)):
        parts=ast.get('sentence_parts') or []
        if not isinstance(parts,list):raise UnsupportedAddress('BAD_SENTENCE_COMPONENTS')
        if any(not isinstance(p,dict) or set(p)!={'sentence_part_type','raw'} or p['sentence_part_type'] not in _SENTENCE_KINDS for p in parts):raise UnsupportedAddress('BAD_SENTENCE_COMPONENTS')
        o['sentence_parts']=parts+[s]
    elif ast.get('sentence_parts'):
        parts=ast['sentence_parts']
        if not isinstance(parts,list) or any(not isinstance(p,dict) or set(p)!={'sentence_part_type','raw'} for p in parts):raise UnsupportedAddress('BAD_SENTENCE_COMPONENTS')
        o['sentence_parts']=parts
    return o

def _continuation_address(ast):
 if not isinstance(ast,dict):raise UnsupportedAddress('NOT_OBJECT')
 if ast.get('kind')=='hierarchy' and ast.get('article'):
  disallowed=['paragraph','item','subitem','unparsed_tail','article_end','article_end_branches']
  if any(ast.get(k) for k in disallowed):raise UnsupportedAddress('HIERARCHY_CONTINUATION_COMPLEX')
  # The source hierarchy is preserved by prior serializer; remove only fields
  # that will be validated and appended below; no use of inferred Num.
  base={k:v for k,v in ast.items() if k not in ('article','article_branch','article_branches')}
  result=_base_address(base)
  branch = _article_branches(ast)
  result['path'].append({'Article':{'Num':_num(ast['article'],branch)}})
  return result
 if ast.get('kind')=='table' and ast.get('hierarchy'):
  if ast.get('unparsed_tail'):raise UnsupportedAddress('UNPARSED_TAIL')
  # Reject a parallel paragraph/item axis: XML layout is not proved to be
  # ordinary article/item hierarchy merely because a table has a class label.
  if ast.get('article') or ast.get('paragraph') or ast.get('item') or ast.get('subitem'):
   raise UnsupportedAddress('TABLE_HIERARCHY_COMPLEX')
  base={k:v for k,v in ast.items() if k!='hierarchy'}
  result=_base_address(base)
  result['path'].extend(_hierarchy_nodes(ast['hierarchy']))
  return result
 return _base_address(ast)

_DIGITS=r'[0-9０-９〇零一二三四五六七八九十]+'

_NUMERIC_TOKEN = {
    'Article': re.compile(rf'(?:第)?(?P<num>{_DIGITS})(?:条|條)(?P<branch>(?:(?:の|ノ){_DIGITS})*)'),
    'Paragraph': re.compile(rf'(?:第)?(?P<num>{_DIGITS})項'),
    'Item': re.compile(rf'(?:第)?(?P<num>{_DIGITS})(?:号|號)(?P<branch>(?:(?:の|ノ){_DIGITS})*)'),
    'Part': re.compile(rf'(?:第)?(?P<num>{_DIGITS})[編篇]'),
    'Chapter': re.compile(rf'(?:第)?(?P<num>{_DIGITS})章'),
    'Section': re.compile(rf'(?:第)?(?P<num>{_DIGITS})節'),
    'Subsection': re.compile(rf'(?:第)?(?P<num>{_DIGITS})款'),
    'Division': re.compile(rf'(?:第)?(?P<num>{_DIGITS})目'),
    'AppdxTable': re.compile(rf'別表(?:第)?(?P<num>{_DIGITS})(?P<branch>(?:(?:の|ノ){_DIGITS})*)'),
}

_NUMBERS={'〇':'0','零':'0','一':'1','二':'2','三':'3','四':'4','五':'5','六':'6','七':'7','八':'8','九':'9'}

def _convert_number(s):
    s=s.translate(FULLWIDTH_DIGITS)
    if s.isdigit():return str(int(s))
    if all(ch in _NUMBERS for ch in s):return ''.join(_NUMBERS[c] for c in s)
    if '十' in s and s.count('十')==1:
        left,right=s.split('十')
        if (not left or left in _NUMBERS) and (not right or right in _NUMBERS):
            return str((int(_NUMBERS[left]) if left else 1)*10+(int(_NUMBERS[right]) if right else 0))
    return None

def _top_depths(s):
    # Balanced quotes and parentheses delimit annotation tokens; a sentence
    # phrase inside them may not be a locator for the cited provision.
    closer={'）':'（',')':'(','」':'「','』':'『'}
    stack=[];depths=[]
    for ch in s:
        depths.append(len(stack))
        if ch in ('（','(','「','『'):stack.append(ch)
        elif ch in closer and stack and stack[-1]==closer[ch]:stack.pop()
    return depths

def _node_spans(raw,node,depth):
    tag,val=next(iter(node.items()))
    if not isinstance(val,dict):raise UnsupportedAddress('BAD_PATH_NODE')
    if tag in _NUMERIC_TOKEN and isinstance(val.get('Num'),str):
        found=[]
        for m in _NUMERIC_TOKEN[tag].finditer(raw):
            if depth[m.start()]!=0:continue
            bits=[_convert_number(m.group('num'))]
            branches=m.groupdict().get('branch') or ''
            if branches:
                parts=re.split(r'の|ノ',branches)
                bits += [_convert_number(x) for x in parts if x]
            if None in bits:continue
            if '_'.join(bits)==val['Num']:found.append((m.start(),m.end()))
        return found
    label=val.get('Title') or val.get('Text') or val.get('ClassTitle') or val.get('Subitem1Title')
    if isinstance(label,str) and label:
        return [(m.start(),m.end()) for m in re.finditer(re.escape(label),raw) if depth[m.start()]==0]
    tag_literal={'SupplProvision':'附則','Preamble':'前文'}
    if tag in tag_literal:return [(m.start(),m.end()) for m in re.finditer(tag_literal[tag],raw) if depth[m.start()]==0]
    return []

def _locate(raw,path,part,depth):
    if not isinstance(part,dict) or not isinstance(part.get('raw'),str) or not part['raw']:
        raise UnsupportedAddress('BAD_SENTENCE_PART')
    raw_marker=part['raw']
    hits=[m.start() for m in re.finditer(re.escape(raw_marker),raw) if depth[m.start()]==0]
    if len(hits)!=1:raise UnsupportedAddress('SENTENCE_MARKER_NOT_UNIQUE_AT_TOP_LEVEL')
    start=hits[0];end=start+len(raw_marker)
    spans=[]
    for i,node in enumerate(path):
        matches=_node_spans(raw,node,depth)
        if len(matches)>1:raise UnsupportedAddress('AMBIGUOUS_PATH_ANCHOR')
        if matches:
            a,b=matches[0]
            if a<end and b>start:raise UnsupportedAddress('OVERLAPPING_ANCHOR_AND_MARKER')
            spans.append((i,a,b))
    if not spans:raise UnsupportedAddress('NO_LITERAL_PATH_ANCHOR')
    if spans != sorted(spans,key=lambda x:x[1]):raise UnsupportedAddress('PATH_ORDER_CONFLICT')
    before=[i for i,a,b in spans if b<=start]
    after=[i for i,a,b in spans if a>=end]
    if before and after and max(before)>=min(after):raise UnsupportedAddress('PATH_ORDER_CONFLICT')
    # For an unexpressed intermediary level, position is the immediately preceding
    # path element.  If no following anchor is explicit, default to the final
    # path element ONLY IF all observed anchors precede the marker and no unseen
    # structural token follows it.  E.g. `article + paragraph` inherited from
    # the context of `同項但書` requires separate proof rather than a guess.
    if after:
        index=min(after)-1
    else:
        index=len(path)-1
        for extra in re.finditer(rf'(?:第)?{_DIGITS}(?:条|條|項|号|號|編|篇|章|節|款|目)',raw[end:]):
            if depth[end+extra.start()]==0:
                raise UnsupportedAddress('UNMATCHED_FOLLOWING_STRUCTURE')
    if index<0:raise UnsupportedAddress('SENTENCE_BEFORE_FIRST_PATH_NODE')
    if any(i>index for i in before):raise UnsupportedAddress('ANCHOR_AFTER_ASSIGNED_PARENT')
    if not before:raise UnsupportedAddress('NO_PRECEDING_PATH_EVIDENCE')
    if any(i<=index for i in after):raise UnsupportedAddress('FOLLOWING_PATH_INCONSISTENT')
    return index

def _sentence_address(ast):
    candidate=_continuation_address(ast)
    if 'sentence_parts' not in candidate:return candidate
    raw=ast.get('raw')
    if not isinstance(raw,str) or not raw:raise UnsupportedAddress('SENTENCE_RAW_SOURCE_REQUIRED')
    depth=_top_depths(raw)
    parts=[]
    for part in candidate['sentence_parts']:
        index=_locate(raw,candidate['path'],part,depth)
        parts.append({**part,'after_path_index':index})
    candidate['sentence_parts']=parts
    return candidate

_RANGE_CONNECTOR=re.compile(r'ないし|乃至|から|〜|～|―|－|−|～|–|—')

_RANGE_FIELDS={'article_end','article_end_branches','paragraph_end','paragraph_range_raw','item_end','item_end_branches','item_range_raw'}

def _range_payload(ast):
    if not isinstance(ast,dict):raise UnsupportedAddress('NOT_OBJECT')
    if not any(ast.get(k) for k in ('article_end','paragraph_end','item_end')):
        return None
    if ast.get('unparsed_tail'):raise UnsupportedAddress('UNPARSED_TAIL')
    if sum(bool(ast.get(k)) for k in ('article_end','paragraph_end','item_end'))!=1:
        raise UnsupportedAddress('MULTIPLE_RANGE_AXES')
    if ast.get('paragraphs') or ast.get('items'):
        raise UnsupportedAddress('RANGE_WITH_MULTIPLE_AXES')
    raw=ast.get('raw')
    if not isinstance(raw,str) or not _RANGE_CONNECTOR.search(raw):
        raise UnsupportedAddress('RANGE_CONNECTOR_NOT_EXPLICIT')
    if ast.get('article_end') and ast.get('paragraph'):
        raise UnsupportedAddress('ARTICLE_RANGE_WITH_PARAGRAPH_SCOPE')
    base={k:v for k,v in ast.items() if k not in _RANGE_FIELDS}
    ordinary=_sentence_address(base) # previous serializer must validate all other source data
    if 'sentence_parts' in ordinary or 'heading' in ordinary:
        raise UnsupportedAddress('RANGE_WITH_ADDITIONAL_SELECTORS')
    start=copy.deepcopy(ordinary['path']);end=copy.deepcopy(start)
    if ast.get('article_end'):
        if not start or next(iter(start[-1]))!='Article':raise UnsupportedAddress('ARTICLE_RANGE_PATH_MISMATCH')
        end_number=_num(ast['article_end'],ast.get('article_end_branches') or [])
        start_number=start[-1]['Article']['Num']
        end[-1]={'Article':{'Num':end_number}}
        source_raw=raw
    elif ast.get('paragraph_end'):
        if not start or next(iter(start[-1]))!='Paragraph':raise UnsupportedAddress('PARAGRAPH_RANGE_PATH_MISMATCH')
        if not ast.get('paragraph_range_raw') or ast['paragraph_range_raw'] not in raw:
            raise UnsupportedAddress('RANGE_SOURCE_TOKEN_UNVERIFIED')
        end_number=_num(ast['paragraph_end'])
        start_number=start[-1]['Paragraph']['Num']
        end[-1]={'Paragraph':{'Num':end_number}}
        source_raw=ast['paragraph_range_raw']
    else:
        if not start or next(iter(start[-1]))!='Item':raise UnsupportedAddress('ITEM_RANGE_PATH_MISMATCH')
        if not ast.get('item_range_raw') or ast['item_range_raw'] not in raw:
            raise UnsupportedAddress('RANGE_SOURCE_TOKEN_UNVERIFIED')
        end_number=_num(ast['item_end'],ast.get('item_end_branches') or [])
        start_number=start[-1]['Item']['Num']
        end[-1]={'Item':{'Num':end_number}}
        source_raw=ast['item_range_raw']
    # The range endpoints must be increasing within the same explicit hierarchy.
    if not (start_number.replace('_','').isdigit() and end_number.replace('_','').isdigit()):
        raise UnsupportedAddress('BAD_RANGE_ORDINAL')
    if tuple(map(int,start_number.split('_'))) >= tuple(map(int,end_number.split('_'))):
        raise UnsupportedAddress('RANGE_NOT_INCREASING')
    result={'range':{'start':{'path':start},'end':{'path':end},'raw':source_raw}}
    if 'annotations_raw' in ordinary:result['annotations_raw']=ordinary['annotations_raw']
    return result

def _range_address(ast):
    rng=_range_payload(ast)
    return rng if rng is not None else _sentence_address(ast)

DIG = r'[0-9０-９〇零一二三四五六七八九十]+'

FORM = re.compile(rf'^別表(?:第)?(?P<tn>{DIG}(?:(?:の|ノ){DIG})*)第(?P<in>{DIG})(?:号|號)(?P<annotations>(?:（[^（）]*）|\([^()]*\))*)$')

def _canonical(value):
    bits = re.split(r'の|ノ', value)
    seq = [_convert_number(b) for b in bits]
    if not seq or any(x is None for x in seq): raise UnsupportedAddress('NONCANONICAL_TABLE_ITEM_TEXT')
    return '_'.join(seq)

def _explicit_table_item(ast):
    if not isinstance(ast,dict): raise UnsupportedAddress('NOT_OBJECT')
    if ast.get('kind')!='table' or not ast.get('item'):
        return None
    raw=ast.get('raw')
    if not isinstance(raw,str):raise UnsupportedAddress('BAD_SOURCE_RAW')
    m=FORM.fullmatch(raw)
    if m is None:
        # The old strict serializer will refuse the unmapped item; keep its reason.
        return None
    if ast.get('unparsed_tail') or ast.get('items') or ast.get('paragraph') or ast.get('subitem'):
        raise UnsupportedAddress('TABLE_ITEM_COMPOSITE_UNPROVEN')
    table_num=_num(ast.get('table'),ast.get('table_branches'))
    item_num=_num(ast.get('item'),ast.get('item_branches'))
    if _canonical(m.group('tn'))!=table_num or _canonical(m.group('in'))!=item_num:
        raise UnsupportedAddress('TABLE_ITEM_TOKENS_DISAGREE_AST')
    annotations=ast.get('annotations_raw') or []
    if m.group('annotations')!=''.join(annotations):
        raise UnsupportedAddress('TABLE_ITEM_ANNOTATIONS_DISAGREE')
    base={k:v for k,v in ast.items() if k not in ('item','item_branches')}
    result=_range_address(base)  # validate every other AST semantic field first
    if list(result['path'][-1])!=['AppdxTable'] or result['path'][-1]['AppdxTable'].get('Num')!=table_num:
        raise UnsupportedAddress('TABLE_ITEM_PARENT_DISAGREE')
    result['path'].append({'Item': {'Num':item_num}})
    return result

def to_json(ast):
    v=_explicit_table_item(ast)
    return v if v is not None else _range_address(ast)
