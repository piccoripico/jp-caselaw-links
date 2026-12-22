# Data dictionary

[日本語](schema.md) | English

Match cases by `hanrei_id` and laws by [`law_key`](#law-catalog). Treat IDs as strings to preserve leading zeros.

| Excel worksheet | One row represents | Corresponding case JSON |
|---|---|---|
| [最高裁判例 (Supreme Court decisions)](#supreme-court-decisions) | One case | `cases[]` |
| [参照法条 (Statutory citations)](#statutory-citations) | One result after parsing and correcting a Case Search citation | `court_a_website.sanshou_houjou_citations[]` |
| [裁判書において参照された法条 (Provisions cited in the decision)](#provisions-cited-in-the-decision) | One document and reference code pair from the Case Law Knowledge Graph | `court_b_rdf.law_references[]` with all corrections applied |

Excel lists cases by published decision date, newest first. Cases with the same date appear in ascending numerical order of `hanrei_id`. Line breaks within a cell separate multiple source fragments or correction reasons. Links use the `HYPERLINK` function. Subdivisions of article, paragraph, and item numbers appear as “79の2” in Excel and `79_2` in JSON.

## Case JSON

`jcl-data.json.gz` contains gzip-compressed UTF-8 JSON. Missing values generally appear as `null` and empty arrays as `[]`. Optional fields may be omitted.

| Key | Type and contents |
|---|---|
| `schema_version`, `data_version` | Integers identifying the format and data versions |
| `sources` | Array of sources. Each entry has the string fields `dataset_id`, `title`, `provider`, `source_url`, `terms_url`, and `transformations` |
| `cases` | Cases in numerical order of `hanrei_id`. Each contains `hanrei_id`, `court_a_website`, and `court_b_rdf` |
| `law_catalog` | Array of [laws](#law-catalog) related to the cases, sorted by key |
| `court_b_corrections` | Corrections to references in decision texts, sorted by `source_id`. At most one per source ID |

## Release file metadata

In `manifest.json`, `release_tag` identifies the release. The keys in `files` are filenames. Each entry gives the size in bytes (`bytes`) and SHA-256 hash (`sha256`) of the corresponding release file (Excel workbook, case JSON, or law catalog). `files["jcl-data.json.gz"]` also records the `schema_version` and `data_version` of the case JSON.

## Supreme Court decisions

Column A is the case key. Columns B–X come from `court_a_website`. Common case names come from `court_b_rdf.case_numbers[].sameAs[]`.

| Column | Excel heading | JSON field or display rule |
|---|---|---|
| A | hanrei_id | `hanrei_id` |
| B | 事件番号 (Case number) | `jiken_bangou` |
| C | 事件名 (Case name) | `jiken_mei` |
| D | 裁判年月日 (Decision date) | `saiban_nengappi` |
| E | 法廷名 (Bench) | `houtei_mei` |
| F | 裁判種別 (Type of decision) | `saiban_shubetsu` |
| G | 結果 (Outcome) | `kekka` |
| H | 判例集等巻・号・頁 (Report, volume, issue, and page) | `hanreishuu_tou_kan_gou_pe-ji` |
| I | 原審裁判所名 (Lower court) | `genshin_saibansho_mei` |
| J | 原審事件番号 (Lower court case number) | `genshin_jiken_bangou` |
| K | 原審裁判年月日 (Lower court decision date) | `genshin_saiban_nengappi` |
| L | 判示事項 (Issues decided) | `hanji_jikou` |
| M | 裁判要旨 (Summary of the decision) | `saiban_youshi` |
| N | 参照法条 (Statutory citations) | `sanshou_houjou` |
| O | 裁判年月日（西暦） (Gregorian date) | `saiban_nengappi_iso` |
| P | 原審裁判年月日（西暦） (Lower court, Gregorian date) | `genshin_saiban_nengappi_iso` |
| Q | 裁判年月日（補正） (Corrected date) | `date_corrections.saiban_nengappi.date_wareki` |
| R | 裁判年月日（補正・西暦） (Corrected Gregorian date) | `date_corrections.saiban_nengappi.date_iso` |
| S | 裁判年月日の補正根拠 (Basis for correction) | `date_corrections.saiban_nengappi.correction_basis` |
| T | 原審裁判年月日（補正） (Corrected lower court date) | `date_corrections.genshin_saiban_nengappi.date_wareki` |
| U | 原審裁判年月日（補正・西暦） (Corrected lower court Gregorian date) | `date_corrections.genshin_saiban_nengappi.date_iso` |
| V | 原審裁判年月日の補正根拠 (Basis for correcting the lower court date) | `date_corrections.genshin_saiban_nengappi.correction_basis` |
| W | 裁判例検索 (Case Search) | `detail_url` |
| X | 裁判書PDF (Decision PDF) | `zenbun_url` |
| Y | 事件通称 (Common case name) | First `label` linked to `wikipedia_url` |
| Z | DBpedia | First `uri` |
| AA | 事件通称（2） (Second common case name) | Second `label` linked to `wikipedia_url` |
| AB | DBpedia（2） (Second DBpedia link) | Second `uri` |

- Statutory citations retain line breaks. JSON uses `""` for a blank field and `null` for an absent field.
- Gregorian dates are Excel dates and `YYYY-MM-DD` strings in JSON. The published values remain intact. Only affected fields receive a [basis and corrected date](parsing-and-corrections.en.md#corrections-to-decision-dates). If the date cannot be corrected, only the basis appears.
- `court_b_rdf: null` means the Case Law Knowledge Graph has no matching document. `law_references: []` means the document has no references. `id` is a six-digit document ID.
- `case_numbers[]` lists case numbers with articles in order of appearance. `casenumber` is the identifier following `caselaw:`. JSON also includes `sameAs[].comment` (article description) and `seeAlso[]` (the `label`, `uri`, and `wikipedia_url` of each related article).

## Statutory citations

Citations follow the source text. Count distinct `citation_key` values to count citations. A citation that splits into multiple provisions spans several rows. Use `reference_index` to distinguish the results.

| Column | Excel heading | JSON field or display rule |
|---|---|---|
| A | hanrei_id | `hanrei_id` |
| B | 参照法条枝番 (Citation number) | Order within the case, starting at 1. Shown only for multiple citations |
| C | 参照結果枝番 (Result number) | `reference_index` starts at 0. Excel adds 1 and displays it only for multiple results |
| D | 参照法条（原文・単位別） (Original citation) | `layer_1_cited_law.citation_text` |
| E | 法令名・法令番号等（原文） (Original law designation) | `source_text.law_designation` |
| F | 修飾表現（原文） (Original qualifier) | `source_text.qualifier` |
| G | 条項（原文） (Original provision text) | `source_text.provision` |
| H | 参照法条の補正理由 (Reasons for correction) | `correction_reasons` |
| L | 法令名・法令番号等（補正） (Corrected law designation) | `layer_1_cited_law.resolved_law_designation` |
| M | 修飾表現の適用時点・条件（解析・補正） (Parsed and corrected timing and conditions) | Timing and relationships in `layer_2_version_qualifier` |
| N | 修飾法令の法令ID（日本法令索引） (Qualifying law’s NDL ID) | ID in `qualifying_laws[].law_key` |
| O | 修飾法令の法令名（日本法令索引） (Qualifying law’s NDL title) | Qualifying law’s `ndl_law_name` |
| P | 修飾法令の法令番号等（日本法令索引） (Qualifying law’s NDL number or equivalent) | Qualifying law’s `ndl_law_number` |
| Q | 修飾法令の法令名・法令番号等（解析・補正） (Parsed and corrected designation of the qualifying law) | `qualifying_laws[].law_designation` |
| R | 条項（解析・補正） (Parsed and corrected provision) | Display of `layer_3_provision` |
| S | 本則・附則等 (Division) | Main provisions, supplementary provisions, appended table, etc. |
| T | 条 (Article) | `Article` |
| U | 項 (Paragraph) | `Paragraph` |
| V | 号 (Item) | `Item` |
| AC | 修飾法令の日本法令索引 (NDL link for the qualifying law) | First qualifying law’s `ndl_law_index_url` |
| AD | 修飾法令の日本法令索引（2） (Second NDL link) | Second qualifying law’s `ndl_law_index_url` |

Columns I–K and W–AB show [law details](#law-catalog) retrieved using the cited law’s `law_key`.

- The arrays in `source_text` contain fragments in source order. An array is empty if the relevant text is absent from the citation, for example when it inherits a condition, or if the position is unknown.
- `law_key: null` means there is no link to the NDL index. The designation or provision may still be known.
- An unspecified qualifier or provision is `null`. Only corrected results have [reasons for correction](parsing-and-corrections.en.md#reasons-for-corrections).

### Version qualifiers

`qualifier_text` is used for parsing. It may include text inherited from a previous citation or combine several spans. See column F for the original wording. `qualifying_laws` lists qualifying laws in source order. Each entry has a zero-based `qualifier_index`, a `law_key`, and, where needed, a `law_designation`. A date alone yields an empty array. Columns N–P show multiple laws on separate lines within each cell, in source order.

At most one of these conditions applies.

- `relation` is one of `before_amendment`, `after_amendment`, `repeal`, `amendment_provision`, or `before_commencement`. Only repeal requires `reference_context`, either `before_repeal` or `after_repeal`.
- `version_conditions` is an array of `qualifier_index` and `relation` pairs. For `condition_operator`, `intersection` requires all conditions and `union` requires any one.
- `on_or_before` gives the upper date limit.
- `effective_date` gives an explicitly stated commencement date (YYYY-MM-DD).

### Provisions

`path` lists the hierarchy from the highest level down. The `Num` values for articles, paragraphs, and items are strings. In addition to [other levels](../src/court_a_fields.py), the data includes headings in `heading`, sentence segments such as the first and second parts in `sentence_parts` (`after_path_index`, `sentence_part_type`, `raw`), and unstructured text in `unstructured` (`raw`, `reason`).

To match articles in the main provisions, use locations whose paths start with `Article`. Check each location in `parts` and `grouped_locations` and both endpoints of a `range` (`start`, `end`, `raw`). Excel columns S–V show only the levels shared by all locations. Column T is blank when the locations span multiple articles.

## Provisions cited in the decision

Within each document, `law_references` is sorted by `source_id`. `reflaw` is the original code following `law:`. Only codes also cited in the court’s reasoning have `reflawCore`. Count the reference only once.

| Column | Excel heading | JSON field or display rule |
|---|---|---|
| A | hanrei_id | `hanrei_id` |
| B | 法令枝番 (Reference number) | Order by `source_id`, starting at 1. Shown only for multiple references |
| C | 参照された法令・条項コード (Cited law and provision code) | `reflaw` |
| D | 判断の中で参照している法令 (Cited in the reasoning) | “◯” when `reflawCore` is present |
| E | 法令・条項の補正理由 (Reason for correction) | [Display label](parsing-and-corrections.en.md#reasons-for-corrections) for the applied `correction_reason` |
| I | 条項（解析・補正） (Parsed and corrected provision) | Provision after correction, including supplementary status or limits such as “条まで同定” (article only) or “項まで同定” (through paragraph) |
| J | 条 (Article) | First element of the provision array |
| K | 項 (Paragraph) | Second element |
| L | 号 (Item) | Third element |

Columns F–H and M–R show [law details](#law-catalog) after correction.

`base_law_key` and `base_provision` hold the original values before correction. The provision is an array of strings or `null` values in article, paragraph, and item order. The array itself can be `null`, for example when no provision is specified. For `base_provision_scope`, `supplementary` denotes supplementary provisions and `unconfirmed` means the division is uncertain.

Each entry in `court_b_corrections` has `source_id` and `correction_reason` and may include `corrected_law_key`, `corrected_provision`, `provision_limited`, and `requires_correction_source_ids`. Excel shows [the result with all corrections applied](parsing-and-corrections.en.md#case-law-knowledge-graph).

## Law catalog

`law_key` pairs the division of the NDL index with an ID. The main index uses a ten-digit ID, as in `["NDL_LAW_INDEX", "0000058508"]`. The early Meiji index uses `NDL_LAW_INDEX_EARLY_MEIJI` and an eight-digit ID.

| Location | Coverage and fields |
|---|---|
| `law_catalog` in the case JSON | Cited laws, qualifying laws, and laws referenced in the Case Law Knowledge Graph before and after correction. Fields are listed below |
| `laws` in `law-catalog.json.gz` | Included entries from the main and early Meiji indexes. Each has `law_key`, `ndl_law_name`, `ndl_law_number`, `ndl_law_index_url`, `egov_law_ids`, and `nagoya_document_ids` |
| `unmatched` in the same file | `egov_law_ids` and `nagoya_document_ids` without a confirmed match in the NDL index |

| Statutory citations | Provisions cited in the decision | Excel heading | Law field |
|---|---|---|---|
| I | F | 法令ID（日本法令索引） (NDL law ID) | `law_key[1]` |
| J | G | 法令名（日本法令索引） (NDL title) | `ndl_law_name` |
| K | H | 法令番号等（日本法令索引） (NDL law number or equivalent) | `ndl_law_number` |
| W | M | 法令ID（e-Gov） (e-Gov law ID) | `egov_law_id` |
| X | N | 日本法令索引 (NDL index) | `ndl_law_index_url` |
| Y | O | e-Gov法令検索 (e-Gov Law Search) | `egov_law_url` |
| Z | P | 法令データベース (Nagoya University law database) | `nagoya_law_database_url` |
| AA | Q | Wikipedia | `wikipedia_url` |
| AB | R | DBpedia | `dbpedia_url` |

Unmatched fields in the case JSON are `null`. The Wikipedia and DBpedia links for laws in the case JSON come from the Case Law Knowledge Graph. The standalone catalog omits these links.

In the standalone file, `laws` is sorted by law key. Each provider’s document IDs form a sorted array of unique strings. Append the ID to the appropriate URL below.

- e-Gov Law Search — `https://laws.e-gov.go.jp/law/`
- Nagoya University law database — `https://jahis.law.nagoya-u.ac.jp/lawdb/l/`

## Find cases by provision

The example below finds Supreme Court decisions whose statutory citations in Case Search refer to Article 31 of the main provisions of the Local Public Officers Accident Compensation Act (e-Gov law ID `342AC0000000121`), including citations specifying paragraphs or items.

### Using Excel

1. In the 参照法条 (Statutory citations) worksheet, filter `法令ID（e-Gov）` to `342AC0000000121`, `本則・附則等` to `本則`, and `条` to `31`.
2. Look up the matching `hanrei_id` values in the 最高裁判例 (Supreme Court decisions) worksheet.

When a citation spans multiple articles, the `条` column is blank. To include range endpoints as well, clear the `条` filter and inspect `条項（解析・補正）`.

### Using Python

Run the script in the same directory as `jcl-data.json.gz` (range citations are checked at both endpoints).

```python
import gzip
import json

def articles(position):
    if not position:
        return
    path = position.get("path")
    if path and "Article" in path[0]:
        yield path[0]["Article"].get("Num")
    for key in ("parts", "grouped_locations"):
        for part in position.get(key, []):
            yield from articles(part)
    if "range" in position:
        for end in ("start", "end"):
            yield from articles(position["range"][end])

with gzip.open("jcl-data.json.gz", "rt", encoding="utf-8") as stream:
    data = json.load(stream)

law = next(x for x in data["law_catalog"] if x["egov_law_id"] == "342AC0000000121")
ids = {
    case["hanrei_id"]
    for case in data["cases"]
    for ref in case["court_a_website"]["sanshou_houjou_citations"]
    if ref["layer_1_cited_law"]["law_key"] == law["law_key"]
    and "31" in articles(ref["layer_3_provision"])
}
print(sorted(ids, key=int))
```

### Applying Case Law Knowledge Graph corrections (Python)

In the JSON file, `court_b_rdf.law_references[]` stores the base (uncorrected) values. When applying `court_b_corrections`, distinguish an omitted key (keep the base value) from an explicit `null` (remove the domestic law link) and check any prerequisites in `requires_correction_source_ids`.

```python
rules = {r["source_id"]: r for r in data["court_b_corrections"]}

def resolve_reference(ref, enabled_reasons=None):
    def is_active(sid):
        rule = rules.get(sid)
        if not rule:
            return False
        if enabled_reasons is not None and rule["correction_reason"] not in enabled_reasons:
            return False
        return all(is_active(dep) for dep in rule.get("requires_correction_source_ids", ()))

    law_key = ref["base_law_key"]
    provision = ref["base_provision"]
    limited = False
    if is_active(ref["source_id"]):
        rule = rules[ref["source_id"]]
        if "corrected_law_key" in rule:
            law_key = rule["corrected_law_key"]  # None removes the domestic law link
        if "corrected_provision" in rule:
            provision = rule["corrected_provision"]
        limited = rule.get("provision_limited", False)
    return law_key, provision, limited
```

## Statutory citation list

The [public JSONL file](../snapshots/court-a-references.jsonl) has one line per result from parsing and correcting the statutory citations in Case Search. Match it to the case JSON using the pair `citation_key` and `reference_index`.

`layer_1_cited_law.law_designation` is the title, number, or other designation used for parsing. The JSONL file omits case metadata, full citation text, arrays of source fragments, and Case Law Knowledge Graph references available in the case JSON.
