# JP Case Law Links

[日本語](README.md) | English

JP Case Law Links parses and structures the statutory citations (参照法条) of Supreme Court of Japan decisions (including those published in 民集, 刑集, 集民, and 集刑) listed in the Courts of Japan’s Case Search, converting them into law- and provision-level data.

We also distribute a dataset built from these results that links Supreme Court decisions to laws and provisions.

## Release files

Download the files from [GitHub Releases](https://github.com/piccoripico/jp-caselaw-links/releases).

| File | Contents |
|---|---|
| `jcl-data.xlsx` | Case data for browsing and searching (Excel, three worksheets) |
| `jcl-data.json.gz` | Case data for programmatic searches and analysis (gzip-compressed JSON) |
| `law-catalog.json.gz` | A law catalog linking entries in the National Diet Library’s index of Japanese laws to resources from e-Gov and Nagoya University (gzip-compressed JSON) |
| `manifest.json` | Release tag, file sizes, and SHA-256 hashes for the three files above |

For step-by-step search examples in Excel and Python, see [Find cases by provision](docs/schema.en.md#find-cases-by-provision).

## Data structure

The dataset covers Supreme Court decisions listed in the Courts of Japan’s Case Search (裁判例検索). Each case includes parsed and corrected statutory citations, as well as provisions cited in the decision based on the Case Law Knowledge Graph (判例の知識グラフ).

```text
Supreme Court decision (hanrei_id)
├─ Statutory citations (Case Search)
│  ├─ Law
│  ├─ Version qualifier (e.g., before or after an amendment)
│  └─ Provision
└─ Provisions cited in the decision (Case Law Knowledge Graph)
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

This dataset is built from Case Search (Courts of Japan), the Case Law Knowledge Graph (Juris-Informatics Center, including common case names, article descriptions, and links derived from Japanese DBpedia and Japanese Wikipedia), the Index Database to Japanese Laws and Regulations (National Diet Library), e-Gov Law Search (Digital Agency), and Law XML Data (Nagoya University). See each release on [GitHub Releases](https://github.com/piccoripico/jp-caselaw-links/releases) for details.

## Licenses

| Material | License |
|---|---|
| Data created by this project (`corrections/`, `config/`, `snapshots/`, and project-generated portions of the release data) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Software and documentation | [MIT](LICENSE) |

The terms of use of each source provider apply to the original materials.

## Usage note

Parsing and corrections involve inference in some cases. Consult the original sources when you need to verify the information.
