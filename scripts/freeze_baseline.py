"""Preserve or verify the complete private comparison set for one build."""
import argparse
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from scripts.build_release import RECEIPT, fingerprints, products
from scripts.prepare_inputs import DEFINITION, KEYS, RELEASE, fixed_inputs
from src.source_inputs import digest, json_file, require, save_json


def check(root):
    index=json_file(root/'baseline.json')
    require(set(index)=={'files','data_version'},'保存一覧が不完全')
    definition='config/release-inputs.json'
    settings='config/release.json'
    spec=json_file(root/definition)
    receipt=json_file(root/RECEIPT)
    require(spec['inputs'].keys()==KEYS and receipt['inputs'].keys()==KEYS,'保存元の不足')
    require(spec['data_version']==index['data_version']==json_file(root/settings)['data_version'],
            '保存した版が不一致')
    files={definition:receipt['definition_sha256'],settings:spec['release_sha256'],RECEIPT:digest(root/RECEIPT)}
    require(receipt['products'].keys()==products(root,root).keys(),'成果の不足')
    files.update(receipt['products'])
    for key,item in spec['inputs'].items():
        h=receipt['inputs'][key]
        if key=='cases' and receipt['reimport']:
            files[rebuilt_name(item)]=h
        else:
            require(h==item['sha256'],f'保存した原本が不一致 {key}')
            files[item['path']]=h
    require(index['files']==files,'保存一覧と生成記録が不一致')
    actual={}
    for path in root.rglob('*'):
        require(not path.is_symlink() and not path.is_junction(),'外部参照は禁止')
        if path.is_file() and path!=root/'baseline.json':
            actual[path.relative_to(root).as_posix()]=digest(path)
    require(actual==files,'比較用ファイルの不足・混入・変更')
    return digest(root/'baseline.json')


def rebuilt_name(item):
    return Path(item['path']).with_name('rebuilt.sqlite3').as_posix()


def freeze(config,output,dist=Path('dist')):
    if output.exists():
        raise FileExistsError(output)
    paths=fixed_inputs(config)
    spec=json_file(DEFINITION)
    dist=Path(dist)
    root=dist.parent
    receipt_path=root/RECEIPT
    receipt=json_file(receipt_path)
    require(receipt['definition_sha256']==digest(DEFINITION) and
            receipt['reimport']==json_file(config)['cases']['reimport'] and
            receipt['inputs']==fingerprints(paths),'生成時と入力が異なります')
    files={'config/release-inputs.json':DEFINITION,'config/release.json':RELEASE,RECEIPT:receipt_path}
    for key,path in paths.items():
        item=spec['inputs'][key]
        name=rebuilt_name(item) if key=='cases' and receipt['reimport'] else item['path']
        files[name]=path
    files.update(products(dist,root/'data/work/cases'))
    output.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage=Path(tmp)/'snapshot'
        for name,path in files.items():
            target=stage/name
            require(target.resolve().is_relative_to(stage.resolve()),'保存先の範囲外')
            target.parent.mkdir(parents=True,exist_ok=True)
            copyfile(path,target)
        save_json(stage/'baseline.json',dict(data_version=spec['data_version'],files=fingerprints(files)))
        result=check(stage)
        stage.rename(output)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--output',type=Path)
    mode.add_argument('--check',type=Path)
    parser.add_argument('--inputs',type=Path)
    parser.add_argument('--dist',type=Path,default=Path('dist'))
    args=parser.parse_args()
    if bool(args.inputs)!=bool(args.output):
        parser.error('--inputs と --output は保存時だけ両方指定してください')
    print(check(args.check) if args.check else freeze(args.inputs,args.output,args.dist))
