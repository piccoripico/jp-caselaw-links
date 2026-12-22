# 配布データの項目一覧

日本語 | [English](schema.en.md)

判例は `hanrei_id`、法令は [`law_key`](#法令カタログ) で照合します。IDは先頭のゼロを含めて文字列で扱います。

| Excelのシート | 1行の単位 | 判例JSONの対応先 |
|---|---|---|
| [最高裁判例](#最高裁判例) | 1判例 | `cases[]` |
| [参照法条](#参照法条) | 「裁判例検索」の参照法条を解析・補正した1結果 | `court_a_website.sanshou_houjou_citations[]` |
| [裁判書において参照された法条](#裁判書において参照された法条) | 判例の知識グラフの文書と参照コードの組 | `court_b_rdf.law_references[]` に全補正を適用 |

Excelは掲載された裁判年月日の降順、同日は `hanrei_id` の数値の昇順です。複数の原文片や補正理由はセル内改行、リンクは `HYPERLINK` 関数で表示します。解析した条・項・号の枝番号はExcelで「79の2」、JSONで `79_2` と表します。

## 判例JSON

`jcl-data.json.gz` はUTF-8のJSONをgzip圧縮したものです。値がない場合は原則 `null`、空の配列は `[]`、任意項目は省略することがあります。

| キー | 型・内容 |
|---|---|
| `schema_version`、`data_version` | 形式とデータの版を表す整数 |
| `sources` | 出典の配列。各要素の `dataset_id`、`title`、`provider`、`source_url`、`terms_url`、`transformations` は文字列 |
| `cases` | `hanrei_id` の数値順。各判例に `hanrei_id`、`court_a_website`、`court_b_rdf` を収録 |
| `law_catalog` | 判例に関連する[法令](#法令カタログ)をキー順に並べた配列 |
| `court_b_corrections` | `source_id` 順の裁判書において参照された法条に対する補正。1出典につき最大1件 |

## 配布ファイルの情報

`manifest.json` の `release_tag` は配布版を表します。`files` はファイル名をキーとし、Excel・判例JSON・法令カタログの配布時のバイト数（`bytes`）とSHA-256（`sha256`）を記録します。`files["jcl-data.json.gz"]` には判例JSONの `schema_version` と `data_version` も記録します。

## 最高裁判例

A列は判例のキーです。B～X列は `court_a_website`、事件通称は `court_b_rdf.case_numbers[].sameAs[]` に由来します。

| 列 | 見出し | JSONの項目・表示方法 |
|---|---|---|
| A | hanrei_id | `hanrei_id` |
| B | 事件番号 | `jiken_bangou` |
| C | 事件名 | `jiken_mei` |
| D | 裁判年月日 | `saiban_nengappi` |
| E | 法廷名 | `houtei_mei` |
| F | 裁判種別 | `saiban_shubetsu` |
| G | 結果 | `kekka` |
| H | 判例集等巻・号・頁 | `hanreishuu_tou_kan_gou_pe-ji` |
| I | 原審裁判所名 | `genshin_saibansho_mei` |
| J | 原審事件番号 | `genshin_jiken_bangou` |
| K | 原審裁判年月日 | `genshin_saiban_nengappi` |
| L | 判示事項 | `hanji_jikou` |
| M | 裁判要旨 | `saiban_youshi` |
| N | 参照法条 | `sanshou_houjou` |
| O | 裁判年月日（西暦） | `saiban_nengappi_iso` |
| P | 原審裁判年月日（西暦） | `genshin_saiban_nengappi_iso` |
| Q | 裁判年月日（補正） | `date_corrections.saiban_nengappi.date_wareki` |
| R | 裁判年月日（補正・西暦） | `date_corrections.saiban_nengappi.date_iso` |
| S | 裁判年月日の補正根拠 | `date_corrections.saiban_nengappi.correction_basis` |
| T | 原審裁判年月日（補正） | `date_corrections.genshin_saiban_nengappi.date_wareki` |
| U | 原審裁判年月日（補正・西暦） | `date_corrections.genshin_saiban_nengappi.date_iso` |
| V | 原審裁判年月日の補正根拠 | `date_corrections.genshin_saiban_nengappi.correction_basis` |
| W | 裁判例検索 | `detail_url` |
| X | 裁判書PDF | `zenbun_url` |
| Y | 事件通称 | 1件目の `label` から `wikipedia_url` へ |
| Z | DBpedia | 1件目の `uri` |
| AA | 事件通称（2） | 2件目の `label` から `wikipedia_url` へ |
| AB | DBpedia（2） | 2件目の `uri` |

- 参照法条は改行を保持します。JSONで空欄は `""`、欄の欠落は `null` です。
- 西暦はExcelでは日付型、JSONでは `YYYY-MM-DD` です。掲載値を残し、補正対象の欄だけに [補正根拠と補正日](parsing-and-corrections.md#裁判年月日の補正) を付けます。補正不能の場合は根拠だけです。
- 判例の知識グラフに対応文書がなければ `court_b_rdf: null`、文書に参照先がなければ `law_references: []` です。`id` は6桁の文書IDです。
- `case_numbers[]` は記事のある事件番号の出現順です。`casenumber` は `caselaw:` に続く識別子です。JSONには `sameAs[].comment`（記事の説明）と `seeAlso[]`（関連記事の `label`、`uri`、`wikipedia_url`）もあります。

## 参照法条

引用は原文順です。引用数は `citation_key` の重複を除いて数えます。複数の条項に分かれると同じ引用が複数行になり、`reference_index` で結果を区別します。

| 列 | 見出し | JSONの項目・表示方法 |
|---|---|---|
| A | hanrei_id | `hanrei_id` |
| B | 参照法条枝番 | 判例内の引用順。引用が複数のときだけ1から表示 |
| C | 参照結果枝番 | `reference_index` は0始まり。複数結果だけ1を足して表示 |
| D | 参照法条（原文・単位別） | `layer_1_cited_law.citation_text` |
| E | 法令名・法令番号等（原文） | `source_text.law_designation` |
| F | 修飾表現（原文） | `source_text.qualifier` |
| G | 条項（原文） | `source_text.provision` |
| H | 参照法条の補正理由 | `correction_reasons` |
| L | 法令名・法令番号等（補正） | `layer_1_cited_law.resolved_law_designation` |
| M | 修飾表現の適用時点・条件（解析・補正） | `layer_2_version_qualifier` の時点・関係 |
| N | 修飾法令の法令ID（日本法令索引） | `qualifying_laws[].law_key` のID |
| O | 修飾法令の法令名（日本法令索引） | 修飾法令の `ndl_law_name` |
| P | 修飾法令の法令番号等（日本法令索引） | 修飾法令の `ndl_law_number` |
| Q | 修飾法令の法令名・法令番号等（解析・補正） | `qualifying_laws[].law_designation` |
| R | 条項（解析・補正） | `layer_3_provision` の表示 |
| S | 本則・附則等 | 本則・附則・別表などの区分 |
| T | 条 | `Article` |
| U | 項 | `Paragraph` |
| V | 号 | `Item` |
| AC | 修飾法令の日本法令索引 | 最初の修飾法令の `ndl_law_index_url` |
| AD | 修飾法令の日本法令索引（2） | 2件目の修飾法令の `ndl_law_index_url` |

I～K列とW～AB列は、参照法令の `law_key` で引いた[法令情報](#法令カタログ)です。

- `source_text` の原文片は原文順の配列です。前の引用から条件を引き継ぐなど、その引用内に該当箇所がない場合や位置が不明の場合は空配列です。
- `law_key: null` は日本法令索引へのリンクなしを示します。名称や条項が分かる場合もあります。
- 修飾表現・条項の指定がなければそれぞれ `null` です。[補正理由](parsing-and-corrections.md#補正理由)は補正した結果だけに付きます。

### 修飾表現

`qualifier_text` は解析用です。前の引用からの引継ぎや複数区間の結合があるため、原文はF列で確認します。`qualifying_laws` は修飾法令の原文順の配列です。各要素は0始まりの `qualifier_index`、`law_key`、必要に応じて `law_designation` を持ちます。日付だけなら空配列です。複数の修飾法令はN～P列の各セルに原文順で改行して表示します。

条件の指定は次のうち最大一つです。

- `relation` は `before_amendment`、`after_amendment`、`repeal`、`amendment_provision`、`before_commencement` のいずれかです。廃止のときだけ `reference_context` に `before_repeal` または `after_repeal` が必要です。
- `version_conditions` は `qualifier_index` と `relation` の組の配列です。`condition_operator` の `intersection` はすべて、`union` はいずれかを意味します。
- `on_or_before` は日付の上限です。
- `effective_date` は明示された施行日（YYYY-MM-DD）です。

### 条項

`path` は上位からの階層です。条・項・号の `Num` は文字列です。[その他の階層](../src/court_a_fields.py)のほか、見出しは `heading`、前段・後段等は `sentence_parts`（`after_path_index`、`sentence_part_type`、`raw`）、未構造の部分は `unstructured`（`raw`、`reason`）に収録します。

本則条の照合には先頭が `Article` の位置を使います。`parts`・`grouped_locations` は各位置、`range`（`start`、`end`、`raw`）は両端が対象です。ExcelのS～V列は共通の階層だけを表示し、条をまたぐとT列は空欄です。

## 裁判書において参照された法条

`law_references` は文書内の `source_id` 順です。`reflaw` は `law:` に続く原始コードです。`reflawCore` はそのうち判断の中でも参照されたコードにだけ付きます。同じ参照を二重に数えません。

| 列 | 見出し | JSONの項目・表示方法 |
|---|---|---|
| A | hanrei_id | `hanrei_id` |
| B | 法令枝番 | `source_id` 順。複数の出典があるときだけ1始まり |
| C | 参照された法令・条項コード | `reflaw` |
| D | 判断の中で参照している法令 | `reflawCore` があるとき「◯」 |
| E | 法令・条項の補正理由 | 適用した `correction_reason` の[表示名](parsing-and-corrections.md#補正理由) |
| I | 条項（解析・補正） | 補正適用後の条項。附則や「条まで同定」「項まで同定」を併記 |
| J | 条 | 条項配列の第1要素 |
| K | 項 | 第2要素 |
| L | 号 | 第3要素 |

F～H列とM～R列は、補正適用後の[法令情報](#法令カタログ)です。

`base_law_key`、`base_provision` は補正前の値です。条項は条・項・号の順に文字列か `null` を並べた配列で、条項がない場合などは配列全体が `null` です。`base_provision_scope` は `supplementary` が附則、`unconfirmed` が区分未確定です。

`court_b_corrections` には `source_id` と `correction_reason`、必要に応じて `corrected_law_key`、`corrected_provision`、`provision_limited`、`requires_correction_source_ids` が入ります。Excelは[すべての補正を適用した結果](parsing-and-corrections.md#判例の知識グラフ)です。

## 法令カタログ

`law_key` は日本法令索引の編とIDの組です。本編は `["NDL_LAW_INDEX", "0000058508"]` のように10桁、明治前期編は `NDL_LAW_INDEX_EARLY_MEIJI` と8桁のIDを使います。

| 収録先 | 範囲と項目 |
|---|---|
| 判例JSONの `law_catalog` | 参照法令、修飾法令、判例の知識グラフの補正前後の法令。下表の項目を収録 |
| `law-catalog.json.gz` の `laws` | 本編と明治前期編の収録分。各要素は `law_key`、`ndl_law_name`、`ndl_law_number`、`ndl_law_index_url`、`egov_law_ids`、`nagoya_document_ids` |
| 同ファイルの `unmatched` | 日本法令索引との対応が未確定の `egov_law_ids` と `nagoya_document_ids` |

| 参照法条 | 裁判書において参照された法条 | 見出し | 法令情報 |
|---|---|---|---|
| I | F | 法令ID（日本法令索引） | `law_key[1]` |
| J | G | 法令名（日本法令索引） | `ndl_law_name` |
| K | H | 法令番号等（日本法令索引） | `ndl_law_number` |
| W | M | 法令ID（e-Gov） | `egov_law_id` |
| X | N | 日本法令索引 | `ndl_law_index_url` |
| Y | O | e-Gov法令検索 | `egov_law_url` |
| Z | P | 法令データベース | `nagoya_law_database_url` |
| AA | Q | Wikipedia | `wikipedia_url` |
| AB | R | DBpedia | `dbpedia_url` |

判例JSONで対応がない項目は `null` です。判例JSONの法令に付くWikipedia・DBpediaのリンクは「判例の知識グラフ」に由来します。独立ファイルには含めません。

独立ファイルの `laws` は法令キー順です。資料IDは提供元ごとに重複を除いた文字列順の配列です。以下のURLの末尾にIDを付けて参照できます。

- e-Gov法令検索　`https://laws.e-gov.go.jp/law/`
- 名古屋大学「法令データベース」　`https://jahis.law.nagoya-u.ac.jp/lawdb/l/`

## 条文から判例を探す

例として、「裁判例検索」の参照法条から地方公務員災害補償法（e-Gov法令ID `342AC0000000121`）の本則第31条を参照する判例を探します（項・号の指定があるものを含みます）。

### Excelで探す

1. 「参照法条」シートで「法令ID（e-Gov）」を `342AC0000000121`、「本則・附則等」を「本則」、「条」を `31` に絞り込みます。
2. 該当行の `hanrei_id` で「最高裁判例」シートを検索します。

条をまたぐ範囲指定は「条」列が空欄になるため、範囲の両端も含めるときは「条」の絞り込みを外して「条項（解析・補正）」列を確認します。

### Pythonで探す

`jcl-data.json.gz` と同じディレクトリで実行します（範囲指定は両端を調べます）。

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

### 判例の知識グラフの補正を適用する（Python）

JSON の `court_b_rdf.law_references[]` は基礎値（補正前）を保持しています。`court_b_corrections` を適用するときは、キー省略（基礎値を維持）と明示的な `null`（国内法リンク解除）を区別し、依存先（`requires_correction_source_ids`）を含めて評価します。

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
            law_key = rule["corrected_law_key"]  # None の場合は国内法リンク解除
        if "corrected_provision" in rule:
            provision = rule["corrected_provision"]
        limited = rule.get("provision_limited", False)
    return law_key, provision, limited
```

## 参照法条の一覧

[公開JSONL](../snapshots/court-a-references.jsonl) は「裁判例検索」の参照法条を解析・補正した1結果につき1行です。判例JSONとは `citation_key` と `reference_index` の組で照合します。

`layer_1_cited_law.law_designation` は解析に用いた名称・番号等の文字列です。判例JSONにある書誌、引用全文、原文片の配列、判例の知識グラフの参照先は含みません。
