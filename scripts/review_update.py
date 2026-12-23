"""Compare two JCL review snapshots and prepare a private decision sheet."""
import argparse
from collections import defaultdict
from contextlib import closing
import gzip
from itertools import groupby
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from scripts.build_release import SPAN_FILE, add_resolved_designation, egov_laws
from scripts.freeze_baseline import check, input_paths
from src.court_a_raw import read_manifest
from src.court_b_sources import law_metadata, read_rdf
from src.excel_rows import original
from src.law_links import sources
from src.court_b_corrections import effective_reference
from src.source_inputs import json_file, read_db, require
from src.update_review import Review, differences

MAIN='NDL_LAW_INDEX'
EARLY='NDL_LAW_INDEX_EARLY_MEIJI'


def rows(path):
    with path.open('rb') as stream:
        yield from map(json.loads,stream)


def unique(pairs):
    result={}
    for key,value in pairs:
        require(key not in result,f'審査キーの重複 {key}')
        result[key]=value
    return result


def ordered_pairs(old,new):
    """Outer join strictly ordered streams without retaining the two databases."""
    a,b=next(old,None),next(new,None)
    previous=None
    while a or b:
        key=min(x[0] for x in (a,b) if x)
        require(previous is None or previous<key,f'重複または順序違反 {key}')
        left=a and a[0]==key
        right=b and b[0]==key
        yield key,a[1] if left else None,b[1] if right else None
        if left:
            a=next(old,None)
        if right:
            b=next(new,None)
        previous=key


def ndl_value(row):
    if not row:
        return None,None
    item=dict(row)
    position=[item.pop(k) for k in ('page_no','row_position','display_ordinal')]
    item['visible_row_text_raw']=re.sub(r'^\d+件目：\s*','',item['visible_row_text_raw'])
    for name in ('detail_url_raw','all_row_links_json'):
        item[name]=re.sub(r'([?&]current=)\d+',r'\1#',item[name])
    return item,position


def ndl_rows(path):
    with closing(read_db(path)) as db:
        cur=db.execute('select * from result_row order by ndl_law_id')
        names=[x[0] for x in cur.description]
        for row in cur:
            item=dict(zip(names,row))
            yield item.pop('ndl_law_id'),item


def field_rows(path):
    with closing(read_db(path)) as db:
        query="""select d.*,l.link_ordinal,l.href_raw,l.href_canonical,l.anchor_raw_text,
                 l.anchor_canonical_text,l.link_kind from case_detail_field d
                 left join case_detail_field_link l using(field_id)
                 order by d.hanrei_id,d.source_order,l.link_ordinal"""
        cur=db.execute(query)
        names=[x[0] for x in cur.description]
        for key,group in groupby((dict(zip(names,row)) for row in cur),lambda x:x['hanrei_id']):
            yield key,list(group)


class Snapshot:
    def __init__(self,root,pin):
        require(check(root)==pin,'比較元の固定指紋が不一致')
        self.files=json_file(root/'baseline.json')['files']
        self.spec=json_file(root/'config/release-inputs.json')
        self.settings=json_file(root/'config/release.json')
        self.work=root/'data/work/cases'
        record=json_file(root/'data/work/build.json')
        self.paths=input_paths(root,self.spec['inputs'],record['reimport'])
        self.hashes=record['inputs']
        self.selection=read_manifest(self.paths['selection'])
        self.links={(provider,code):law for provider,code,law in json_file(self.work/'links.json')}
        self.laws=unique((tuple(row['law_key']),row) for row in rows(self.work/'laws.jsonl'))

    def metadata(self):
        entries={}
        with gzip.open(self.paths['rdf']) as stream:
            _,refs,_,_=read_rdf(law_metadata(stream,entries),self.selection)
        return entries,{code.split('_')[0] for _,code in refs}

    def x_numbers(self):
        output=defaultdict(list)
        for provider,doc,num in sources(self.paths['egov'],self.paths['nagoya']):
            output[provider,doc].append(num)
        return dict(output)

    def cases(self):
        a=unique((row['hanrei_id'],row) for row in json_file(self.paths['a']))
        changes=defaultdict(list)
        for row in rows(self.work/'court-a-changes.jsonl'):
            changes[row['hanrei_id']].append(row)
        rules=unique((row['source_id'],row) for row in json_file(self.paths['b']))
        applied=unique((row['source_id'],row) for row in rows(self.work/'court-b-changes.jsonl'))
        require(rules.keys()==applied.keys(),'B補正の対応漏れ')
        positions=unique(((row['citation_key'],row['reference_index']),row)
                         for row in rows(self.work/SPAN_FILE))
        pending=set(self.selection)
        for item in rows(self.work/'cases.jsonl'):
            key=item['hanrei_id']
            number=int(key)
            require(number in pending,'選択表と判例が不一致')
            pending.remove(number)
            book=item['court_a_website']
            refs=book.pop('sanshou_houjou_citations')
            field=book['sanshou_houjou'] or ''
            for ref in refs:
                pair=ref['citation_key'],ref['reference_index']
                pos=positions.pop(pair,None)
                require(pos and pos['hanrei_id']==key,f'原文位置が不一致 {key}/{pair}')
                start,end=pos['citation_span']
                require(0<=start<end<=len(field) and all(start<=i<stop<=end
                        for i,stop in pos['law_designation_spans']+pos['qualifier_spans']+pos['provision_spans']),
                        f'原文位置が引用範囲外 {key}/{pair}')
                add_resolved_designation(ref)
                ref['source_position']=dict(
                    citation_span=pos['citation_span'],
                    law_designation_spans=pos['law_designation_spans'],
                    law_designation_text=original(field,pos['law_designation_spans']),
                    qualifier_spans=pos['qualifier_spans'],
                    qualifier_text=original(field,pos['qualifier_spans']),
                    provision_spans=pos['provision_spans'],
                    provision_text=original(field,pos['provision_spans']))
            doc=item['court_b_rdf'] or {}
            sources_b=doc.get('law_references',[])
            for source in sources_b:
                sid=source['source_id']
                rule=rules.pop(sid,None)
                application=applied.pop(sid,None)
                if rule:
                    source['rule']=rule
                    source['application']=application
                source['all_enabled_law_key'],source['all_enabled_provision'],source['limited'] = effective_reference(source,application)
            rdf_extras={k:v for k,v in doc.items() if k not in {'id','case_numbers','law_references'}} or None
            yield number,dict(selection=list(self.selection[number]),a=book,refs=refs,
                              corrections=a.pop(key,None),applications=changes.pop(key,[]),
                              document=doc.get('id'),case_numbers=doc.get('case_numbers'),
                              rdf_extras=rdf_extras,
                              commentary_publications=item.get('commentary_publications',[]),
                              b=sources_b)
        require(not positions,'対応する参照がない原文位置')
        require(not (pending or rules or applied or changes or a),'判例と補正に未照合あり')


def uses(row):
    if not row:
        return
    if 'source_id' in row:
        yield ('provider',row['reflaw'].split('_',1)[0])
        yield ('source',row['source_id'])
        rule=row.get('rule',{})
        for sid in rule.get('requires_correction_source_ids',[]):
            yield ('source',sid)
        for law_key in (row.get('base_law_key'),rule.get('law_key')):
            if law_key:
                yield tuple(law_key)
    else:
        primary=row['layer_1_cited_law'] or {}
        yield ('name',primary.get('law_designation'))
        for layer in [primary,*(row.get('layer_2_version_qualifier') or {}).get('qualifying_laws',[])]:
            if isinstance(layer.get('law_key'),list):
                yield tuple(layer['law_key'])


def compare_case(report,case,old,new,impacts,extra=()):
    ids=list(extra)
    if old is None or new is None:
        ids.append(report.add('事件',case,old,new,'選択された最高裁事件の増減',case,blocked=new is None))
    left,right=old or {},new or {}
    if old and new:
        for field,label in [('selection','A原本'),('a','A書誌・原文'),('corrections','A個別補正'),
                            ('applications','A適用前後'),('document','B文書'),('case_numbers','B事件通称・関連記事'),
                            ('rdf_extras','B裁判官・個別意見・判例関連'),('commentary_publications','判例解説目次')]:
            related=set()
            if field=='applications':
                for entry in left.get(field,[])+right.get(field,[]):
                    for ref in entry.get('before',[]):
                        if isinstance(ref,dict) and 'layer_1_cited_law' in ref:
                            for target in uses(ref):
                                related.update(impacts.get(target,()))
            if left.get(field)!=right.get(field) or related:
                ids.append(report.add(label,case,left.get(field),right.get(field),label+'の比較',case,related))
    for field,label in [('refs','A参照'),('b','B出典')]:
        def keyed(value):
            return unique(((r['citation_key'],r['reference_index']) if field=='refs' else r['source_id'],r)
                          for r in value.get(field,[]))
        a,b=keyed(left),keyed(right)
        if list(a)!=list(b):
            ids.append(report.add(label+'順',case,list(a),list(b),'配列順の相違',case))
        for key in sorted(a.keys()|b.keys()):
            before,after=a.get(key),b.get(key)
            related=set()
            for row in (before,after):
                for target in uses(row):
                    related.update(impacts.get(target,()))
            if before==after and not related:
                continue
            basis='変更資料を参照。適用値は同じ' if before==after else (
                '引用・修飾・条項の原文位置と表記・Layer 1～3' if field=='refs' else '原始コード・reflawCore・RDF重複数・基礎値・補正結果と依存先')
            ids.append(report.add(label,key,before,after,basis,case,related))
    if ids:
        report.join(case,old,new,ids)


def compare_sources(report,old,new):
    impacts=defaultdict(set)
    def changed(key):
        return old.hashes[key]!=new.hashes[key]

    for key,a,b in differences(old.files,new.files):
        report.add('ファイル',key,a,b,'保存ファイルのSHA-256')
    for name,a,b in [('版設定',old.settings,new.settings),('取得範囲',old.spec['scope'],new.spec['scope'])]:
        for key,x,y in differences(a,b):
            report.add(name,key,x,y,name+'の項目差')
    for k in ('early','aliases','designations'):
        if changed(k):
            for key,a,b in differences(json_file(old.paths[k]),json_file(new.paths[k])):
                uid=report.add('明治前期編' if k=='early' else '法令辞書',[k,key],a,b,'入力辞書の値')
                impacts[EARLY if k=='early' else 'name',key].add(uid)
                if k=='aliases':
                    for law in (a or [])+(b or []):
                        impacts[MAIN,law].add(uid)
    if changed('ndl'):
        for key,a,b in ordered_pairs(ndl_rows(old.paths['ndl']),ndl_rows(new.paths['ndl'])):
            if a==b:
                continue
            x,i=ndl_value(a)
            y,j=ndl_value(b)
            if x!=y:
                impacts[MAIN,key].add(report.add('NDL本編',key,a,b,'法令項目・名称・番号・リンク'))
            elif i!=j or a!=b:
                report.add('NDL検索位置',key,a,b,'掲載位置・位置依存の表示。法令項目は不変')
    if changed('rdf'):
        left,used_left=old.metadata()
        right,used_right=new.metadata()
        used=used_left|used_right
        for code,a,b in differences(left,right):
            if code not in used:
                continue
            impacts['provider',code].add(report.add('B法令情報',code,a,b,'RDFの名称・番号・ラベル'))
    if changed('b'):
        def rules(s):
            return unique((x['source_id'],x) for x in json_file(s.paths['b']))
        for sid,a,b in differences(rules(old),rules(new)):
            case=(a or b)['hanrei_id']
            impacts['source',sid].add(report.add('B補正',sid,a,b,'理由・適用値・前提となる補正',case))

    def x_diff(label,x,y):
        for key,a,b in differences(x,y):
            uid=report.add(label,key,a,b,'外部法令とNDLの対応資料')
            provider,code=key
            if provider=='egov':
                impacts['provider',code].add(uid)
            for s in (old,new):
                if key in s.links:
                    impacts[MAIN,s.links[key]].add(uid)

    if changed('egov') or changed('nagoya'):
        left,right=old.x_numbers(),new.x_numbers()
        def numbers(rows):
            return {key:sorted(set(values)) if key[0]=='egov' else values
                    for key,values in rows.items()}
        x_diff('X制定番号',numbers(left),numbers(right))
        for key in sorted(left.keys() & right.keys()):
            if key[0]=='egov' and len(left[key])!=len(right[key]):
                report.add('X1収録行数',key,len(left[key]),len(right[key]),'施行時点別の収録行数')
    if changed('egov'):
        def names(s):
            return {('egov',k):[title,num] for k,title,num in egov_laws(s.paths['egov'])}
        x_diff('X1法令',names(old),names(new))
    if changed('links'):
        def decisions(s):
            return unique(((x['provider'],x['document']),x) for x in json_file(s.paths['links']))
        x_diff('X個別対応',decisions(old),decisions(new))
    x_diff('X対応',old.links,new.links)
    for key,a,b in differences(old.laws,new.laws):
        uid=report.add('法令カタログ',key,a,b,'法令名・番号・URL・使用範囲',related=impacts[key])
        impacts[key].add(uid)
    return impacts


def compare(report,old,new):
    impacts=compare_sources(report,old,new)
    fields=defaultdict(list)
    if old.hashes['cases']!=new.hashes['cases']:
        for case,a,b in ordered_pairs(field_rows(old.paths['cases']),field_rows(new.paths['cases'])):
            if a!=b:
                fields[case].append(report.add('A原始欄',case,a,b,'原始DBの全欄と欄内リンク',str(case)))
    for case,a,b in ordered_pairs(old.cases(),new.cases()):
        compare_case(report,str(case),a,b,impacts,fields.pop(case,()))
    require(not fields,'原始欄の判例が選択表にありません')


def write_review(baseline,baseline_sha256,candidate,candidate_sha256,output,decisions=None):
    require(not output.exists(),'新しい審査出力先を指定してください')
    old=Snapshot(baseline,baseline_sha256)
    new=Snapshot(candidate,candidate_sha256)
    output.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage=Path(tmp)/'report'
        stage.mkdir()
        with Review(stage,[baseline_sha256,candidate_sha256],decisions) as report:
            compare(report,old,new)
        stage.rename(output)
    return report.summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ('baseline','candidate','output','decisions'):
        parser.add_argument('--'+arg,type=Path,required=arg!='decisions')
    for arg in ('baseline','candidate'):
        parser.add_argument('--'+arg+'-sha256',required=True)
    print(json.dumps(write_review(**vars(parser.parse_args())),ensure_ascii=False))
