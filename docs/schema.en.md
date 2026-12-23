# Data dictionary

[日本語](schema.md) | English

Match cases by `hanrei_id` and laws by [`law_key`](#law-catalog). Treat IDs as strings to preserve leading zeros.

| Excel worksheet | One row represents | Corresponding case JSON |
|---|---|---|
| [最高裁判例 (Supreme Court decisions)](#supreme-court-decisions) | One case | `cases[]` |
| [参照法条 (Statutory citations)](#statutory-citations) | One result after parsing and correcting a Case Search citation | `court_a_website.sanshou_houjou_citations[]` |
| [裁判書において参照された法条 (Provisions cited in the decision)](#provisions-cited-in-the-decision) | One document and reference code pair from the Case Law Knowledge Graph | `court_b_rdf.law_references[]` with all corrections applied |

Excel lists cases by published decision date, newest first. Cases with the same date appear in ascending numerical order of `hanrei_id`. A blank line within a cell (`\n\n`) separates multiple source fragments, qualifying laws, common case names, related articles, separate opinions, and case commentaries. Vertical bars (` | `) separate multiple correction reasons, judges, and case IDs. Original Case Search text columns (lower court, issues decided, summary, and statutory citations) retain their original line breaks as-is. Subdivisions of article, paragraph, and item numbers appear as “79の2” in Excel and `79_2` in JSON.

External links generally use the `HYPERLINK` function. For link columns that can hold multiple targets (columns X, Z, AA, AC, AD, and AN of 最高裁判例 and column AC of 参照法条), a single item appears as a `HYPERLINK` formula, while two or more items appear as plain URLs separated by a blank line (`\n\n`) in order matching any paired text column (leaving the cell blank if no item has a URL).

## Case JSON

`jcl-data.json.gz` contains gzip-compressed UTF-8 JSON. Missing values generally appear as `null` and empty arrays as `[]`. Optional fields may be omitted.

| Key | Type and contents |
|---|---|
| `schema_version`, `data_version` | Integers identifying the format and data versions (currently `2` for both) |
| `sources` | Array of sources. Each entry has the string fields `dataset_id`, `title`, `provider`, `source_url`, `terms_url`, and `transformations` |
| `cases` | Cases in numerical order of `hanrei_id`. Each contains `hanrei_id`, `court_a_website`, `court_b_rdf`, and `commentary_publications` |
| `law_catalog` | Array of [laws](#law-catalog) related to the cases, sorted by key |
| `court_b_corrections` | Corrections to references in decision texts, sorted by `source_id`. At most one per source ID |

## Release file metadata

In `manifest.json`, `release_tag` identifies the release. The keys in `files` are filenames. Each entry gives the size in bytes (`bytes`) and SHA-256 hash (`sha256`) of the corresponding release file (Excel workbook, case JSON, or law catalog). `files["jcl-data.json.gz"]` also records the `schema_version` and `data_version` of the case JSON.

## Supreme Court decisions

Column A is the case key. Columns B–X come from `court_a_website`, columns Y–AL come from `court_b_rdf`, and columns AM–AP come from `commentary_publications`.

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
| X | 裁判書PDF (Decision PDF) | `zenbun_urls[]` (`全文` link for 1 PDF; blank-line-separated URLs for 2+) |
| Y | 事件通称 (Common case name) | `case_numbers[].sameAs[].label` (blank-line-separated when multiple) |
| Z | 事件通称（Wikipedia） (Common case name — Wikipedia) | `case_numbers[].sameAs[].wikipedia_url` (`Wikipedia` link for 1 item; blank-line-separated URLs aligned with column Y for 2+) |
| AA | 事件通称（DBpedia） (Common case name — DBpedia) | `case_numbers[].sameAs[].uri` (`DBpedia` link for 1 item; blank-line-separated URLs aligned with column Y for 2+) |
| AB | 関連記事 (Related articles) | `case_numbers[].seeAlso[].label` (blank-line-separated when multiple) |
| AC | 関連記事（Wikipedia） (Related articles — Wikipedia) | `case_numbers[].seeAlso[].wikipedia_url` (`Wikipedia` link for 1 item; blank-line-separated URLs aligned with column AB for 2+) |
| AD | 関連記事（DBpedia） (Related articles — DBpedia) | `case_numbers[].seeAlso[].uri` (`DBpedia` link for 1 item; blank-line-separated URLs aligned with column AB for 2+) |
| AE | 裁判官 (Judges) | `judges[]` formatted as `role name`, separated by ` | ` |
| AF | 個別意見 (Separate opinions) | `separate_opinions[]` formatted as `kind：authors` (with `（同調：…）` if concurred), blank-line-separated |
| AG | この判例が変更した判例 (Precedents overruled by this decision) | `overrules[]` and `overrules_other_cases[]`, separated by ` | ` |
| AH | この判例を変更した判例 (Decisions overruling this precedent) | `overruled_by[]`, separated by ` | ` |
| AI | この判例が不服申立ての対象にした判例 (Same-court appeal targets) | `same_court_appeal_targets[]`, separated by ` | ` |
| AJ | この判例を不服申立ての対象にした判例 (Same-court appeals against this decision) | `same_court_appealed_by[]`, separated by ` | ` |
| AK | この判例が参照している判例 (Decisions cited by this decision) | `cited_cases[]`, separated by ` | ` |
| AL | この判例を参照している判例 (Decisions citing this decision) | `cited_by[]`, separated by ` | ` |
| AM | 判例評釈 (Case commentaries) | Entries with `commentary_type == "判例評釈"`, blank-line-separated as `publication_title〔entry_no〕：toc_heading` (or `（publication_period）` when `entry_no` is null) |
| AN | 判例評釈（NDLサーチ） (Case commentaries — NDL Search) | Commentary `ndl_search_article_url` (or `ndl_search_bib_url` if absent): link labeled `NDLサーチ` (or `NDLサーチ（雑誌記事索引なし）` when no article index URL) for 1 item; blank-line-separated URLs aligned with column AM for 2+ |
| AO | 最高裁判所判例解説（NDLサーチ） (Supreme Court case commentary — NDL Search) | Link to `ndl_search_article_url` for `最高裁判所判例解説（法曹時報）`, labeled `publication_title（publication_period）` |
| AP | 最高裁時の判例（NDLサーチ） (Current Supreme Court cases — NDL Search) | Link to `ndl_search_article_url` for `最高裁時の判例（ジュリスト）`, labeled `publication_title（publication_period）` |

### Case Search (`court_a_website`)

- Statutory citations retain line breaks. JSON uses `""` for a blank field and `null` for an absent field.
- Gregorian dates are Excel dates and `YYYY-MM-DD` strings in JSON. The published values remain intact. Only affected fields receive a [basis and corrected date](parsing-and-corrections.en.md#corrections-to-decision-dates). If the date cannot be corrected, only the basis appears.

### Case Law Knowledge Graph (`court_b_rdf`)

`court_b_rdf: null` means the Case Law Knowledge Graph has no matching document. When present, in addition to `id` (six-digit document ID) and `law_references`, it includes the following fields (for extraction, deduplication, and non-correction rules, see [Parsing and corrections](parsing-and-corrections.en.md#fields-other-than-statutory-references)):

- `case_numbers`: Case numbers with articles in order of appearance. `casenumber` is the identifier following `caselaw:`. Includes `sameAs[]` (`label`, `uri`, `wikipedia_url` of common case names) and `seeAlso[]` (`label`, `uri`, `wikipedia_url` of related articles).
- `judges`: Array of `{role, name}` objects in order of appearance (`[]` if none).
- `separate_opinions`: Array of `{kind, authors, concurred_by}` objects in opinion-number order (`[]` if none). `authors` and `concurred_by` are arrays of judge names; Excel column AF joins multiple names with `・`.
- `overrules` and `overruled_by`: Arrays of Supreme Court `hanrei_id` strings in ascending numerical order.
- `overrules_other_cases`: Sorted array of case notations overruled by this decision that are not included in `overrules` (e.g., Great Court of Judicature or unlisted Supreme Court cases).
- `cited_cases` and `cited_by`: Arrays of Supreme Court `hanrei_id` strings cited by / citing this decision, in ascending numerical order.
- `same_court_appeal_targets` and `same_court_appealed_by`: Arrays of Supreme Court `hanrei_id` strings for same-court appeal/retrial links, in ascending numerical order.

### Commentary metadata (`commentary_publications`)

Contains rows matched by `hanrei_id` from the Table of Contents List of Japanese Case Commentary Publications (`[]` if none, preserving the upstream row order). Each object has eight fields:

| Key | Type and contents |
|---|---|
| `series` | Series name (`判例百選`, `新・判例解説Watch`, `私法判例リマークス`, `最高裁判所判例解説（法曹時報）`, or `最高裁時の判例（ジュリスト）`) |
| `commentary_type` | Commentary category (`判例評釈` or `調査官解説`) |
| `publication_title` | Journal or book title |
| `publication_period` | Publication period (`YYYY-MM`, or `YYYY-上` / `YYYY-下`) |
| `entry_no` | Entry number (string or `null`) |
| `toc_heading` | Table-of-contents heading |
| `ndl_search_bib_url` | National Diet Library Search (NDL Search) bibliographic URL |
| `ndl_search_article_url` | NDL Search periodical article index URL (`null` for publisher-supplemented *Hanrei Hyakusen* entries, etc.) |

## Statutory citations

Citations follow the source text. Count distinct `citation_key` values to count citations. A citation that splits into multiple provisions spans several rows. Use `reference_index` to distinguish the results.

| Column | Excel heading | JSON field or display rule |
|---|---|---|
| A | hanrei_id | `hanrei_id` |
| B | 参照法条枝番 (Citation number) | Order within the case, starting at 1. Shown only for multiple citations |
| C | 参照法条単位内枝番 (Within-citation result number) | `reference_index` starts at 0. Excel adds 1 and displays it only for multiple results |
| D | 参照法条（原文・単位別） (Original citation) | `layer_1_cited_law.citation_text` |
| E | 法令名・法令番号等（原文） (Original law designation) | `source_text.law_designation` |
| F | 修飾表現（原文） (Original qualifier) | `source_text.qualifier` |
| G | 条項（原文） (Original provision text) | `source_text.provision` |
| H | 参照法条の補正理由 (Reasons for correction) | `correction_reasons` (separated by ` | ` when multiple) |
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
| AC | 修飾法令の日本法令索引 (NDL link for the qualifying law) | Qualifying law’s `ndl_law_index_url` (`日本法令索引` link for 1 item; blank-line-separated URLs aligned with columns N–Q for 2+) |

Columns I–K and W–AB show [law details](#law-catalog) retrieved using the cited law’s `law_key`.

- The arrays in `source_text` contain fragments in source order. An array is empty if the relevant text is absent from the citation, for example when it inherits a condition, or if the position is unknown.
- `law_key: null` means there is no link to the NDL index. The designation or provision may still be known.
- An unspecified qualifier or provision is `null`. Only corrected results have [reasons for correction](parsing-and-corrections.en.md#reasons-for-corrections).

### Version qualifiers

`qualifier_text` is used for parsing. It may include text inherited from a previous citation or combine several spans. See column F for the original wording. `qualifying_laws` lists qualifying laws in source order. Each entry has a zero-based `qualifier_index`, a `law_key`, and, where needed, a `law_designation`. A date alone yields an empty array. Columns N–Q show multiple laws on separate lines within each cell, in source order.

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
| B | 法令・条項枝番 (Law and provision reference number) | Order by `source_id`, starting at 1. Shown only for multiple references |
| C | 参照された法令・条項コード (Cited law and provision code) | `reflaw` |
| D | 判断の中で参照している法令・条項 (Law or provision cited in the reasoning) | “◯” when `reflawCore` is present |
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

`layer_1_cited_law.law_designation` is the title, number, or other designation used for parsing. The JSONL file omits case metadata, full citation text, arrays of source fragments, Case Law Knowledge Graph references, and commentary metadata available in the case JSON.
