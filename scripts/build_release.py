"""Build the JCL distribution, verification database and private decision logs."""
import argparse
from collections import defaultdict
from contextlib import closing
import csv
from datetime import date, datetime
import gzip
import io
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

from scripts.export_court_a_snapshot import snapshot_rows
from scripts.prepare_inputs import DEFINITION, RELEASE, fixed_inputs
from src.corrections import REASONS, decisions, fingerprint, text_hash
from src.court_a_generation import complete_designations, references
from src.court_a_raw import read_manifest
from src.court_b_corrections import active_rules, switched
from src.court_b_articles import read_articles
from src.commentary_publications import read_commentary_publications
from src.court_b_sources import base_scope, law_metadata, provider_laws, read_rdf_all, resolved_sources
from src.law_identity import read_catalogue
from src.law_links import resolve, sources
from src.source_inputs import save_json, digest, json_file, read_db, require


CASE_FIELDS = (
    'jiken_bangou',
    'jiken_mei',
    'saiban_nengappi',
    'houtei_mei',
    'saiban_shubetsu',
    'kekka',
    'hanreishuu_tou_kan_gou_pe-ji',
    'genshin_saibansho_mei',
    'genshin_jiken_bangou',
    'genshin_saiban_nengappi',
    'hanji_jikou',
    'saiban_youshi',
)
ERA_RANGES = {
    '昭和': (date(1926,12,25),date(1989,1,7)),
    '平成': (date(1989,1,8),date(2019,4,30)),
    '令和': (date(2019,5,1),date.max),
}
BODY = 'jcl-data.json.gz'
SCHEMA_VERSION = 2
DIST=('jcl-data.json.gz','manifest.json','jcl.sqlite3')
SPAN_FILE='court-a-source-spans.jsonl'
SPAN_PATH=Path('data/work/cases')/SPAN_FILE
WORK=('cases.jsonl',SPAN_FILE,'court-a-changes.jsonl','court-a-references.jsonl',
      'court-b-changes.jsonl','court-b-corrections.jsonl','laws.jsonl','links.json')
RECEIPT='data/work/build.json'


def products(dist,work):
    return {f'{prefix}/{name}':folder/name for prefix,folder,names in (
        ('dist',dist,DIST),('data/work/cases',work,WORK)) for name in names}


def fingerprints(files):
    return {name:digest(path) for name,path in files.items()}


def checked_spans(dist):
    records=json_file(dist.parent/RECEIPT)['products']
    spans=dist.parent/SPAN_PATH
    require(records.get(f'dist/{BODY}')==digest(dist/BODY),'配布JSONが生成記録と不一致')
    require(records.get(SPAN_PATH.as_posix())==digest(spans),'原文位置が生成記録と不一致')
    return spans


def compact(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':'))


def wire_law(key, ndl, egov, nagoya):
    require(len(egov)<=1 and len(nagoya)<=1,f'法令に複数の対応先 {key}')
    title,enactment,url=ndl
    main=key[0]=='NDL_LAW_INDEX'
    host='hourei.ndl.go.jp' if main else 'dajokan.ndl.go.jp'
    require((main or key[0]=='NDL_LAW_INDEX_EARLY_MEIJI')
            and re.fullmatch('[0-9]{10}' if main else '[0-9]{8}',key[1]),f'NDL法令ID {key}')
    detail=urlsplit(url or '')
    require((detail.scheme,detail.netloc,detail.path)==('https',host,'/simple/detail')
            and not detail.fragment
            and parse_qs(detail.query,keep_blank_values=True).get('lawId')==[key[1]],
            f'NDL公式リンク {key}')
    x1=next(iter(egov),None)
    x2=next(iter(nagoya),None)
    return {'law_key':list(key),'ndl_law_name':title or None,'ndl_law_number':enactment or None,'ndl_law_index_url':f'https://{host}/#/detail?lawId={key[1]}',
            'egov_law_id':x1,'egov_law_url':f'https://laws.e-gov.go.jp/law/{x1}' if x1 else None,
            'nagoya_law_database_url':f'https://jahis.law.nagoya-u.ac.jp/lawdb/l/{x2}' if x2 else None}


def law_rows(used, laws, urls, early, links):
    documents=defaultdict(set)
    for (provider,document),key in links.items():
        if ('NDL_LAW_INDEX',key) in used:
            documents[provider,key].add(document)
    for law_key in sorted(used):
        namespace,key=law_key
        if namespace=='NDL_LAW_INDEX':
            yield wire_law(law_key,(*laws[key],urls[key]),documents['egov',key],documents['nagoya',key])
        else:
            yield wire_law(law_key,early[key],set(),set())


def read_sanshou_houjou(db, hanrei_ids):
    texts={}
    for case,text in db.execute("select hanrei_id,raw_text from case_detail_field where canonical_field_key='sanshou_houjou'"):
        case=str(case)
        if case in hanrei_ids:
            require(case not in texts and isinstance(text,str),f'A参照法条欄の重複・形式 {case}')
            texts[case]=text
    return texts


def iso_court_date(original,case):
    parsed=re.fullmatch(r'(昭和|平成|令和)(元|[0-9]+)年([0-9]+)月([0-9]+)日',original or '')
    require(parsed,f'A裁判日の元号表記 {case}: {original}')
    era,year,month,day=parsed.groups()
    start,end=ERA_RANGES[era]
    result=date(start.year-1+(1 if year=='元' else int(year)),int(month),int(day))
    require(start<=result<=end,f'A裁判日の元号期間外 {case}: {original}')
    return result.isoformat()


def attach_reasons(rows, positions, decision):
    boundaries = {tuple(span): rule['correction_reason']
                  for rule in decision.get('boundaries', []) for span in rule['segments']}
    content = {(rule['citation_key'], rule['reference_index']): rule['correction_reason']
               for rule in decision.get('references', [])}
    for row, position in zip(rows, positions, strict=True):
        reasons = (boundaries.get(tuple(position['citation_span'])),
                   content.get((row['citation_key'], row['reference_index'])))
        if any(reasons):
            row['correction_reasons'] = list(dict.fromkeys(filter(None, reasons)))


def add_resolved_designation(ref):
    law = ref['layer_1_cited_law']
    name = law['law_designation']
    if law['law_key'] is None and name not in ref['source_text']['law_designation']:
        law['resolved_law_designation'] = name


def public_case(case):
    for ref in case['court_a_website']['sanshou_houjou_citations']:
        add_resolved_designation(ref)
        del ref['layer_1_cited_law']['law_designation']
    for source in (case['court_b_rdf'] or {}).get('law_references', []):
        del source['rdf_count']
    return case


def apply_dates(case,metadata,dates):
    reviewed={}
    for field,rule in dates.items():
        original=metadata[field]
        result=rule['correction_basis']
        unresolved=result=='unresolved_date_conflict'
        if unresolved:
            baseline=fingerprint({key:metadata[key] for key in ('saiban_nengappi','genshin_saiban_nengappi')})
        else:
            baseline=text_hash(original) if original else None
        require(original and baseline==rule['before_sha256'],f'日付原文が変更 {case}/{field}')
        if unresolved:
            reviewed[field]=dict(correction_basis=result)
        else:
            value=rule['date_wareki']
            iso=iso_court_date(value,case)
            require(iso!=metadata[field+'_iso'],f'補正前後が同日 {case}')
            reviewed[field]=dict(date_wareki=value,date_iso=iso,correction_basis=result)

    def effective(field):
        if field in reviewed:
            return reviewed[field].get('date_iso')
        return metadata[field+'_iso']

    upper=effective('saiban_nengappi')
    lower=effective('genshin_saiban_nengappi')
    require(not upper or not lower or lower<=upper,f'裁判日の逆転を再確認 {case}')
    if reviewed:
        metadata['date_corrections']=reviewed


def read_a_cases(path, hanrei_ids):
    fields=defaultdict(dict)
    pdfs={}
    with closing(read_db(path)) as db:
        urls={str(case):url for case,url in db.execute('select hanrei_id,source_url from source_snapshot')}
        require(urls.keys()==hanrei_ids,'A原始SQLiteと選択表のhanrei_idの範囲が不一致')
        known_fields=set(CASE_FIELDS)
        for case,key,value in db.execute('select hanrei_id,canonical_field_key,canonical_text from case_detail_field'):
            case=str(case)
            if key in known_fields:
                require(key not in fields[case],f'A書誌の欄が重複 {case}/{key}')
                fields[case][key]=value or None
        for cid,url in db.execute('''select d.hanrei_id,l.href_canonical from case_detail_field d
            join case_detail_field_link l using(field_id) where d.canonical_field_key='zenbun'
            and l.link_kind='pdf' and l.href_canonical<>'' order by d.hanrei_id,d.source_order,l.link_ordinal'''):
            bucket=pdfs.setdefault(str(cid),[])
            if url not in bucket:
                bucket.append(url)
        texts=read_sanshou_houjou(db,hanrei_ids)
    content={}
    for case,url in urls.items():
        data={name:fields[case].get(name) for name in CASE_FIELDS}
        data['saiban_nengappi_iso']=iso_court_date(data['saiban_nengappi'],case)
        lower=data['genshin_saiban_nengappi']
        data['genshin_saiban_nengappi_iso']=iso_court_date(lower,case) if lower else None
        data['detail_url']=url
        data['zenbun_urls']=pdfs.get(case,[])
        data['sanshou_houjou']=texts.get(case)
        content[case]=data
    return content


def egov_laws(egov):
    with ZipFile(egov) as z, z.open('all_law_list.csv') as f:
        for row in csv.DictReader(io.TextIOWrapper(f,encoding='utf-8-sig')):
            yield row['法令ID'],row['法令名'],row['法令番号']


def store_a_reference(db,case,position,row):
    qualifier=row['layer_2_version_qualifier']
    if qualifier is not None:
        qualifier={k:v for k,v in qualifier.items() if k!='qualifier_span_in_fragment'}
    db.execute('insert into court_a_reference values (?,?,?,?,?,?,?,?,?)',
               (case,row['citation_key'],row['reference_index'],compact(row['layer_1_cited_law']),
                compact(qualifier),compact(row['layer_3_provision']),compact(row['source_text']),
                compact(row.get('correction_reasons')),position))


def case_output(db):
    for key,metadata,doc,commentaries in db.execute('select hanrei_id,a_metadata,b_metadata,commentary_publications from court_case order by cast(hanrei_id as integer)'):
        a=json.loads(metadata)
        a['sanshou_houjou_citations']=[dict(citation_key=k,reference_index=i,layer_1_cited_law=json.loads(l1),layer_2_version_qualifier=json.loads(l2),layer_3_provision=json.loads(l3),source_text=json.loads(source),
                          **({'correction_reasons':json.loads(reasons)} if reasons!='null' else {}))
                     for k,i,l1,l2,l3,source,reasons in db.execute('''select citation_key,reference_index,layer_1_cited_law,layer_2_version_qualifier,layer_3_provision,source_text,correction_reasons from court_a_reference
                       where hanrei_id=? order by source_position,reference_index''',(key,))]
        b=None if doc is None else json.loads(doc)
        if b is not None:
            b['law_references']=[
                json.loads(item) for item, in db.execute('select payload from court_b_reference where hanrei_id=? order by source_id',(key,))]
        yield {'hanrei_id':key,'court_a_website':a,'court_b_rdf':b,'commentary_publications':json.loads(commentaries)}


def write_release_files(output,version,tag,published,sources,laws,cases,corrections):
    raw_size=0
    with (output/BODY).open('wb') as file, gzip.GzipFile(filename='',mode='wb',compresslevel=6,fileobj=file,mtime=0) as wire:
        def put(text):
            nonlocal raw_size
            block=text.encode('utf-8')
            raw_size+=wire.write(block)

        put(f'{{"schema_version":{SCHEMA_VERSION},"data_version":{version}')
        for name,records in (('sources',sources),('law_catalog',laws),('cases',cases),('court_b_corrections',corrections)):
            put(f',"{name}":[')
            for index,item in enumerate(records):
                if index:
                    put(',')
                put(compact(item))
            put(']')
        put('}\n')
    body=output/BODY
    manifest={'schema_version':SCHEMA_VERSION,'data_version':version,'release_tag':tag,'published_at':published,
              'payload':{'file':BODY,'gzip_bytes':body.stat().st_size,'json_bytes':raw_size,'sha256':digest(body)}}
    (output/'manifest.json').write_bytes((compact(manifest)+'\n').encode('utf-8'))


def public_correction(rule):
    fields={'source_id':'source_id','correction_reason':'correction_reason',
            'law_key':'corrected_law_key','address':'corrected_provision',
            'limited':'provision_limited','requires_correction_source_ids':'requires_correction_source_ids'}
    return {name:rule[key] for key,name in fields.items() if key in rule}


def store_b(db, folder, refs, core, laws, rules, collect):
    with (folder/'court-b-changes.jsonl').open('x',encoding='utf8',newline='\n') as log:
        for row in resolved_sources(refs,laws,rules):
            key=row['source_id']
            base=[row['baseline_namespace'],row['baseline_ndl']] if row['baseline_ndl'] else None
            collect(base)
            collect(row['law_key'])
            before=switched(row,{})
            provision=before[1]
            ref=dict(source_id=key,reflaw=row['raw'],rdf_count=row['rdf_count'],
                     base_law_key=base,base_provision=None if provision==[None,None,None] else provision)
            scope=base_scope(row)
            if scope:
                ref['base_provision_scope']=scope
            if (int(row['hanrei_id']),row['raw']) in core:
                ref['reflawCore']=row['raw']
            db.execute('insert into court_b_reference values (?,?,?)',
                       (row['hanrei_id'],key,compact(ref)))
            if key in rules:
                after=(row['law_key'],row['address'],row['limited'])
                require(before!=after,'Redundant Court B correction')
                log.write(compact(dict(hanrei_id=row['hanrei_id'],source_id=key,
                                       correction_reason=rules[key]['correction_reason'],
                                       before=before,after=after))+'\n')
    with (folder/'court-b-corrections.jsonl').open('x',encoding='utf8',newline='\n') as out:
        for key in sorted(rules):
            payload=compact(rules[key])
            db.execute('insert into court_b_correction values (?,?)',(key,payload))
            out.write(payload+'\n')


def release_settings(settings,rdf_hash,commentary_hash):
    version=settings['data_version']
    stamp=settings['published_at']
    require(type(version) is int and version>0,'Invalid data version')
    tag=settings.get('release_tag')
    require(isinstance(tag,str) and re.fullmatch(r'v(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}',tag),
            'Invalid release tag')
    require(isinstance(stamp,str) and stamp.endswith('Z'),'Expected UTC timestamp')
    datetime.strptime(stamp,'%Y-%m-%dT%H:%M:%SZ')
    require(settings['rdf_sha256']==rdf_hash,'RDF source version mismatch')
    require(settings.get('commentary_publications_sha256')==commentary_hash,'Commentary source version mismatch')
    credits=settings['sources']
    require([r['dataset_id'] for r in credits]==['COURT_A','COURT_B','caseinfo','dbpedia','COMMENTARY_PUBLICATIONS','NDL_LAW_INDEX',
            'NDL_LAW_INDEX_EARLY_MEIJI','X1','X2'],'Missing or unordered sources')
    return version,tag,stamp,credits


def records(path):
    with path.open('rb') as stream:
        yield from map(json.loads,stream)


def build(config,output):
    work=output.parent/'data/work/cases'
    require(output.resolve() not in work.resolve().parents,'Output overlaps work directory')
    for folder in (output,work):
        require(not folder.is_symlink() and (not folder.exists() or
                (folder.is_dir() and not any(folder.iterdir()))),f'ビルド出力先を空にしてください: {folder}')
    record=output.parent/RECEIPT
    require(not record.exists(),'生成記録が既に存在します')
    paths=fixed_inputs(config)
    local=json_file(config)
    receipt=dict(definition_sha256=digest(DEFINITION),reimport=local['cases']['reimport'],
                 inputs={key:item['sha256'] for key,item in sorted(local.items())})
    version,tag,stamp,credits=release_settings(json_file(RELEASE),digest(paths['rdf']),digest(paths['commentary_publications']))
    articles,law_links=read_articles(paths)
    pins=read_manifest(paths['selection'])
    with closing(read_db(paths['cases'])) as db:
        actual={i:(h,n) for i,h,n in db.execute('select hanrei_id,source_sha256,byte_size from source_snapshot')}
    require(actual==pins,'Wrong court source snapshot')
    cases=read_a_cases(paths['cases'],set(map(str,pins)))
    pending=decisions(json_file(paths['a']))
    with closing(read_db(paths['ndl'])) as ndl:
        catalogue=read_catalogue(ndl,json_file(paths['aliases']))
        catalogue.index_titles(ndl)
        urls=dict(ndl.execute('select ndl_law_id,detail_url_raw from result_row'))
    catalogue.index_designations(json_file(paths['designations']))
    links=resolve(catalogue,sources(paths['egov'],paths['nagoya']),json_file(paths['links']))
    egov=list(egov_laws(paths['egov']))
    catalogue.index_successors(egov)
    early=json_file(paths['early'])
    entries={}
    case_ints=set(map(int,cases))
    with gzip.open(paths['rdf']) as file:
        docs,refs,core,numbers,rdf_extras=read_rdf_all(law_metadata(file,entries),case_ints)
    commentaries=read_commentary_publications(paths['commentary_publications'],set(cases))
    xml={code:(title,number) for code,title,number in egov}
    laws=provider_laws(refs,entries,catalogue,xml,early)
    rules=active_rules(json_file(paths['b']), REASONS)

    used=set()

    def collect(law_key):
        if law_key:
            namespace,key=law_key
            require((namespace=='NDL_LAW_INDEX' and key in catalogue.laws)
                    or (namespace=='NDL_LAW_INDEX_EARLY_MEIJI' and key in early),'Unknown law')
            used.add(tuple(law_key))

    output.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp, closing(sqlite3.connect(':memory:')) as db:
        stage=Path(tmp)/'cases'
        stage.mkdir()
        db.executescript("""
            pragma foreign_keys=on;
            create table court_case(hanrei_id text primary key,a_metadata text not null check(json_valid(a_metadata)),
                b_metadata text check(b_metadata is null or json_valid(b_metadata)),
                commentary_publications text not null check(json_valid(commentary_publications))) without rowid;
            create table court_a_reference(hanrei_id text references court_case,citation_key text not null,
                reference_index integer not null,layer_1_cited_law text not null check(json_valid(layer_1_cited_law)),
                layer_2_version_qualifier text not null check(json_valid(layer_2_version_qualifier)),layer_3_provision text not null check(json_valid(layer_3_provision)),
                source_text text not null check(json_valid(source_text)),
                correction_reasons text not null check(json_valid(correction_reasons)),
                source_position integer not null,primary key(hanrei_id,source_position),
                unique(citation_key,reference_index)) without rowid;
            create table court_b_reference(hanrei_id text references court_case,source_id text unique,
                payload text not null check(json_valid(payload)),primary key(hanrei_id,source_id)) without rowid;
            create table court_b_correction(source_id text primary key references court_b_reference(source_id),
                payload text not null check(json_valid(payload))) without rowid;
            create table law(ndl_namespace text,ndl_law_id text,ndl_law_name text,ndl_law_number text,
                ndl_law_index_url text not null,ndl_law_index_normal_url text not null,
                egov_law_id text,egov_law_url text,nagoya_law_database_url text,
                dbpedia_url text,wikipedia_url text,
                primary key(ndl_namespace,ndl_law_id)) without rowid;
        """)
        (stage/'links.json').write_text(json.dumps([[p,k,v] for (p,k),v in sorted(links.items())]),encoding='utf8')
        with (
            (stage/'court-a-changes.jsonl').open('x',encoding='utf8',newline='\n') as log,
            (stage/SPAN_FILE).open('x',encoding='utf8',newline='\n') as coordinates,
        ):
            for case,metadata in cases.items():
                document=None
                if int(case) in docs:
                    attached=[articles[n] for n in numbers.get(int(case),[]) if n in articles]
                    document=compact(dict(id=case.zfill(6),case_numbers=attached,**rdf_extras[int(case)]))
                decision=pending.pop(case,{})
                apply_dates(case,metadata,decision.get('date_corrections',{}))
                history=[]
                positions=[]
                rows=references(case,metadata['sanshou_houjou'],catalogue,
                                decision if 'field_sha256' in decision else None,
                                decision_date=metadata['saiban_nengappi_iso'],history=history,positions=positions)
                complete_designations(rows)
                attach_reasons(rows, positions, decision)
                db.execute('insert into court_case values (?,?,?,?)',(case,compact(metadata),document,compact(commentaries.get(case,[]))))
                for spans in positions:
                    coordinates.write(compact(spans)+'\n')
                for event in history:
                    log.write(compact(dict(hanrei_id=case,field_sha256=decision['field_sha256'],**event))+'\n')
                for position,row in enumerate(rows):
                    for law in [row['layer_1_cited_law'],*(row['layer_2_version_qualifier'] or {}).get('qualifying_laws',[])]:
                        collect(law['law_key'])
                    store_a_reference(db,case,position,row)
        require(not pending,'Unused decision')
        store_b(db,stage,refs,core,laws,rules,collect)
        with (stage/'laws.jsonl').open('x',encoding='utf8',newline='\n') as out:
            for law in law_rows(used,catalogue.laws,urls,early,links):
                law['dbpedia_url'],law['wikipedia_url']=law_links.get(law['egov_law_id'],(None,None))
                namespace,key=law['law_key']
                original=urls[key] if namespace=='NDL_LAW_INDEX' else early[key][2]
                db.execute('insert into law values (?,?,?,?,?,?,?,?,?,?,?)',
                           (namespace,key,law['ndl_law_name'],law['ndl_law_number'],original,law['ndl_law_index_url'],
                            law['egov_law_id'],law['egov_law_url'],law['nagoya_law_database_url'],
                            law['dbpedia_url'],law['wikipedia_url']))
                out.write(compact(law)+'\n')
        with (stage/'cases.jsonl').open('x',encoding='utf8',newline='\n') as private, \
             (stage/'court-a-references.jsonl').open('x',encoding='utf8',newline='\n') as public:
            for case in case_output(db):
                private.write(compact(case)+'\n')
                for row in snapshot_rows({'cases':[case]}):
                    public.write(compact(row)+'\n')
        db.commit()
        dist=Path(tmp)/'dist'
        dist.mkdir()
        with closing(sqlite3.connect(dist/'jcl.sqlite3')) as stored:
            db.backup(stored)
        write_release_files(dist,version,tag,stamp,credits,records(stage/'laws.jsonl'),
                            (public_case(case) for case in records(stage/'cases.jsonl')),
                            (public_correction(rule) for rule in records(stage/'court-b-corrections.jsonl')))
        receipt["products"]=fingerprints(products(dist,stage))
        work.parent.mkdir(parents=True,exist_ok=True)
        for source,target in ((stage,work),(dist,output)):
            if target.exists():
                target.rmdir()
            source.rename(target)
        save_json(record,receipt)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inputs',type=Path,required=True)
    parser.add_argument('--output',type=Path,default=Path('dist'))
    args=parser.parse_args()
    build(args.inputs,args.output.absolute())
