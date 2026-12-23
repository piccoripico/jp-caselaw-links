"""Pin the local files of one release without changing the original hashes."""
import argparse
from contextlib import closing
import os
from pathlib import Path

from src.court_a_raw import read_detail, read_manifest
from src.source_inputs import database_profile, digest, json_file, read_db, require, save_json


ROOT=Path(__file__).resolve().parents[1]
DEFINITION=ROOT/'config/release-inputs.json'
RELEASE=ROOT/'config/release.json'
KEYS={'raw','a','b','cases','selection','ndl','early','egov','aliases','designations','caseinfo','dbpedia','ontology','rdf','commentary_publications','nagoya','links'}


def require_separate(path,original):
    require(path.resolve()!=original.resolve() and not (original.exists() and path.samefile(original)),
            '再取込は別ファイルを指定してください')


def validate(config,records):
    require(records.keys()==KEYS,'Missing or unknown inputs')
    paths={key:(config.parent/item['path']).resolve() for key,item in records.items()}
    for key in ('a','b'):
        require(paths[key]==ROOT/'corrections'/f'court-{key}.json','Invalid correction source')
    spec=json_file(DEFINITION)
    require(spec['inputs'].keys()==KEYS and digest(RELEASE)==spec['release_sha256']
            and json_file(RELEASE)['data_version']==spec['data_version'],'版・入力定義の不一致')
    cases=records['cases']
    require(cases.get('definition_sha256')==digest(DEFINITION) and type(cases.get('reimport')) is bool,
            '入力定義が未固定または変更済み')
    for key,path in paths.items():
        original=spec['inputs'][key]
        h=records[key]['sha256']
        if key=='cases' and cases['reimport']:
            require_separate(path,ROOT/original['path'])
            require(database_profile(path)==spec['court_a_profile'],'再取込DBの論理内容が不一致')
        else:
            require(h==original['sha256'],f'未承認の入力 {key}')
        require(digest(path)==h,f'Input changed: {key}')
    return paths


def fixed_inputs(config):
    return validate(config,json_file(config))


def prepare(output,reimport=None):
    if output.exists():
        raise FileExistsError(output)
    spec=json_file(DEFINITION)
    records=spec['inputs']
    original=ROOT/records['cases']['path']
    if reimport is not None:
        require_separate(reimport,original)
        records['cases']=dict(path=reimport.resolve(),sha256=digest(reimport))
    records['cases'].update(reimport=reimport is not None,definition_sha256=digest(DEFINITION))
    for item in records.values():
        item['path']=Path(os.path.relpath(ROOT/item['path'],output.parent)).as_posix()
    paths=validate(output,records)
    pins=read_manifest(paths['selection'])
    require(len(pins)==spec['scope']['selected'],'選択件数が不一致')
    with closing(read_db(paths['raw'])) as db:
        for case,expected in pins.items():
            read_detail(db,case,expected)
    with closing(read_db(paths['cases'])) as db:
        rows=db.execute('select hanrei_id,source_sha256,byte_size from source_snapshot')
        require({i:(h,n) for i,h,n in rows}==pins,'原始DBと選択表が不一致')
    save_json(output,records)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--reimport',type=Path)
    args=parser.parse_args()
    prepare(args.output,args.reimport)
