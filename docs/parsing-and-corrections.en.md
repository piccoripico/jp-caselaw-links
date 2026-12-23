# Parsing and corrections

[日本語](parsing-and-corrections.md) | English

We process statutory citations from Case Search and references from the Case Law Knowledge Graph separately. If one source has a blank field, we leave it blank even if the other source has a value.

## Statutory citations from Case Search

The [common parsing rules](../src/court_a_parser/) split a citation into three components. For example, “甲法（乙法による改正前のもの）第3条” means “Article 3 of Act A before its amendment by Act B.”

| Component | Example | Parsing rule |
|---|---|---|
| Law | 甲法 (Act A) | Identify the law in the NDL index using its enactment number, title, former or common names, promulgation date, and the date of the decision. |
| Version qualifier | 乙法による改正前のもの (before amendment by Act B) | Check which law was amended and whether the citation refers to the version before or after the amendment. A date alone adds no qualifying law. |
| Provision | 第3条 (Article 3) | Distinguish main provisions, supplementary provisions, appended tables, and other divisions. The character 号 in an enactment number does not denote an item of a provision. |

In “乙法附則第3条” (Article 3 of the supplementary provisions of Act B), the cited law is Act B.

- Supply omitted elements when the same law and conditions continue to apply and the parent provision is unambiguous. A new paragraph does not inherit the preceding item number.
- Split independent provisions into separate results. Keep a range or a set together as one result. Do not infer an endpoint for 以下 (“and following”).
- Identify supplementary provisions from the structure of each law.

### Identifying laws

Check [enactment numbers](../config/court-a-designations.json) and [alternative names](../config/law-aliases.json). A common name alone does not establish a match. For successive laws with the same title or cases involving transitional provisions, consult the decision and the legislation in force at the time. The dates below are the earliest dates on which the successor law becomes a candidate.

| Abbreviation | Official title | Predecessor | Successor | Earliest candidate date |
|---|---|---|---|---|
| 刑訴法 | 刑事訴訟法 (Code of Criminal Procedure) | 大正11年法律第75号 | 昭和23年法律第131号 | 1949-01-01 |
| 民訴法 | 民事訴訟法 (Code of Civil Procedure) | 明治23年法律第29号 | 平成8年法律第109号 | 1998-01-01 |
| 破産法 | 破産法 (Bankruptcy Act) | 大正11年法律第71号 | 平成16年法律第75号 | 2005-01-01 |

Keep both versions if the citation mentions both the pre-amendment and post-amendment versions. For a reference to the law before a complete revision, trace it back to its immediate predecessor. Use enactment numbers and the [individual mappings](../config/law-links.json) to link external resources.

### Individual corrections

The [statutory citation corrections](../corrections/court-a.json) apply first to citation boundaries (`boundaries`), then to the parsed results for each citation (`references`). A span with an empty `segments` array produces no results. Removing only the link to a law leaves the citation intact.

To compute `citation_key`, form an array containing `hanrei_id` as a string, the SHA-256 hash of the entire statutory citations field, the start offset, the end offset, and a sequence number. Serialize the array as compact UTF-8 JSON without extra whitespace and take its SHA-256 hash. Offsets count Unicode characters from zero at the start of the field and exclude the end position. Number citations with identical start and end offsets from 1.

In Excel, 参照法条枝番 gives the order of citations within a case, and 参照法条単位内枝番 gives the order of multiple results produced from the same citation. Changing the original field changes the keys of the other citations in it as well. Multiple results from one citation share the same key and have a `reference_index` starting at 0. [Key calculation and checks before correction](../src/corrections.py)

## Case Law Knowledge Graph

In the release JSON, `source_id` identifies a decision document paired with a law and provision code. Apply entries in `court_b_corrections` to entries in `law_references` with the same ID.

1. Start with `base_law_key` and `base_provision`.
2. Apply the correction if its `correction_reason` is enabled and all corrections listed in `requires_correction_source_ids` have already been applied. This field is omitted if there are no dependencies.
3. `corrected_law_key` replaces the law. `corrected_provision` replaces the article, paragraph, and item as a unit. An omitted field retains its base value. `provision_limited` is `true` if the match extends only to the article or paragraph.

An explicit `null` law key removes the link to Japanese law. Any remaining article or other provision numbers do not count as references to Japanese law. Changing the law discards the original supplementary provision classification. If the classification is uncertain, only the law is searchable.

[Source ID calculation](../src/court_b_sources.py) · [Corrections](../corrections/court-b.json) · [Application rules](../src/court_b_corrections.py)

### Fields other than statutory references

From the Case Law Knowledge Graph, we also include judges, separate opinions, precedent changes, citations between decisions, and same-court appeals corresponding to Supreme Court decisions. This project does not apply manual content corrections to these fields.

- **Judges**: Only exact duplicate `(role, name)` pairs within the same case are mechanically removed while preserving order of appearance. Spelling variants, typos, and omissions in the upstream RDF are retained as-is.
- **Separate opinions**: Opinion kinds, authoring judges, and concurring judges are extracted in opinion-number order and checked for consistency against the judgment node’s opinion-kind summary.
- **Precedent changes**: `overrules` and `overruled_by` are verified for bidirectional symmetry within Supreme Court decisions covered by this dataset. Targets of `overrulesCase` not covered by `overrules` (such as Great Court of Judicature or unlisted Supreme Court decisions) are stored in `overrules_other_cases` with the leading `C` prefix removed.
- **Citations and same-court appeals**: Only links targeting Supreme Court decisions included in this dataset are recorded. Self-references are excluded, same-court appeal symmetry is verified, and bidirectional consistency between `cited_cases` and `cited_by` is verified.

## Table of Contents List of Japanese Case Commentary Publications

From the external distribution file (`hanrei-publications-toc-list.json.gz`), only rows whose `hanrei_id` matches a Supreme Court decision covered by this dataset are extracted into `commentary_publications`. No individual content corrections are applied by this project, and the upstream row order is preserved. Each of the two research-official note series is verified to have at most one entry per decision and a non-null NDL Search periodical article index URL.

## Reasons for corrections

For Case Search citations, `correction_reasons` holds an array of reasons. For the Case Law Knowledge Graph, `correction_reason` holds a single reason. If the main change is how a citation is split, “citation boundaries” takes priority even when the correction also identifies the law.

| Excel label | JSON value | Main change |
|---|---|---|
| 適用時点の相違 | `law_period_mismatch` | The wrong law was selected for the relevant period, for example a predecessor instead of its successor. |
| 制定番号・法令IDによる照合 | `enactment_number_or_law_id_match` | The enactment number or law ID identifies the cited law. |
| 裁判資料による特定 | `reference_identified_from_court_record` | A judgment or other court record identifies the reference or the case it belongs to. |
| 条項コードの読み違い | `provision_code_misread` | The article, paragraph, or item was misread in the original code. |
| 法令以外の記述 | `non_statutory_reference` | An ordinary word or other non-statutory text was mistaken for a law. |
| 外国法 | `foreign_law_reference` | A foreign law was matched to a Japanese law. |
| 法令・条項を一意に特定できず | `law_or_provision_not_uniquely_identified` | The match was removed or limited because the law or provision was ambiguous. |
| 引用の区切り | `citation_boundary_misread` | One citation was split incorrectly or separate citations were merged. |
| 修飾範囲 | `qualifier_scope_misread` | The scope of an amendment or other qualifier was misread. |
| 条項の位置 | `provision_address_misread` | The location of a provision was misread in the source text. |
| 日本法令索引に単独IDなし | `no_ndl_id_confirmed` | The law was identified and the edition of the NDL index used was confirmed to have no separate ID for it. |

Do not use `no_ndl_id_confirmed` for unidentified or pending references.

## Corrections to decision dates

`date_corrections` treats `saiban_nengappi` and `genshin_saiban_nengappi` independently. A field must have a published value to qualify for correction.

| JSON `correction_basis` | Excel label |
|---|---|
| `decision_text` | 当該裁判書の記載 (text of the decision) |
| `case_history` | 審級履歴の記載 (procedural history) |
| `related_decision_inference` | 関連裁判書から推定 (inferred from a related decision) |
| `chronology_inference` | 時系列から推定 (inferred from the chronology) |
| `unresolved_date_conflict` | 日付の矛盾・補正不能 (unresolved date conflict) |

For the first four categories, record `date_wareki` and compute `date_iso` when building the release. Show only the basis if the published date conflicts with the sequence of proceedings, records of the same case, or the legal system at the time and the correct date cannot be established or inferred. A blank field, identical dates, or insufficient evidence alone do not establish a conflict.

Chronological comparisons use corrected dates where available and treat unresolvable dates as unknown. Law identification uses the Supreme Court decision date published in Case Search.
