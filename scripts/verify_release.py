"""Verify a local distribution using only its current pinned inputs."""
import argparse
from collections import Counter
from contextlib import closing
from copy import deepcopy
import csv
import gzip
from itertools import chain, groupby
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory

from scripts.build_release import (BODY, DIST, RECEIPT, SCHEMA_VERSION, SPAN_PATH, build, checked_spans,
                                   compact, fingerprints, records, release_settings)
from scripts.prepare_inputs import DEFINITION, RELEASE, fixed_inputs
from src import reciprocal_indexes as idx
from src.corrections import boundaries, citation_key, decisions, fingerprint, text_hash, REASONS
from src.court_a_fields import validate
from src.court_a_generation import spans
from src.law_identity import read_catalogue
from src.court_a_locations import citation_ranges
from src.court_a_raw import read_manifest
from src.court_b_corrections import active_rules, bind_rules, switched
from src.court_b_articles import read_articles
from src.commentary_publications import read_commentary_publications
from src.court_b_sources import base_scope, source
from src.source_inputs import digest, json_file, read_db, require, save_json


def read_payload(dist,settings):
    data=dist/BODY
    raw=gzip.decompress(data.read_bytes())
    version=settings['data_version']
    manifest=dict(schema_version=SCHEMA_VERSION,data_version=version,release_tag=settings['release_tag'],
                  published_at=settings['published_at'],payload=dict(file=BODY,gzip_bytes=data.stat().st_size,
                  json_bytes=len(raw),sha256=digest(data)))
    require((dist/'manifest.json').read_bytes()==(compact(manifest)+'\n').encode(),'manifest不一致')
    body=json.loads(raw)
    require(list(body)==['schema_version','data_version','sources','law_catalog','cases','court_b_corrections']
            and body['schema_version']==SCHEMA_VERSION and body['data_version']==version and body['sources']==settings['sources'],
            '配布形式・版・出典が不一致')
    require(raw==(compact(body)+'\n').encode(),'JSONの重複キーまたは符号化が不正')
    return body


def database_rows(body,original_urls):
    cases=sorted(body['cases'],key=lambda c:c['hanrei_id'])
    yield 'court_case','hanrei_id',(
        (c['hanrei_id'],compact({k:v for k,v in c['court_a_website'].items() if k!='sanshou_houjou_citations'}),
         None if c['court_b_rdf'] is None else compact({k:v for k,v in c['court_b_rdf'].items() if k!='law_references'}),
        compact(c['commentary_publications'])) for c in cases)
    yield 'court_a_reference','hanrei_id,source_position',(
        (c['hanrei_id'],r['citation_key'],r['reference_index'],compact(r['layer_1_cited_law']),
         compact(r['layer_2_version_qualifier']),compact(r['layer_3_provision']),compact(r['source_text']),compact(r.get('correction_reasons')),pos)
        for c in cases for pos,r in enumerate(c['court_a_website']['sanshou_houjou_citations']))
    yield 'court_b_reference','hanrei_id,source_id',(
        (c['hanrei_id'],r['source_id'],compact(r))
        for c in cases for r in (c['court_b_rdf'] or {}).get('law_references',[]))
    yield 'court_b_correction','source_id',((r['source_id'],compact(r)) for r in body['court_b_corrections'])
    yield 'law','ndl_namespace,ndl_law_id',(
        (*r['law_key'],r['ndl_law_name'],r['ndl_law_number'],
         original_urls[tuple(r['law_key'])],r['ndl_law_index_url'],r['egov_law_id'],
         r['egov_law_url'],r['nagoya_law_database_url'],r['dbpedia_url'],r['wikipedia_url']) for r in body['law_catalog'])


def check_constraints(db):
    keys={'court_case':{('hanrei_id',)},
          'court_a_reference':{('hanrei_id','source_position'),('citation_key','reference_index')},
          'court_b_reference':{('hanrei_id','source_id'),('source_id',)},
          'court_b_correction':{('source_id',)},'law':{('ndl_namespace','ndl_law_id')}}
    foreign={'court_a_reference':[('court_case','hanrei_id')],
             'court_b_reference':[('court_case','hanrei_id')],
             'court_b_correction':[('court_b_reference','source_id')]}
    for name,wanted in keys.items():
        actual=set()
        for index, in db.execute('select name from pragma_index_list(?) where "unique" and not partial',(name,)):
            actual.add(tuple(r[0] for r in db.execute('select name from pragma_index_info(?) order by seqno',(index,))))
        require(actual==wanted,f'一意制約の相違 {name}')
        refs=[r[2:4] for r in db.execute(f'pragma foreign_key_list({name})')]
        require(refs==foreign.get(name,[]),f'外部キーの相違 {name}')


def check_database(db,rebuilt,body,original_urls):
    schema='select type,name,tbl_name,sql from sqlite_master order by type,name'
    require(list(db.execute(schema))==list(rebuilt.execute(schema)),'SQLiteの定義・索引が不一致')
    counts={}
    for conn in (db,rebuilt):
        require(conn.execute('pragma integrity_check').fetchall()==[('ok',)] and
                conn.execute('pragma foreign_key_check').fetchone() is None,'SQLite整合性違反')
    for name,order,rows in database_rows(body,original_urls):
        sql=f'select * from {name} order by {order}'
        counts[name]=0
        for actual,expected,replay in zip(db.execute(sql),rows,rebuilt.execute(sql),strict=True):
            require(actual==expected==replay,f'JSONとSQLiteの不一致 {name} 行{counts[name]+1}')
            counts[name]+=1
    require({r[0] for r in db.execute("select name from sqlite_master where type='table'")}==counts.keys(),
            'SQLiteの表構成が不正')
    return counts


def check_a(case,book,decision,catalogue):
    field=book['sanshou_houjou'] or ''
    field_hash=text_hash(field)
    ranges=boundaries(field,spans(field),decision.get('boundaries',[]))
    ranges=dict.fromkeys(map(tuple,citation_ranges(field,ranges,catalogue)))
    by_ref={(r['citation_key'],r['reference_index']):r['correction_reason']
            for r in decision.get('references',[])}
    groups=groupby(book['sanshou_houjou_citations'],key=lambda r:r['citation_key'])
    for (start,end),(key,group) in zip(ranges,groups,strict=True):
        require(key==citation_key(case,field_hash,start,end,1),f'A引用順 {case}')
        for i,row in enumerate(group):
            reasons=[r['correction_reason'] for r in decision.get('boundaries',[]) if [start,end] in r['segments']]
            if (key,i) in by_ref:
                reasons.append(by_ref.pop((key,i)))
            expected=list(dict.fromkeys(reasons))
            require(row.get('correction_reasons')==expected if expected else 'correction_reasons' not in row,
                    f'A参照法条の補正理由 {case}/{key}/{i}')
            require(row.keys()-{'correction_reasons'}=={'citation_key','reference_index','layer_1_cited_law','layer_2_version_qualifier','layer_3_provision','source_text'}
                    and type(row['reference_index']) is int and row['reference_index']==i and
                    row['layer_1_cited_law']['citation_text']==field[start:end],f'A引用原文・番号 {case}')
            validate(row)
            excerpts = row['source_text']
            require(excerpts.keys()=={'law_designation','qualifier','provision'},f'原文の区分 {case}')
            for parts in excerpts.values():
                require(isinstance(parts,list),f'原文の配列 {case}')
                offset = start
                for part in parts:
                    i = field.find(part,offset,end)
                    require(part and i>=0,f'原文の抜粋 {case}')
                    offset = i+len(part)
            for layer in [row['layer_1_cited_law'],*(row['layer_2_version_qualifier'] or {}).get('qualifying_laws',[])]:
                if layer['law_key']:
                    yield tuple(layer['law_key'])

    require(not by_ref and 'sanshou_houjou_correction_reasons' not in book,f'A参照法条の補正理由 {case}')


def check_projection(internal, published):
    for original, wire in zip(internal,published,strict=True):
        expected=deepcopy(original)
        for citation in expected['court_a_website']['sanshou_houjou_citations']:
            first=citation['layer_1_cited_law']
            name=first.pop('law_designation')
            if first['law_key'] is None and all(part!=name for part in citation['source_text']['law_designation']):
                first['resolved_law_designation']=name
        for item in (expected['court_b_rdf'] or {}).get('law_references',[]):
            item.pop('rdf_count')
        require(expected==wire,f"配布項目が不一致 {original['hanrei_id']}")


def check_source(case,item,rules):
    sid=item['source_id']
    row=source(case.zfill(6),item['reflaw'],item['rdf_count'],item['base_law_key'])
    require(item.get('reflawCore',item['reflaw'])==item['reflaw'],'reflawCore の不一致')
    scope=base_scope(row)
    require(item.get('base_provision_scope')==scope and ('base_provision_scope' in item)==bool(scope),
            f'B基礎区分不一致 {sid}')
    require(set(item)-{'reflawCore','base_provision_scope'}=={'source_id','reflaw','rdf_count','base_law_key','base_provision'}
            and row['source_id']==sid,f'B出典不一致 {case} {sid}')
    parts=[row['article'],row['paragraph'],row['item']]
    provision=[part.replace('-','_') if part else None for part in parts]
    if parts[1] and not re.fullmatch('[1-9][0-9]*',parts[1]):
        provision=None
    require(switched(row,{})[1]==provision,f'B基礎値の正規化不一致 {sid}')
    require(item['base_provision']==(None if provision==[None,None,None] else provision),
            f'B基礎条項不一致 {sid}')
    switched(row,rules)
    return row


def check_catalogue(laws,used,paths,links):
    require([tuple(r['law_key']) for r in laws]==sorted(used),'カタログの範囲・順序が不一致')
    main={k for ns,k in used if ns=='NDL_LAW_INDEX'}
    actual={}
    with closing(read_db(paths['ndl'])) as ndl:
        for key,title,num,url in ndl.execute('select ndl_law_id,title_raw,law_number_raw,detail_url_raw from result_row'):
            if key in main:
                actual['NDL_LAW_INDEX',key]=(title,num,url)
    for key,value in json_file(paths['early']).items():
        actual['NDL_LAW_INDEX_EARLY_MEIJI',key]=value
    targets={}
    for provider,document,key in links:
        if key in main:
            require((provider,key) not in targets,'X対応の重複')
            targets[provider,key]=document
    _,articles=read_articles(paths)
    for row in laws:
        ns,key=row['law_key']
        title,num,_=actual[ns,key]
        base='https://hourei.ndl.go.jp/' if ns=='NDL_LAW_INDEX' else 'https://dajokan.ndl.go.jp/'
        url=base+'#/detail?lawId='+key
        x=targets.get(('egov',key))
        y=targets.get(('nagoya',key))
        dbpedia,wikipedia=articles.get(x,(None,None))
        require(row==dict(law_key=[ns,key],ndl_law_name=title or None,ndl_law_number=num or None,ndl_law_index_url=url,
                egov_law_id=x,egov_law_url='https://laws.e-gov.go.jp/law/'+x if x else None,
                nagoya_law_database_url='https://jahis.law.nagoya-u.ac.jp/lawdb/l/'+y if y else None,
                dbpedia_url=dbpedia,wikipedia_url=wikipedia),f'カタログの値 {key}')
    return {key:actual[key][2] for key in used}



COURT_B_KEYS = frozenset({
    'id', 'case_numbers', 'law_references',
    'judges', 'separate_opinions',
    'overrules', 'overruled_by', 'overrules_other_cases',
    'cited_cases', 'cited_by',
    'same_court_appeal_targets', 'same_court_appealed_by',
})
ARTICLE_KEYS = frozenset({'label', 'uri', 'wikipedia_url'})


def _check_sorted_case_ids(values, self_id, label):
    require(isinstance(values, list), f'{label}が配列ではありません')
    prev = -1
    for item in values:
        require(isinstance(item, str) and item.isdigit() and item == str(int(item)),
                f'{label}のhanrei_id形式が不正 {item}')
        num = int(item)
        require(num > prev, f'{label}の順序または重複が不正 {item}')
        require(item != self_id, f'{label}に自己参照があります {self_id}')
        prev = num


def check_b_extras(b_records):
    b_ids = set(b_records)
    for case, b in b_records.items():
        require(set(b) == COURT_B_KEYS, f'Bメタデータの項目構成が不正 {case}')
        for cn in b['case_numbers']:
            require(isinstance(cn, dict) and set(cn) == {'casenumber', 'sameAs', 'seeAlso'},
                    f'case_numbersの項目構成が不正 {case}')
            for group in ('sameAs', 'seeAlso'):
                require(isinstance(cn[group], list), f'case_numbers.{group}が配列ではありません {case}')
                for art in cn[group]:
                    require(isinstance(art, dict) and set(art) == ARTICLE_KEYS
                            and all(isinstance(art[k], str) and art[k] != '' for k in ARTICLE_KEYS),
                            f'case_numbers.{group}の要素が不正 {case}')
        judges = b['judges']
        require(isinstance(judges, list), f'裁判官が配列ではありません {case}')
        seen_judges = set()
        for j in judges:
            require(isinstance(j, dict) and set(j) == {'role', 'name'}
                    and isinstance(j['role'], str) and j['role'] != ''
                    and isinstance(j['name'], str) and j['name'] != '',
                    f'裁判官の形式が不正 {case}')
            pair = (j['role'], j['name'])
            require(pair not in seen_judges, f'裁判官が重複しています {case}')
            seen_judges.add(pair)
        opinions = b['separate_opinions']
        require(isinstance(opinions, list), f'個別意見が配列ではありません {case}')
        for op in opinions:
            require(isinstance(op, dict) and set(op) == {'kind', 'authors', 'concurred_by'}
                    and isinstance(op['kind'], str) and op['kind'] != ''
                    and isinstance(op['authors'], list) and len(op['authors']) >= 1
                    and isinstance(op['concurred_by'], list),
                    f'個別意見の形式が不正 {case}')
            for field in ('authors', 'concurred_by'):
                names = op[field]
                require(all(isinstance(n, str) and n != '' for n in names)
                        and len(set(names)) == len(names),
                        f'個別意見の裁判官名が不正 {case}/{field}')
        for field in ('overrules', 'overruled_by', 'cited_cases', 'cited_by',
                      'same_court_appeal_targets', 'same_court_appealed_by'):
            _check_sorted_case_ids(b[field], case, f'{case}/{field}')
            require(set(b[field]) <= b_ids, f'{case}/{field}に未収録の参照先があります')
        other = b['overrules_other_cases']
        require(isinstance(other, list) and all(isinstance(x, str) and x != '' for x in other)
                and other == sorted(set(other)),
                f'overrules_other_casesが不正 {case}')

    for case, b in b_records.items():
        for target in b['overrules']:
            require(case in b_records[target]['overruled_by'], f'判例変更の双方向不一致 {case} -> {target}')
        for src in b['overruled_by']:
            require(case in b_records[src]['overrules'], f'判例変更の双方向不一致 {src} -> {case}')
        for target in b['same_court_appeal_targets']:
            require(case in b_records[target]['same_court_appealed_by'], f'不服申立ての双方向不一致 {case} -> {target}')
        for src in b['same_court_appealed_by']:
            require(case in b_records[src]['same_court_appeal_targets'], f'不服申立ての双方向不一致 {src} -> {case}')
        for target in b['cited_cases']:
            require(case in b_records[target]['cited_by'], f'判例参照の双方向不一致 {case} -> {target}')
        for src in b['cited_by']:
            require(case in b_records[src]['cited_cases'], f'判例参照の双方向不一致 {src} -> {case}')


def check_cases(body,paths,rules,links):
    with closing(read_db(paths["ndl"])) as ndl:
        catalogue=read_catalogue(ndl,json_file(paths["aliases"]))
    selection=read_manifest(paths['selection'])
    commentaries=read_commentary_publications(paths['commentary_publications'],{str(n) for n in selection})
    corrections=decisions(json_file(paths['a']))
    used=set()
    variable={}
    b_records={}
    pdfs={}
    with closing(read_db(paths['cases'])) as db:
        texts=dict(db.execute("select hanrei_id,raw_text from case_detail_field where canonical_field_key='sanshou_houjou'"))
        for cid,url in db.execute('''select d.hanrei_id,l.href_canonical from case_detail_field d
            join case_detail_field_link l using(field_id) where d.canonical_field_key='zenbun'
            and l.link_kind='pdf' and l.href_canonical<>'' order by d.hanrei_id,d.source_order,l.link_ordinal'''):
            bucket=pdfs.setdefault(str(cid),[])
            if url not in bucket:
                bucket.append(url)
    for number,record in zip(sorted(selection),body['cases'],strict=True):
        case=str(number)
        a,b=record['court_a_website'],record['court_b_rdf']
        require(record['hanrei_id']==case and a['sanshou_houjou']==texts.get(number),f'事件順・原文 {case}')
        require(a.get('zenbun_urls')==pdfs.get(case,[]),f'PDF URL不一致 {case}')
        require(record.get('commentary_publications')==commentaries.get(case,[]),f'判例解説目次不一致 {case}')
        used.update(check_a(case,a,corrections.pop(case,{}),catalogue))
        if b is None:
            continue
        require(b['id']==case.zfill(6),f'B文書ID {case}')
        b_records[case]=b
        previous=''
        for item in b['law_references']:
            sid=item['source_id']
            require(previous<sid,f'B出典順 {case}')
            previous=sid
            row=check_source(case,item,rules)
            if sid in rules:
                variable[sid]=row
            for value in (item['base_law_key'],rules.get(sid,{}).get('law_key')):
                if value:
                    used.add(tuple(value))
    check_b_extras(b_records)
    require(not corrections and variable.keys()==rules.keys(),'適用先のない補正')
    return variable,check_catalogue(body['law_catalog'],used,paths,links)


def active_ids(rules, disabled):
    memo={}

    def active(key):
        if key not in memo:
            rule=rules[key]
            memo[key]=rule['correction_reason'] not in disabled and all(
                active(child) for child in rule.get('requires_correction_source_ids',[]))
        return memo[key]

    return {key for key in rules if active(key)}


def effective_b(item, rule, active):
    applied=rule if item['source_id'] in active else None
    current=item['base_law_key']
    address=item['base_provision']
    if address is None and '_' not in item['reflaw']:
        address=[None,None,None]
    if applied:
        current=applied.get('corrected_law_key',current)
        address=applied.get('corrected_provision',address)
    return current,address,bool(applied and applied.get('provision_limited')), bool(
        applied and 'corrected_law_key' in applied and current is None)


def reason_order(rows):
    reasons=sorted({row['correction_reason'] for row in rows})
    require(reasons and set(reasons)<=REASONS,'Bの補正理由が不正です')
    return reasons


def forward_b(sid,case,law,addr,limited=False,scope=None):
    path=[{tag:{'Num':v}} for tag,v in zip(('Article','Paragraph','Item'),addr or ()) if v is not None]
    if scope=='supplementary':
        path.insert(0,{'SupplProvision':{}})
    location={'path':path} if path else None
    if limited:
        location['limited']=True
    if scope=='unconfirmed':
        location={'scope':scope}
    return 'B',sid,int(case),*(law or (None,None)),location


def reverse_b(sid,case,law_key,address,limited=False,scope=None):
    if scope=='unconfirmed':
        return 'B',sid,int(case),*law_key,None,None
    a,p,i=address or (None,None,None)
    loc=None
    if a is not None:
        loc={'path':[{'Article':{'Num':a}}]}
        if p is not None:
            loc['path'].append({'Paragraph':{'Num':p}})
        if i is not None:
            loc['path'].append({'Item':{'Num':i}})
        if limited:
            loc['limited']=True
        if scope=='supplementary':
            loc['path']=[{'SupplProvision':{}}]+loc['path']
    return 'B',sid,int(case),*law_key,idx.canonical(loc),None if scope else a


def forward_rows(cases,variable,view):
    for row in cases:
        case=row['hanrei_id']
        if 'A' in view:
            for ref in row['court_a_website']['sanshou_houjou_citations']:
                key=ref['layer_1_cited_law']['law_key']
                if key:
                    yield 'A',ref['citation_key']+'-'+str(ref['reference_index']),int(case),*key,ref['layer_3_provision']
        if 'B' in view and row['court_b_rdf']:
            for item in row['court_b_rdf']['law_references']:
                sid=item['source_id']
                if sid not in variable:
                    yield forward_b(sid,case,item['base_law_key'],item['base_provision'],scope=item.get('base_provision_scope'))


def reverse_rows(db,variable,view):
    if 'A' in view:
        for case,key,number,first,third in db.execute(
                'select hanrei_id,citation_key,reference_index,layer_1_cited_law,layer_3_provision from court_a_reference'):
            law_key=json.loads(first)['law_key']
            if not law_key:
                continue
            loc=json.loads(third)
            yield 'A',key+'-'+str(number),int(case),*law_key,idx.canonical(loc),None
    if 'B' in view:
        for case,sid,value in db.execute('select hanrei_id,source_id,payload from court_b_reference'):
            if sid not in variable:
                item=json.loads(value)
                law_key,address,_,_=effective_b(item,None,set())
                if law_key:
                    yield reverse_b(sid,case,law_key,address,scope=item.get('base_provision_scope'))


def compare_index(forward,reverse,large=False):
    with closing(sqlite3.connect(':memory:')) as db:
        idx.create(db)
        db.executemany('insert into linked values (?,?,?,?,?,?,?)',reverse)
        if large:
            for scope,part in [('law',''),('article','article,'),('address','address,')]:
                db.execute(f'create index i_{scope} on linked(ns,law,{part}hanrei_id,origin,sid)')
        return idx.compare(db,idx.memberships(forward))


def counts(stats):
    return {scope:stats[scope].get('members',0) for scope in ('law','article','address')}


def view_counts(a,b,variable):
    return {view:{k:(a[k] if 'A' in view else 0)+(b[k]+variable[k] if 'B' in view else 0)
                  for k in a} for view in ('none','A','B','AB')}


def compare_switches(body,db,variable,report):
    expected_rules={r['source_id']:r for r in body['court_b_corrections']}
    rows=[json.loads(v) for v, in db.execute('select payload from court_b_correction')]
    rules=bind_rules(rows)
    reasons=reason_order(rows)
    refs={k:(c,json.loads(p)) for k,c,p in db.execute(
        'select source_id,hanrei_id,court_b_reference.payload from court_b_reference join court_b_correction using(source_id)')}
    require(refs.keys()==variable.keys()==rules.keys()==expected_rules.keys(),'Bの補正出典が不一致')
    def full(view,forward=(),reverse=()):
        return compare_index(chain(forward_rows(body['cases'],variable,view),forward),
                             chain(reverse_rows(db,variable,view),reverse),large=True)
    static={view:full(view) for view in ('none','A','B','AB')}
    a,b=counts(static['A']),counts(static['B'])
    result=dict(reasons=Counter(r['correction_reason'] for r in rows),fixed=static)
    masks=1<<len(reasons)
    with (report/'masks.csv').open('x',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['mask','enabled_reasons','active','projection_sha256']+
                        [view+'_'+key for view in static for key in a])
        for mask in range(masks):
            enabled={r for bit,r in enumerate(reasons) if mask & (1<<bit)}
            selected=active_rules(rows,enabled)
            active=active_ids(expected_rules,set(reasons)-enabled)
            require(selected.keys()==active,f'有効な補正の不一致 {mask}')
            values={}
            forward=[]
            reverse=[]
            for sid,row in variable.items():
                value=switched(row,selected)
                case,item=refs[sid]
                wanted=effective_b(item,expected_rules[sid],active)
                require(value==wanted[:3],f'補正値不一致 {mask} {sid}')
                scope=base_scope(row) if value[0]==[row['baseline_namespace'],row['baseline_ndl']] else None
                expected_scope=item.get('base_provision_scope') if wanted[0]==item['base_law_key'] else None
                require(scope==expected_scope,f'区分不一致 {mask} {sid}')
                values[sid]=(*value,scope)
                forward.append(forward_b(sid,row['hanrei_id'],*value,scope))
                if wanted[0]:
                    reverse.append(reverse_b(sid,case,*wanted[:3],expected_scope))
            changing=compare_index(forward,reverse)
            views=view_counts(a,b,counts(changing))
            if mask in (0,masks-1):
                endpoint={view:full(view,forward,reverse) if 'B' in view else static[view] for view in static}
                require({view:counts(stats) for view,stats in endpoint.items()}==views,'統合索引の件数が不一致')
                result['all_on' if mask else 'all_off']=endpoint
            writer.writerow([mask,'|'.join(sorted(enabled)),len(active),fingerprint(values)]+
                            [views[view][key] for view in static for key in a])
    return dict(result,masks=masks,evaluations=len(rows)*masks,view_checks=masks*len(static))


INTERMEDIATES=('cases.jsonl','court-b-changes.jsonl','court-a-references.jsonl')


def verify(config,dist,output):
    if output.exists():
        raise FileExistsError(output)
    require(dist.is_dir() and {p.name for p in dist.iterdir()}==set(DIST),'dist の3ファイルが必要です')
    pinned={'receipt':dist.parent/RECEIPT,'spans':checked_spans(dist),
            'inputs':config,'definition':DEFINITION,'release':RELEASE,**{k:dist/k for k in DIST}}
    for name in INTERMEDIATES:
        pinned[name]=dist.parent/SPAN_PATH.parent/name
    start=fingerprints(pinned)
    paths=fixed_inputs(config)
    settings=json_file(RELEASE)
    release_settings(settings,digest(paths['rdf']),digest(paths['commentary_publications']))
    require(not output.resolve().is_relative_to(dist.resolve()),'検証記録はdistの外に保存してください')
    output.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage=Path(tmp)/'report'
        stage.mkdir()
        rebuilt=Path(tmp)/'dist'
        build(config,rebuilt)
        require(start['spans']==digest(rebuilt.parent/SPAN_PATH),'原文位置の再生成不一致')
        for name in (BODY,'manifest.json'):
            require(start[name]==digest(rebuilt/name),f'再生成不一致 {name}')
        body=read_payload(dist,settings)
        rows=sorted(json_file(paths['b']),key=lambda r:r['source_id'])
        rename={'law_key':'corrected_law_key','address':'corrected_provision','limited':'provision_limited'}
        expected=[{rename.get(k,k):v for k,v in rule.items()
                   if k not in {'hanrei_id','document_id','source_sha256'}} for rule in rows]
        require(body['court_b_corrections']==expected,'B正本不一致')
        # SQLite retains the full binding to the source, separately from the release projection.
        work=rebuilt.parent/SPAN_PATH.parent
        for name in INTERMEDIATES:
            require(start[name]==digest(work/name),f'中間値の再生成不一致 {name}')
        internal=list(records(work/'cases.jsonl'))
        check_projection(internal,body['cases'])
        audit={**body,'cases':internal,'court_b_corrections':rows}
        rules=bind_rules(rows)
        links=json_file(Path(tmp)/'data/work/cases/links.json')
        variable,original_urls=check_cases(audit,paths,rules,links)
        with closing(read_db(dist/'jcl.sqlite3')) as db, closing(read_db(rebuilt/'jcl.sqlite3')) as replay:
            check_constraints(db)
            tables=check_database(db,replay,audit,original_urls)
            switches=compare_switches(body,db,variable,stage)
        require(fingerprints(pinned)==start and fixed_inputs(config)==paths,'検査中の差替え')
        summary=dict(status='PASS',data_version=settings['data_version'],sha256=start,
                     inputs=fingerprints(paths),tables=tables,switches=switches,
                     masks_sha256=digest(stage/'masks.csv'))
        save_json(stage/'summary.json',summary)
        stage.rename(output)
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for flag in ('inputs','dist','output'):
        parser.add_argument('--'+flag,type=Path,required=True)
    args=parser.parse_args()
    result=verify(args.inputs,args.dist,args.output)
    print('PASS',result['tables'],result['switches']['masks'],'settings',args.output)
