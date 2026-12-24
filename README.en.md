# JP Case Law Links

[日本語](README.md) | English

JP Case Law Links parses and structures the statutory citations (参照法条) of Supreme Court of Japan decisions (including those published in 民集, 刑集, 集民, and 集刑) listed in the Courts of Japan’s Case Search, converting them into law- and provision-level data.

We also distribute a dataset built from these parsed and corrected results that links Supreme Court decisions to laws and provisions—including provisions cited in decisions derived from the Case Law Knowledge Graph as well as various related information about each decision—alongside a standalone law catalog built for this dataset.

## Release files

Download the files from [GitHub Releases](https://github.com/piccoripico/jp-caselaw-links/releases).

| File | Purpose and contents |
|---|---|
| `jcl-data.xlsx` | Excel workbook for browsing and searching: 最高裁判例 (Supreme Court decisions), 参照法条 (Statutory citations), and 裁判書において参照された法条 (Provisions cited in the decision) |
| `jcl-data.json.gz` | Gzip-compressed JSON for programmatic search and analysis |
| `law-catalog.json.gz` | Gzip-compressed JSON law catalog mapping NDL index entries to e-Gov and Nagoya University IDs |
| `manifest.json` | Release tag, file sizes, and SHA-256 hashes for the three files above |

For step-by-step search examples in Excel and Python, see [Find cases by provision](docs/schema.en.md#find-cases-by-provision).

## Data structure

The dataset covers Supreme Court decisions listed in the Courts of Japan’s Case Search (裁判例検索). Each case includes parsed and corrected statutory citations, data derived from the Case Law Knowledge Graph (判例の知識グラフ)—provisions cited in the decision, common case names, related articles, judges, separate opinions, precedent changes, same-court appeals, and inter-case citations—and table-of-contents metadata for case commentaries and research-official notes derived from the Table of Contents List of Japanese Case Commentary Publications (判例解説刊行物目次リスト).

```text
Supreme Court decision (hanrei_id)
├─ Statutory citations (Case Search)
│  ├─ Law ──▶ [Law catalog]
│  ├─ Version qualifier (e.g., before or after an amendment) ──▶ [Law catalog]
│  └─ Provision
├─ Data from the Case Law Knowledge Graph
│  ├─ Provisions cited in the decision ──▶ [Law catalog]
│  ├─ Common case names and related articles
│  ├─ Judges and separate opinions
│  └─ Precedent changes, same-court appeals, and inter-case citations
└─ Commentary metadata (Table of Contents List of Japanese Case Commentary Publications)
   ├─ Case commentaries (Hanrei Hyakusen, Shin Hanrei Kaisetsu Watch, Shiho Hanrei Remarks)
   └─ Research official notes (Hoso Jiho, Jurist)
```

Each statutory citation includes the original text alongside the parsed and corrected results. Where we could confirm a match, we linked the cited laws and the laws mentioned in version qualifiers to the catalog using law IDs from the National Diet Library (NDL) index.

```text
Law catalog
├─ NDL index (law ID, title, law number, etc.)
├─ e-Gov Law Search (law ID)
└─ Nagoya University’s Law XML Data (document ID)
```

## Documentation

- [Data dictionary and search examples](docs/schema.en.md)
- [Parsing and corrections](docs/parsing-and-corrections.en.md)
- [Setup and build](docs/build.en.md)

## Sources

This dataset is built from Case Search (Courts of Japan), the Case Law Knowledge Graph (Juris-Informatics Center; `hanrei_public.ttl.gz` and `ontology.ttl`), mapping data derived from Japanese DBpedia and Japanese Wikipedia (names, article titles, and URLs from the individually distributed files `caseinfo.ttl.gz` and `dbpedia.ttl.gz`), the [Table of Contents List of Japanese Case Commentary Publications](https://github.com/piccoripico/hanrei-publications-toc-list) (built from National Diet Library Search bibliographic and periodical article index data, with reference to Yuhikaku Online), the Index Database to Japanese Laws and Regulations (National Diet Library, main and early Meiji editions), e-Gov Law Search (Digital Agency), and Law XML Data (Nagoya University). See each release on [GitHub Releases](https://github.com/piccoripico/jp-caselaw-links/releases) for details.

The standalone law catalog (`law-catalog.json.gz`) is built solely from three sources—the NDL Index Database to Japanese Laws and Regulations, e-Gov Law Search, and Nagoya University’s Law XML Data—and does not include data derived from Wikipedia or DBpedia (CC BY-SA 4.0).

## Licenses

| Material | License |
|---|---|
| Data created by this project (`corrections/`, `config/`, `snapshots/`, and project-generated portions of the release data) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Software and documentation | [MIT](LICENSE) |

The terms of use of each source provider apply to the original materials.

## Usage note

Parsing and corrections involve inference in some cases. Consult the original sources when you need to verify the information. For error reports or requests for correction or removal, please contact us via [GitHub Issues](https://github.com/piccoripico/jp-caselaw-links/issues).
