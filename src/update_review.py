"""Private update decisions bound to the exact pair of snapshots and full values."""
from collections import Counter
from contextlib import ExitStack
import csv
from hashlib import sha256
import json

from .source_inputs import require, save_json


HEADER=['差分ID','区分','対象','hanrei_id','キー','変更前','変更後','根拠','関連差分','判断','判断根拠']


def encode(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)


def changed_fields(a,b,path=''):
    if isinstance(a,dict) and isinstance(b,dict):
        result=[]
        for key in sorted(a.keys()|b.keys()):
            name=f'{path}.{key}' if path else key
            if key in a and key in b:
                result.extend(changed_fields(a[key],b[key],name))
            else:
                result.append(name)
        return result
    if isinstance(a,list) and isinstance(b,list):
        result=[]
        for i,(x,y) in enumerate(zip(a,b)):
            result.extend(changed_fields(x,y,f'{path}[{i}]'))
        if len(a)!=len(b):
            result.append(f'{path}.length')
        return result
    return [] if type(a) is type(b) and a==b else [path or '値']


def differences(old,new):
    for key in sorted(old.keys()|new.keys()):
        if key not in old or key not in new or old[key]!=new[key]:
            yield key,old.get(key),new.get(key)


def preview(value):
    text=encode(value)
    return text if len(text)<=1000 else text[:980]+'…（全文はJSONL）'


def answers(path):
    rows={}
    if path:
        with path.open(encoding='utf-8-sig',newline='') as stream:
            reader=csv.reader(stream)
            require(next(reader,None)==HEADER,'審査欄の不一致')
            for row in reader:
                require(len(row)==len(HEADER) and row[0] not in rows,'判断の重複・欄不足')
                decision,reason=row[-2:]
                require((not decision and not reason) or
                        (decision in ('承認','保留') and reason.strip()),'判断か根拠が不正です')
                rows[row[0]]=row
    return rows


class Review:
    def __init__(self,folder,pins,decisions=None):
        self.folder=folder
        self.pins=pins
        self.answers=answers(decisions)
        self.totals=Counter()
        self.domains=Counter()
        self.cases=0
        self.stack=ExitStack()

    def __enter__(self):
        def output(name,encoding='utf8'):
            return self.stack.enter_context((self.folder/name).open('x',encoding=encoding,newline=''))
        self.details=output('changes.jsonl')
        self.joined=output('joined.jsonl')
        self.csv=csv.writer(output('review.csv','utf-8-sig'))
        self.csv.writerow(HEADER)
        return self

    def add(self,domain,key,before,after,basis,case='',related=(),blocked=False):
        refs=sorted(set(related))
        group='要復旧' if blocked else '派生・関連' if refs else '直接差分'
        fields=changed_fields(before,after)
        if fields:
            basis+=' / '+', '.join(fields[:6])+(' …' if len(fields)>6 else '')
        data=dict(changed_fields=fields,domain=domain,key=key,before=before,after=after,basis=basis,
                  hanrei_id=case,related=refs,group=group)
        uid=sha256(encode([self.pins,data]).encode()).hexdigest()
        row=[uid,group,domain,case,preview(key),preview(before),preview(after),basis,preview(refs)]
        previous=self.answers.pop(uid,None)
        require(not previous or previous[:-2]==row,'審査対象が書き換えられています')
        decision,reason=previous[-2:] if previous else ('','')
        status='要復旧' if blocked else decision or '未審査'
        self.csv.writerow([*row,decision,reason])
        self.details.write(encode(dict(data,id=uid,status=status,reason=reason))+'\n')
        self.totals[status]+=1
        self.domains[domain]+=1
        return uid

    def join(self,case,old,new,ids):
        self.cases+=1
        self.joined.write(encode(dict(hanrei_id=case,before=old,after=new,changes=ids))+'\n')

    def __exit__(self,*exc):
        self.stack.close()
        if exc[0] is not None:
            return
        require(not self.answers,'別版または対象外の審査判断があります')
        count=self.totals.total()
        status='REVIEW_REQUIRED' if count!=self.totals['承認'] else 'REVIEWED' if count else 'UNCHANGED'
        self.summary=dict(status=status,changes=count,cases=self.cases,decisions=self.totals,
                          domains=self.domains,baseline=self.pins[0],candidate=self.pins[1])
        save_json(self.folder/'summary.json',self.summary)
