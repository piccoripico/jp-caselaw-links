"""Build a verified distribution in a new workspace."""
import argparse
import gzip
import json
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.build_excel import build as build_excel
from scripts.build_release import build, wire_law
from scripts.prepare_inputs import fixed_inputs, prepare
from scripts.verify_release import verify
from src.law_links import sources
from src.source_inputs import digest, json_file, read_db, require, save_json


ROOT = Path(__file__).resolve().parents[1]


def default_output():
    tag = json_file(ROOT/'config/release.json')['release_tag']
    return ROOT/'data/releases'/tag


def catalog(main, early, documents, links):
    unmatched = set(documents)
    matches = defaultdict(list)
    for provider, document, key in links:
        pair = provider, document
        require(key in main and pair in unmatched, f'Unknown or repeated mapping {pair} {key}')
        unmatched.remove(pair)
        matches[key, provider].append(document)

    def ids(key):
        return dict(egov_law_ids=sorted(matches.get((key, 'egov'), ())),
                    nagoya_document_ids=sorted(matches.get((key, 'nagoya'), ())))

    for provider, document in unmatched:
        matches[None, provider].append(document)
    laws = []
    for edition, entries in [('NDL_LAW_INDEX', main), ('NDL_LAW_INDEX_EARLY_MEIJI', early)]:
        for key in sorted(entries):
            row = wire_law((edition, key), entries[key], (), ())
            laws.append({k: row[k] for k in ('law_key', 'ndl_law_name', 'ndl_law_number',
                                             'ndl_law_index_url')} | ids(key))
    return dict(laws=laws, unmatched=ids(None))


def write_catalog(paths, links, target):
    with closing(read_db(paths['ndl'])) as db:
        main = {key: (title, number, url) for key, title, number, url in db.execute(
            'select ndl_law_id, title_raw, law_number_raw, detail_url_raw from result_row')}
    documents = ((p, d) for p, d, _ in sources(paths['egov'], paths['nagoya']))
    data = catalog(main, json_file(paths['early']), documents, json_file(links))
    with gzip.GzipFile(filename='', mode='wb', fileobj=target, mtime=0) as stream:
        stream.write(json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode())


def write_manifest(dist, receipt):
    names = ('jcl-data.json.gz', 'jcl-data.xlsx', 'law-catalog.json.gz')
    require({p.name for p in dist.iterdir()} == set(names), 'Unexpected distribution files')
    files = {name: dict(bytes=(dist/name).stat().st_size, sha256=digest(dist/name))
             for name in names}
    body = files['jcl-data.json.gz']
    verified = receipt['payload']
    require(body['sha256'] == verified['sha256'] and body['bytes'] == verified['gzip_bytes'],
            'Case data changed after verification')
    body.update(schema_version=receipt['schema_version'], data_version=receipt['data_version'])
    save_json(dist/'manifest.json', dict(release_tag=receipt['release_tag'], files=files))


def package(output=None):
    output = (default_output() if output is None else output).resolve()
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        work = Path(tmp)
        config = work/'data/inputs.json'
        config.parent.mkdir()
        result = work/'release'
        dist = result/'dist'
        prepare(config)
        build(config, work/'dist')
        verify(config, work/'dist', result/'verification')
        build_excel(work/'dist')
        dist.mkdir()
        (work/'dist/jcl-data.json.gz').rename(dist/'jcl-data.json.gz')
        (work/'data/work/excel/jcl-data.xlsx').rename(dist/'jcl-data.xlsx')
        links = 'data/work/cases/links.json'
        receipt = json_file(work/'data/work/build.json')['products']
        require(digest(work/links) == receipt[links], 'Law mappings changed')
        require(digest(work/'data/work/cases/court-a-references.jsonl') ==
                digest(ROOT/'snapshots/court-a-references.jsonl'),
                'Public court references differ from generated results')
        with (dist/'law-catalog.json.gz').open('xb') as target:
            write_catalog(fixed_inputs(config), work/links, target)
        write_manifest(dist, json_file(work/'dist/manifest.json'))
        result.rename(output)
    return output


def format_summary(output):
    output = Path(output)
    lines = [
        f'出力先: {output}',
        f'配布ファイル: {output / "dist"}',
        '  - jcl-data.xlsx',
        '  - jcl-data.json.gz',
        '  - law-catalog.json.gz',
        '  - manifest.json',
        f'検証記録: {output / "verification"}',
    ]
    return '\n'.join(lines)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    print(format_summary(package(parser.parse_args().output)))
