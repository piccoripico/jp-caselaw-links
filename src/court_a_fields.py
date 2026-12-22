"""Shared shape checks at the correction boundary and before public export."""
from datetime import date
import re

from .source_inputs import require

RELATIONS = {'before_amendment', 'after_amendment', 'before_commencement',
             'amendment_provision', 'repeal'}
LABELS = {'List':'ListSentence', 'Sublist1':'Sublist1Sentence', 'Sublist2':'Sublist2Sentence',
          'Subitem1':'Subitem1Title', 'Subitem2':'Subitem2Title', 'Annex':'AnnexTitle',
          'TableColumn':'Text'}
NUMBERED = {'Part','Chapter','Section','Subsection','Division','Article','Paragraph','Item',
            'AppdxStyle','AppdxTable','AppdxFormat'}
CONDITION = re.compile('改正[前後]|廃止[前後]|施行[前後]')


def fields(value, allowed, required=()):
    require(isinstance(value, dict) and set(required) <= value.keys() <= set(allowed),
            'Unknown or missing Court A field')


def label(value):
    require(isinstance(value,str) and value.strip() and not any(c in value for c in '\r\n'),
            'Invalid structural label')


def law_key(value):
    if value is None:
        return
    require(isinstance(value,list) and len(value)==2 and isinstance(value[0],str)
            and isinstance(value[1],str) and value[1].isascii() and value[1].isdecimal()
            and len(value[1])=={'NDL_LAW_INDEX':10,'NDL_LAW_INDEX_EARLY_MEIJI':8}.get(value[0]),
            'Invalid law law_key')


def number(n):
    require(type(n) is int and n>=0,'Invalid ordinal')


def sequence(value):
    require(isinstance(value,list),'Expected list')
    return value


def position(value):
    require(len(sequence(value))==2,'Invalid source coordinates')
    for i in value:
        number(i)
    require(value[0]<value[1],'Empty source range')


def field_spans(spans):
    require(len(sequence(spans))>1,'Missing source ranges')
    end=0
    for span in spans:
        position(span)
        require(span[0]>=end,'Out of order source ranges')
        end=span[1]
    return spans


def source_text(value, stored):
    if not stored:
        require(isinstance(value,str),'Expected source text')
        return
    fields(value,{'text_span','field_span','field_spans'})
    require(len(value)==1,'Expected source position')
    for k,v in value.items():
        if k=='field_spans':
            field_spans(v)
        else:
            position(v)


def qualifiers(q, stored):
    if q is None:
        return
    fields(q,{'relation','reference_context','on_or_before','effective_date','condition_operator','version_conditions',
              'qualifier_text','qualifier_span_in_fragment','qualifying_laws'},{'qualifying_laws'})
    for k,values in [('relation',RELATIONS),('reference_context',{'before_repeal','after_repeal'}),
                     ('condition_operator',{'intersection','union'})]:
        if k in q:
            require(isinstance(q[k],str) and q[k] in values,'Unknown '+k)
    require((q.get('relation') == 'repeal') == ('reference_context' in q),
            'Repeal requires before/after context, other relations forbid it')
    require(len(q.keys() & {'relation','version_conditions','on_or_before','effective_date'}) <= 1,
            'Conflicting version conditions')
    require(('condition_operator' in q) == ('version_conditions' in q),
            'Missing version conditions or operator')
    if 'qualifier_text' in q:
        source_text(q['qualifier_text'],stored)
    if 'qualifier_span_in_fragment' in q:
        position(q['qualifier_span_in_fragment'])
    require(not stored or 'effective_date' not in q, 'Effective date must come from the citation')
    for key in ('effective_date','on_or_before'):
        if key in q:
            value = q[key]
            require(isinstance(value,str) and re.fullmatch('[0-9]{4}-[0-9]{2}-[0-9]{2}',value),
                    'Invalid '+key)
            date.fromisoformat(value)
    for i,r in enumerate(sequence(q['qualifying_laws'])):
        fields(r,{'law_key','qualifier_index','law_designation'},{'law_key','qualifier_index'})
        if 'law_designation' in r:
            require(r['law_key'] is None,'Designation with identified law')
            label(r['law_designation'])
        number(r['qualifier_index'])
        require(r['qualifier_index']==i,'Nonsequential qualifier')
        law_key(r['law_key'])
    if 'version_conditions' not in q:
        return
    rules = sequence(q['version_conditions'])
    require(len(rules) >= 2, 'Expected multiple version conditions')
    for r in rules:
        fields(r,{'relation','qualifier_index'},{'relation','qualifier_index'})
        number(r['qualifier_index'])
        require(isinstance(r['relation'],str) and r['relation'] in RELATIONS - {'repeal'}
                and r['qualifier_index']<len(q['qualifying_laws']),
                'Invalid amendment condition')


def address(a,stored):
    if a is None:
        return
    fields(a,{'path','heading','law','parts','range','unstructured','sentence_parts','start','end','raw'})
    require(any(a.get(k) for k in ('path','range','parts','unstructured')), 'Empty address')
    for k in ('start','end'):
        if k in a:
            number(a[k])
    if 'raw' in a:
        source_text(a['raw'],stored)
    if 'heading' in a:
        label(a['heading'])
    if 'law' in a:
        law=a['law']
        if stored and isinstance(law,dict):
            source_text(law,True)
        else:
            label(law)
            require(not stored or not CONDITION.search(law),'Store contextual law by position')
    for step in sequence(a.get('path',[])):
        require(isinstance(step,dict) and len(step)==1,'Invalid address level')
        name,v=next(iter(step.items()))
        if name in {'Preamble','SupplProvision'} or (name in {'AppdxTable','AppdxStyle'} and v=={}):
            fields(v,set())
        else:
            key='Num' if name in NUMBERED else LABELS.get(name)
            require(key and isinstance(v,dict) and set(v)=={key},'Unknown path field')
            label(v[key])
    for item in sequence(a.get('parts',[])):
        address(item,stored)
    if 'range' in a:
        extent=a['range']
        fields(extent,{'start','end','raw'},{'start','end'})
        if 'raw' in extent:
            source_text(extent['raw'],stored)
        for k in ('start','end'):
            address(extent[k],stored)
    for r in sequence(a.get('sentence_parts',[])):
        fields(r,{'sentence_part_type','after_path_index','raw'},{'sentence_part_type','after_path_index'})
        number(r['after_path_index'])
        require(r['sentence_part_type'] in {'proviso','chapeau','first','second','main'},'Unknown sentence part')
        if 'raw' in r:
            source_text(r['raw'],stored)
    for r in sequence(a.get('unstructured',[])):
        fields(r,{'reason','raw'},{'reason'})
        require(r['reason'] in {'SUPPLEMENTARY_TEXT','AMBIGUOUS_LOCATOR','UNSTRUCTURED_LOCATOR'},
                'Unknown location reason')
        if 'raw' in r:
            source_text(r['raw'],stored)


def validate(ref, *, stored=False):
    first=ref['layer_1_cited_law']
    keys={'law_key','law_designation'}
    fields(first,keys if stored else keys|{'citation_text'},keys)
    label(first['law_designation'])
    law_key(first['law_key'])
    qualifiers(ref['layer_2_version_qualifier'],stored)
    location=ref['layer_3_provision']
    if isinstance(location,dict) and 'grouped_locations' in location:
        fields(location,{'grouped_locations'})
        group=sequence(location['grouped_locations'])
        require(group,'Empty location group')
        for item in group:
            require(isinstance(item,dict),'Invalid grouped location')
            address(item,stored)
    else:
        address(location,stored)
