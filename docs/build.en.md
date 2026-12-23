# Setup and build

[日本語](build.md) | English

Build the [release files](../README.en.md#release-files) from your own copies of the input files.

## 1. Environment setup and tests

Install **Python 3.13.5** beforehand, then create a virtual environment (`.venv`) in the repository root. Verify with `--version` that the exact version is `3.13.5`. Unit tests run without external input files.

**Windows (PowerShell)**

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests
```

**macOS and Linux**

```sh
python3.13 -m venv .venv
.venv/bin/python --version
.venv/bin/python -m pip install --require-hashes -r requirements.txt
.venv/bin/python -m unittest discover -s tests
```

The remaining examples use Windows (PowerShell). On macOS and Linux, replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`.

## 2. Place the input files

In the [input definition](../config/release-inputs.json), `inputs` lists each file's path relative to the repository root and its SHA-256 hash.

- **Included in this repository (use as-is)**: `a`, `b`, `aliases`, `designations`, and `links` (corrections, dictionaries, and mappings). Keep their original line endings unchanged.
- **Supplied locally (keep ZIP and gzip files compressed)**: Place the following files at the paths listed under `inputs`.

| Category | Input keys | Format |
|---|---|---|
| Case Law Knowledge Graph (use upstream files as-is) | `rdf`, `caseinfo`, `dbpedia`, `ontology` | `hanrei_public.ttl.gz`, `caseinfo.ttl.gz`, `dbpedia.ttl.gz`, and `ontology.ttl` from the same release |
| Table of Contents List of Japanese Case Commentary Publications (use upstream file as-is) | `commentary_publications` | `hanrei-publications-toc-list.json.gz` |
| e-Gov Law Search and Nagoya University (use upstream files as-is) | `egov`, `nagoya` | Bulk XML ZIP archives from the providers |
| Case Search (prepare in the required format) | `raw`, `selection`, `cases` | SQLite archive of detail HTML pages, target case CSV, and imported source database |
| NDL index (prepare in the required format) | `ndl`, `early` | SQLite database of the full main index and JSON for the early Meiji index |

Format notes:

- **Case Search**: Build the source database (`cases`) with `scripts.import_court_a` from the HTML SQLite archive (`raw`, schema in [`src/court_a_raw.py`](../src/court_a_raw.py)) and the selection CSV (`selection`, columns `hanrei_id,html_sha256,html_bytes` computed on decompressed HTML).
- **NDL index**: The main index (`ndl`) is a full SQLite database read by [`src/law_identity.py`](../src/law_identity.py) (`mode=full` in `settings`, with `result_page` and `result_row`). The early Meiji file (`early`) is UTF-8 JSON mapping each eight-digit ID string to `[title, law number or equivalent, detail URL]`.
- **Law XML**: Reads the law ID (法令ID), title (法令名), and number (法令番号) from `all_law_list.csv` at the root of the e-Gov ZIP, and reads XML filenames and enactment numbers from `Law` elements in the Nagoya University ZIP.

## 3. Build the release files (reproducing the same edition)

Once all input files matching `config/release-inputs.json` are in place, a single command validates the inputs, builds and verifies the data, and packages all release files:

```powershell
.\.venv\Scripts\python.exe -m scripts.package_release
```

By default, it reads `release_tag` from the [release settings](../config/release.json) and writes to a new directory `data/releases/<release_tag>/` (which must not already exist):

- `data/releases/<release_tag>/dist/`: The four release files (`jcl-data.xlsx`, `jcl-data.json.gz`, `law-catalog.json.gz`, `manifest.json`)
- `data/releases/<release_tag>/verification/`: Verification records for the case JSON

On successful completion, the command prints the output directory, the four release files, and the verification directory to standard output:

```text
出力先: <output directory>
配布ファイル: <output directory>/dist
  - jcl-data.xlsx
  - jcl-data.json.gz
  - law-catalog.json.gz
  - manifest.json
検証記録: <output directory>/verification
```

To write elsewhere, pass `--output` with a new directory on the same drive.

## 4. Updating with new input data

When updating to a new set of inputs, update the configuration and the [statutory citation list](../snapshots/court-a-references.jsonl) before running `scripts.package_release`.

### Step 1: Import the Case Search source database and compute its profile

Replace `DIR` with the directory containing `raw.sqlite3` and `selected.csv`:

```powershell
.\.venv\Scripts\python.exe -m scripts.import_court_a DIR/raw.sqlite3 DIR/selected.csv DIR/cases.sqlite3
.\.venv\Scripts\python.exe -c "import json; from pathlib import Path; from src.source_inputs import database_profile; print(json.dumps(database_profile(Path('DIR/cases.sqlite3')), indent=2))"
```

### Step 2: Update the release settings and input definition

1. Update `release_tag`, `data_version`, `published_at`, `rdf_sha256` (SHA-256 of the compressed `rdf` file), `commentary_publications_sha256` (SHA-256 of the compressed `commentary_publications` file), and `sources` in the [release settings](../config/release.json).
2. Update `data_version`, `release_sha256` (SHA-256 of the updated `config/release.json`), `scope` (including `selected`), each input's `path` and `sha256`, and `court_a_profile` (from Step 1) in the [input definition](../config/release-inputs.json).
3. Run `unittest discover -s tests` to confirm the configuration consistency checks pass.

### Step 3: Run a verification build and update the snapshot list

Run the intermediate build and verification using fresh `dist/`, `data/work/`, and `data/verification/current` paths:

```powershell
.\.venv\Scripts\python.exe -m scripts.prepare_inputs --output data/inputs.json
.\.venv\Scripts\python.exe -m scripts.build_release --inputs data/inputs.json --output dist
.\.venv\Scripts\python.exe -m scripts.verify_release --inputs data/inputs.json --dist dist --output data/verification/current
```

Compare `data/work/cases/court-a-references.jsonl` with [`snapshots/court-a-references.jsonl`](../snapshots/court-a-references.jsonl). After reviewing any differences against [Parsing and corrections](parsing-and-corrections.en.md), update the snapshot file (`scripts.package_release` stops if the two files differ):

```powershell
Copy-Item data/work/cases/court-a-references.jsonl snapshots/court-a-references.jsonl
```

On macOS and Linux, run `cp data/work/cases/court-a-references.jsonl snapshots/court-a-references.jsonl`.

### Step 4: Package the final release files

Run `scripts.package_release` as shown in Section 3 to produce the final release directory.

### Optional: Diff review between editions

To review all differences between a previous build and a new candidate build, freeze a baseline snapshot after each build with `scripts.freeze_baseline` and generate a review sheet with `scripts.review_update`:

Keep each input under its versioned path in `data/raw/`. A snapshot under `data/snapshots/<version>/` uses the adjacent `data/raw/` tree. Keep the previous inputs unchanged until the review is complete. When moving a snapshot, preserve that layout and include the inputs it references.

The snapshot stores the settings, dictionaries, corrections, build record and intermediate results used by the review. The build checks all outputs before freezing. Only the fingerprints of the three verification files in `dist/`, `court-a-references.jsonl` and `court-b-corrections.jsonl` are retained. Keep the printed SHA-256 of `baseline.json` separately.

```powershell
# Save a baseline right after building (note the SHA-256 printed to stdout)
.\.venv\Scripts\python.exe -m scripts.freeze_baseline --inputs data/inputs.json --output data/snapshots/v1.0.0

# Compare the previous and candidate baselines
.\.venv\Scripts\python.exe -m scripts.review_update --baseline data/snapshots/v1.0.0 --baseline-sha256 <OLD_SHA256> --candidate data/snapshots/v2.0.0 --candidate-sha256 <NEW_SHA256> --output data/review/v2.0.0
```
