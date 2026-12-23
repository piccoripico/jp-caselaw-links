# 環境構築・ビルド

日本語 | [English](build.en.md)

手元の入力データから[配布ファイル](../README.md#配布ファイル)を生成する手順です。

## 1. 環境構築とテスト

事前に **Python 3.13.5** を用意し、リポジトリのルートで仮想環境（`.venv`）を作成します。`--version` で末尾の版まで `3.13.5` であることを確認してください。単体テストは外部の入力データなしでも実行できます。

**Windows（PowerShell）**

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

**macOS・Linux**

```sh
python3.13 -m venv .venv
.venv/bin/python --version
.venv/bin/python -m pip install --require-hashes -r requirements.txt
.venv/bin/python -m unittest discover -s tests
```

※ 以降のコマンド例は Windows（PowerShell）表記です。macOS・Linux では `.\.venv\Scripts\python.exe` を `.venv/bin/python` に読み替えてください。

## 2. 入力ファイルの配置

[入力定義](../config/release-inputs.json)の `inputs` に、リポジトリルートからの相対パスと各ファイルの SHA-256 が記載されています。

- **リポジトリに同梱（そのまま使用）**：`a`、`b`、`aliases`、`designations`、`links`（個別補正・辞書・対応表）。改行コードを含めて変更せずに使います。
- **各自で配置（ZIP・gzip は展開せずに配置）**：以下の入力データを `inputs` の指定パスに置きます。

| 分類 | 入力キー | 形式 |
|---|---|---|
| 判例の知識グラフ（配布物をそのまま配置） | `rdf`、`caseinfo`、`dbpedia`、`ontology` | 同一版の `hanrei_public.ttl.gz`、`caseinfo.ttl.gz`、`dbpedia.ttl.gz`、`ontology.ttl` |
| 判例解説刊行物目次リスト（配布物をそのまま配置） | `commentary_publications` | `hanrei-publications-toc-list.json.gz` |
| e-Gov法令検索・名古屋大学（配布物をそのまま配置） | `egov`、`nagoya` | 提供元の XML 一括 ZIP |
| 裁判例検索（所定形式で用意） | `raw`、`selection`、`cases` | 詳細HTMLを格納した SQLite、対象一覧 CSV、取込済み原始 DB |
| 日本法令索引（所定形式で用意） | `ndl`、`early` | 本編全件の SQLite、明治前期編の JSON |

各入力の形式仕様：

- **裁判例検索**：[`src/court_a_raw.py`](../src/court_a_raw.py) のスキーマに沿った HTML 格納 SQLite（`raw`）と、展開後 HTML に対する `hanrei_id,html_sha256,html_bytes` の一覧 CSV（`selection`）から、後述の `scripts.import_court_a` で原始 DB（`cases`）を作成します。
- **日本法令索引**：本編（`ndl`）は [`src/law_identity.py`](../src/law_identity.py) が読み取る全件版 SQLite（`settings` に `mode=full`、`result_page` と `result_row`）。明治前期編（`early`）は8桁のID文字列をキーに `[法令名, 法令番号等, 詳細URL]` を格納した UTF-8 JSON です。
- **法令XML**：e-Gov の ZIP 直下にある `all_law_list.csv`（「法令ID」「法令名」「法令番号」）と、名古屋大学の ZIP 内の XML ファイル名および `Law` 要素の制定番号を読み取ります。

## 3. 配布ファイルの生成（同じ版の再現）

`config/release-inputs.json` と同じ版の入力データが揃っていれば、次のコマンドだけで入力検査・生成・検証・パッケージ化まで完結します。

```powershell
.\.venv\Scripts\python.exe -m scripts.package_release
```

既定では[版設定](../config/release.json)の `release_tag` を使い、未作成の `data/releases/<release_tag>/` に出力します。

- `data/releases/<release_tag>/dist/`：配布ファイル4点（`jcl-data.xlsx`、`jcl-data.json.gz`、`law-catalog.json.gz`、`manifest.json`）
- `data/releases/<release_tag>/verification/`：判例JSONの検証記録

正常終了すると、出力先ディレクトリ・配布ファイル4点・検証記録のパスを標準出力に表示します。

```text
出力先: <出力先ディレクトリ>
配布ファイル: <出力先ディレクトリ>/dist
  - jcl-data.xlsx
  - jcl-data.json.gz
  - law-catalog.json.gz
  - manifest.json
検証記録: <出力先ディレクトリ>/verification
```

別の場所に出力したい場合は、同じドライブ上の未作成ディレクトリを `--output` で指定します。

## 4. 新しい入力データで版を更新する場合

入力データを差し替えて新しい版を作成するときは、次の手順で設定と[参照法条の一覧](../snapshots/court-a-references.jsonl)を更新してから `scripts.package_release` を実行します。

### 手順1：裁判例検索の原始DBを作成し、プロファイルを得る

`DIR` は `raw.sqlite3` と `selected.csv` を置いたディレクトリに置き換えてください。

```powershell
.\.venv\Scripts\python.exe -m scripts.import_court_a DIR/raw.sqlite3 DIR/selected.csv DIR/cases.sqlite3
.\.venv\Scripts\python.exe -c "import json; from pathlib import Path; from src.source_inputs import database_profile; print(json.dumps(database_profile(Path('DIR/cases.sqlite3')), indent=2))"
```

### 手順2：版設定と入力定義を更新する

1. [版設定](../config/release.json) の `release_tag`、`data_version`、`published_at`、`rdf_sha256`（圧縮したままの `rdf` の SHA-256）、`commentary_publications_sha256`（圧縮したままの `commentary_publications` の SHA-256）、`sources` を更新します。
2. [入力定義](../config/release-inputs.json) の `data_version`、`release_sha256`（更新後の `config/release.json` の SHA-256）、`scope`（対象判例数 `selected` を含む）、各入力の `path`・`sha256`、および手順1で得た `court_a_profile` を更新します。
3. 更新後、`unittest discover -s tests` を実行し、`config/` の整合性テストが通ることを確認します。

### 手順3：検証ビルドと参照法条一覧の更新

未使用の `dist/`・`data/work/`・`data/verification/current` で中間ビルドと検証を実行します。

```powershell
.\.venv\Scripts\python.exe -m scripts.prepare_inputs --output data/inputs.json
.\.venv\Scripts\python.exe -m scripts.build_release --inputs data/inputs.json --output dist
.\.venv\Scripts\python.exe -m scripts.verify_release --inputs data/inputs.json --dist dist --output data/verification/current
```

生成された `data/work/cases/court-a-references.jsonl` と既存の [`snapshots/court-a-references.jsonl`](../snapshots/court-a-references.jsonl) の差分を確認し、[解析・補正](parsing-and-corrections.md)の見直しを終えたら一覧を更新します（両者が不一致のままでは `scripts.package_release` が停止します）。

```powershell
Copy-Item data/work/cases/court-a-references.jsonl snapshots/court-a-references.jsonl
```

※ macOS・Linux では `cp data/work/cases/court-a-references.jsonl snapshots/court-a-references.jsonl` を実行します。

### 手順4：配布ファイルを生成する

手順3まで完了したら、「3. 配布ファイルの生成」と同じコマンド（`scripts.package_release`）を実行して最終配布物を出力します。

### 補足：更新前後の差分審査（任意）

前回のビルドと新しいビルドの差分を網羅的に審査したい場合は、各ビルド後に `scripts.freeze_baseline` で比較基準を保存し、`scripts.review_update` で差分シートを出力できます。

原本は `data/raw/` の版別パスに置きます。`data/snapshots/<版>/` の比較元は同じ `data/` 配下の `raw/` を参照します。審査が終わるまで旧版の原本を変更しません。別の作業先に移す際もこの配置を保ち、参照する原本を一緒に用意します。

比較元には設定・辞書・補正・生成記録と審査に使う中間結果を保存します。固定時は全成果物を検査し、検証用の `dist/` 3点と `court-a-references.jsonl`、`court-b-corrections.jsonl`は指紋だけを残します。表示される `baseline.json` のSHA-256を別に保管してください。

```powershell
# ビルド直後に比較基準を保存（標準出力のハッシュを控える）
.\.venv\Scripts\python.exe -m scripts.freeze_baseline --inputs data/inputs.json --output data/snapshots/v1.0.0

# 旧版・新版の比較基準を照合して差分シートを作成
.\.venv\Scripts\python.exe -m scripts.review_update --baseline data/snapshots/v1.0.0 --baseline-sha256 <旧ハッシュ> --candidate data/snapshots/v2.0.0 --candidate-sha256 <新ハッシュ> --output data/review/v2.0.0
```
