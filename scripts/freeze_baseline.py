"""Freeze review data and verify its versioned inputs in data/raw."""
import argparse
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from scripts.build_release import RECEIPT, fingerprints, products
from scripts.prepare_inputs import DEFINITION, KEYS, RELEASE, fixed_inputs
from src.source_inputs import digest, json_file, require, save_json

LOCAL = {'a', 'b', 'aliases', 'designations', 'links'}
HASH_ONLY = {'dist/jcl-data.json.gz', 'dist/manifest.json', 'dist/jcl.sqlite3',
             'data/work/cases/court-a-references.jsonl',
             'data/work/cases/court-b-corrections.jsonl'}


def input_names(items, reimport):
    names = {}
    for key, item in items.items():
        name = item['path']
        prefix = ('config/', 'corrections/') if key in LOCAL else 'data/raw/'
        require(name.startswith(prefix) and ':' not in name and '\\' not in name
                and all(part not in ('', '.', '..') for part in name.split('/')),
                f'不正な入力パス {name}')
        if key == 'cases' and reimport:
            name = Path(name).with_name('rebuilt.sqlite3').as_posix()
        names[key] = name
    require(len(set(names.values())) == len(names), '入力パスの重複')
    return names


def input_paths(root, items, reimport):
    require(root.parent.name == 'snapshots' and root.parent.parent.name == 'data',
            '比較元は data/snapshots/ の直下に置いてください')
    paths = {}
    for key, name in input_names(items, reimport).items():
        parent = root if key in LOCAL else root.parent.parent.parent
        path = parent/name
        for part in Path(name).parts:
            parent = parent / part
            require(not parent.is_symlink() and not parent.is_junction(), '外部参照は禁止')
        paths[key] = path
    return paths


def check(root):
    root = root.absolute()
    require(all(not p.is_symlink() and not p.is_junction()
                for p in (root, root.parent, root.parent.parent)), '外部参照は禁止')
    index = json_file(root/'baseline.json')
    require(set(index) == {'files', 'data_version'}, '保存一覧が不完全')
    definition = 'config/release-inputs.json'
    settings = 'config/release.json'
    spec = json_file(root/definition)
    receipt = json_file(root/RECEIPT)
    items = spec['inputs']
    require(items.keys() == KEYS and receipt['inputs'].keys() == KEYS, '保存元の不足')
    require(spec['data_version'] == index['data_version'] == json_file(root/settings)['data_version'],
            '保存した版が不一致')
    files = {definition: receipt['definition_sha256'], settings: spec['release_sha256'],
             RECEIPT: digest(root/RECEIPT)}
    require(receipt['products'].keys() == products(root, root).keys(), '成果の不足')
    files.update(receipt['products'])
    paths = input_paths(root, items, receipt['reimport'])
    names = input_names(items, receipt['reimport'])
    for key, item in items.items():
        h = receipt['inputs'][key]
        if key != 'cases' or not receipt['reimport']:
            require(h == item['sha256'], f'保存した原本が不一致 {key}')
        files[names[key]] = h
    require(index['files'] == files, '保存一覧と生成記録が不一致')

    # The five output hashes remain part of the review and its decision IDs.
    actual = {}
    for key in sorted(KEYS - LOCAL):
        path = paths[key]
        require(path.is_file(), f'原本がありません {path}')
        actual[names[key]] = digest(path)
    for path in root.rglob('*'):
        require(not path.is_symlink() and not path.is_junction(), '外部参照は禁止')
        if path.is_file() and path != root/'baseline.json':
            name = path.relative_to(root).as_posix()
            require(name not in actual, f'原本の重複 {name}')
            actual[name] = digest(path)
    require(actual == {k: v for k, v in files.items() if k not in HASH_ONLY},
            '比較用ファイルの不足・混入・変更')
    return digest(root/'baseline.json')


def freeze(config, output, dist=Path('dist')):
    if output.exists():
        raise FileExistsError(output)
    paths = fixed_inputs(config)
    spec = json_file(DEFINITION)
    root = dist.parent
    receipt_path = root/RECEIPT
    receipt = json_file(receipt_path)
    require(receipt['definition_sha256'] == digest(DEFINITION) and
            receipt['reimport'] == json_file(config)['cases']['reimport'] and
            receipt['inputs'] == fingerprints(paths), '生成時と入力が異なります')
    files = {'config/release-inputs.json': DEFINITION, 'config/release.json': RELEASE,
             RECEIPT: receipt_path}
    names = input_names(spec['inputs'], receipt['reimport'])
    files.update({names[key]: paths[key] for key in spec['inputs']})
    generated = products(dist, root/'data/work/cases')
    files.update(generated)
    hashes = fingerprints(files)
    require(generated.keys() == receipt['products'].keys() and
            all(hashes[name] == receipt['products'][name] for name in generated),
            '生成時と成果物が異なります')
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp)
        for name, path in files.items():
            if name.startswith('data/raw/') or name in HASH_ONLY:
                continue
            target = stage/name
            target.parent.mkdir(parents=True, exist_ok=True)
            copyfile(path, target)
        save_json(stage/'baseline.json', dict(data_version=spec['data_version'], files=hashes))
        result = check(stage)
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
