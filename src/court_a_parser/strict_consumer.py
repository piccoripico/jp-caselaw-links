"""Validate current S8 logical XML-address JSON directly.

No historical Class projection, no old consumer delegation and no AST fallback.
This validation makes no claim that a physical XML node exists in X1/X2.
"""

from __future__ import annotations

import re

_NUM = re.compile(r'[0-9]+(?:_[0-9]+)*\Z')

_CONNECTOR = re.compile(r'ないし|乃至|から|〜|～|―|－|−|–|—')

_NUMBERED = {'Part', 'Chapter', 'Section', 'Subsection', 'Division', 'Article', 'Paragraph', 'Item'}

_TITLED = {'Annex':'AnnexTitle', 'List':'ListSentence', 'Sublist1':'Sublist1Sentence', 'Sublist2':'Sublist2Sentence', 'Sublist3':'Sublist3Sentence', 'TableColumn':'Text', **{f'Subitem{i}':f'Subitem{i}Title' for i in range(1,11)}}

_NO_NUM = {'SupplProvision','Preamble'}

_FORM_NODES = {'AppdxStyle', 'AppdxFormat'}

_SENTENCE = {'first','second','main','proviso','chapeau','nth'}

def _path(path):
    if not isinstance(path,list) or not path:raise ValueError('INVALID_PATH')
    if any(isinstance(node, dict) and 'Annex' in node for node in path):
        if not all(isinstance(node, dict) and len(node) == 1 for node in path) or [next(iter(node)) for node in path] != ['Annex', 'List', 'Sublist1']:
            raise ValueError('INVALID_ANNEX_PATH')
    for node in path:
        if not isinstance(node,dict) or len(node)!=1:raise ValueError('INVALID_NODE')
        tag,attrs=next(iter(node.items()))
        if not isinstance(attrs,dict):raise ValueError('INVALID_ATTRIBUTES')
        if tag in _NUMBERED:
            if set(attrs)!={'Num'} or not isinstance(attrs['Num'],str) or not _NUM.fullmatch(attrs['Num']):
                raise ValueError('INVALID_NUM')
        elif tag=='AppdxTable':
            if set(attrs) not in (set(),{'Num'}):raise ValueError('INVALID_TABLE')
            if 'Num' in attrs and (not isinstance(attrs['Num'],str) or not _NUM.fullmatch(attrs['Num'])):raise ValueError('INVALID_TABLE_NUM')
        elif tag in _FORM_NODES:
            if set(attrs) not in (set(), {'Num'}):raise ValueError('INVALID_FORM')
            if 'Num' in attrs and (not isinstance(attrs['Num'],str) or not re.fullmatch(r'[1-9][0-9]*',attrs['Num'])):raise ValueError('INVALID_FORM_NUM')
        elif tag in _NO_NUM:
            if attrs:raise ValueError('NO_NUM_NODE_HAS_ATTRIBUTES')
        elif tag in _TITLED:
            key=_TITLED[tag]
            if set(attrs)!={key} or not isinstance(attrs[key],str) or not attrs[key].strip():raise ValueError('INVALID_LABEL')
        else:raise ValueError('UNKNOWN_NODE:'+str(tag))

def validate_source_address(obj):
    """Check the frozen physical-address witness without changing its representation."""
    if not isinstance(obj, dict) or 'annotations_raw' not in obj:
        return validate(obj)
    notes = obj['annotations_raw']
    if (not isinstance(notes, list) or not notes
            or not all(isinstance(v, str) and v for v in notes)
            or 'unstructured' in obj):
        raise ValueError('INVALID_SOURCE_ANNOTATIONS')
    validate({k: v for k, v in obj.items() if k != 'annotations_raw'})
    return obj

def validate(obj):
    if not isinstance(obj,dict):raise ValueError('NOT_OBJECT')
    if set(obj) & {'annotations_raw', 'unresolved'}:raise ValueError('RETIRED_ADDRESS_FORMAT')
    if 'unstructured' in obj:
        _unstructured(obj['unstructured'])
        if set(obj) == {'unstructured'}:
            return obj
    if ('path' in obj)==('range' in obj):raise ValueError('ONE_ADDRESS_REQUIRED')
    if 'path' in obj:
        if set(obj)-{'path','sentence_parts','heading','unstructured'}:raise ValueError('UNKNOWN_FIELDS')
        _path(obj['path'])
        if 'heading' in obj and (not isinstance(obj['heading'],str) or not obj['heading']):raise ValueError('INVALID_HEADING')
        if 'sentence_parts' in obj:
            parts=obj['sentence_parts']
            if not isinstance(parts,list) or not parts:raise ValueError('INVALID_SENTENCE_PARTS')
            for part in parts:
                if not isinstance(part,dict) or part.get('sentence_part_type') not in _SENTENCE or not isinstance(part.get('raw'),str) or not part['raw']:
                    raise ValueError('INVALID_SENTENCE_PART')
                if set(part)-{'sentence_part_type','raw','number','after_path_index'}:raise ValueError('UNKNOWN_SENTENCE_FIELDS')
                i=part.get('after_path_index')
                if type(i)!=int or not 0<=i<len(obj['path']):raise ValueError('INVALID_SENTENCE_INDEX')
                if part['sentence_part_type']=='nth':
                    if not isinstance(part.get('number'),str) or not re.fullmatch(r'[1-9][0-9]*',part['number']):raise ValueError('INVALID_SENTENCE_NUMBER')
                elif 'number' in part:raise ValueError('EXTRA_SENTENCE_NUMBER')
    else:
        if set(obj)-{'range','unstructured'}:raise ValueError('UNKNOWN_RANGE_FIELDS')
        r=obj['range']
        if not isinstance(r,dict) or set(r)!={'start','end','raw'}:raise ValueError('INVALID_RANGE')
        if not isinstance(r['raw'],str) or not _CONNECTOR.search(r['raw']):raise ValueError('INVALID_RANGE_RAW')
        paths=[]
        for name in ('start','end'):
            v=r[name]
            if not isinstance(v,dict) or set(v)!={'path'}:raise ValueError('INVALID_RANGE_ENDPOINT')
            _path(v['path']); paths.append(v['path'])
        a,b=paths
        if len(a)!=len(b) or a[:-1]!=b[:-1]:raise ValueError('RANGE_PARENT_MISMATCH')
        at,av=next(iter(a[-1].items()));bt,bv=next(iter(b[-1].items()))
        if at!=bt or at not in ('Article','Paragraph','Item'):raise ValueError('RANGE_AXIS_MISMATCH')
        if tuple(map(int,av['Num'].split('_')))>=tuple(map(int,bv['Num'].split('_'))):raise ValueError('RANGE_NOT_ASCENDING')
    return obj

_UNSTRUCTURED_REASONS = {'UNSTRUCTURED_LOCATOR', 'AMBIGUOUS_LOCATOR', 'SUPPLEMENTARY_TEXT'}

def _unstructured(entries):
    """Validate the one semantic raw-entry representation."""
    if not isinstance(entries, list) or not entries:
        raise ValueError('INVALID_UNSTRUCTURED')
    for entry in entries:
        if (not isinstance(entry, dict) or set(entry) != {'raw', 'reason'}
                or not isinstance(entry['raw'], str) or not entry['raw']
                or not isinstance(entry['reason'], str) or entry['reason'] not in _UNSTRUCTURED_REASONS):
            raise ValueError('INVALID_UNSTRUCTURED_ENTRY')
