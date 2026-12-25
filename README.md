# EduRadar

Offline-first pipeline for discovering, deduplicating, ranking, and exporting LinkedIn post commenters for EDXSO's K–12 school-network outreach.

> **Status:** Live fetch path: NOT verified; the demo runs from cache.

## Demo
- Demo video (silent screen recording): https://youtu.be/pFxaC4926M8
- Written script: [DEMO.md](DEMO.md)(incase you wanna see what I would speak)
- The demo uses synthetic fixtures only; no real commenter data is shown.

## Hosted demo
- URL: https://eduradar-9vksa2ax5tqvd3pzq4jjkv.streamlit.app/
- Run locally (uses synthetic data in `tests/fixtures/ranked_sample.json` only; no live fetch, no uploads, no secrets):
  ```bash
  pip install -r requirements-demo.txt
  streamlit run app.py
  ```
- Shows header counts, filterable ranked commenter table, `"insufficient evidence"` unscored rows, `"Excluded from ranking"` table, and CSV/JSON downloads of shown rows.

## What it does
1. **Fetch & clean posts** (`fetch_posts.py`, `clean.py`): Loads search results for a phrase (demo: `"K12 B2B Sales"`), re-sorts by `postedAt.timestamp` descending, deduplicates identical text (keeping the copy with the most comments), keeps posts with `>= 2` comments and one post per author, and applies manual post selection (`selected_posts.json`).
2. **Fetch & attribute comments** (`fetch_comments.py`): Loads cached comment exports (`--comments-file`) and attributes each row to its source post via `postId` / `query.post` (never row order or comment ID alone).
3. **Build commenters** (`build_commenters.py`): Flattens nested replies (`is_reply`, `parent_comment_id`), deduplicates commenters by cleaned profile URL (query string stripped, lowercased, no trailing slash), treats `"Professional on LinkedIn"` as missing (`None`), derives weak `country_hint` from profile subdomain, flags `is_post_author`, and drops picture/image fields.
4. **Rank commenters** (`ranker/`): Evaluates anonymized commenter payloads (`id`, `headline`, `country_hint`, `comment_texts`, `post_snippets`) against `ranker/rubric.md` via `LLMClient` (`google-genai`), enforces a strict JSON schema + category enum + verbatim-evidence verification, caches by SHA-256 hash, paces calls (`LLM_CALL_DELAY_SECONDS`, default `8`s), and exits cleanly with code `2` on HTTP `429`.
5. **Export** (`export.py`): Writes `out/eduradar_results.csv` (UTF-8 BOM, formula-injection sanitized) and `out/eduradar_results.json` (per-post coverage + rows).

## Architecture
```mermaid
flowchart TB
    subgraph Pipeline["Pipeline stages"]
        direction LR
        A["fetch_posts.py"] --> B["clean.py"] --> C["fetch_comments.py"] --> D["build_commenters.py"] --> E["ranker/rank.py +<br/>rubric.md"] --> F["export.py<br/>(CSV + JSON)"]
    end

    RAW["raw/<br/>(gitignored, personal data)"] --> A
    RAW --> C
    APIFY["Apify actors<br/>(third-party, live path NOT verified)"] -. "live only" .-> A
    APIFY -. "live only" .-> C

    E <-->|"anonymised input / JSON result<br/>(live only)"| GEMINI["Gemini API<br/>(google-genai, live only)"]
    E <-->|"read/write; cache hit = no call"| CACHE["rank_cache.json<br/>(SHA-256 key: input + rubric + template + model)"]
    F --> OUT["out/<br/>(gitignored)"]
```

## Setup (fresh clone)
Requires Python `3.13+`.
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```
Populate `.env` with your credentials if running `--live`:
- `APIFY_TOKEN`
- `LLM_API_KEY`
- `LLM_MODEL`
- `LLM_CALL_DELAY_SECONDS` (optional, default `8`)

## How to run
### 1. Cache mode (default, offline)
`--comments-file` is required in cache mode:
```bash
python3 cli.py --from-cache raw --comments-file raw/raw_comments_2.json --out out
```
Run a single stage (e.g. `clean`, `comments`, `commenters`, `rank`, `export`):
```bash
python3 cli.py --from-cache raw --comments-file raw/raw_comments_2.json --stage export --out out
```
Standalone ranking runner and label/agreement tools:
```bash
python3 make_label_sheet.py --help
python3 run_rank.py --help
python3 clean.py --help
```

### 2. Live mode (`--live`)
Live Apify stages (`fetch`, `comments`) are blocked while `ACTOR_SCHEMA_VERIFIED = False` in `fetch_comments.py`. Live ranking (`--stage rank --live` or `python3 run_rank.py --live`) requires `# AUTHOR: ` on line 1 of `ranker/rubric.md` and `<= 30` commenters:
```bash
python3 cli.py --stage rank --live --from-cache raw --comments-file raw/raw_comments_2.json
python3 run_rank.py --live
```
If the LLM API returns HTTP `429`, the runner exits with code `2` after persisting completed rows to `raw/rank_cache.json`; re-running resumes from cache.

## Outputs
- `out/eduradar_results.csv` (UTF-8 with BOM; cells starting with `=`, `+`, `-`, `@` are prefixed with `'`):
  `post_url`, `post_author`, `post_date`, `commenter_name`, `commenter_profile_url`, `headline`, `country_hint`, `comment_text`, `score`, `category`, `indicators`, `reason`, `confidence`, `is_post_author`, `evidence_unverified`, `error`.
  One row per `(post, commenter)` pair; `is_post_author=True` rows are included with empty `score`.
- `out/eduradar_results.json`:
  `{"posts": [{"post_url", "author", "date", "displayed_comment_count", "captured_count", "coverage_pct"}], "rows": [...]}`.

## Viewer
Generate a self-contained, offline HTML viewer from any export JSON (output goes in `out/`, which is gitignored; **contains personal data when generated from real results — do not share**):
```bash
python3 make_viewer.py --input out/eduradar_results.json --out out/eduradar_viewer.html
```

## Tests
All unit and synthetic integration tests run offline without network calls (real-data checks skip cleanly with `SKIP: raw/ not present` on a fresh clone):
```bash
python3 test_clean.py
python3 test_fetch_comments.py
python3 test_build_commenters.py
python3 ranker/test_rank.py
python3 test_run_rank.py
python3 test_export.py
python3 test_agreement.py
python3 make_label_sheet.py --test
python3 test_cli.py
```

## Data handling
- `raw/`, `out/`, and `.env` are gitignored so personal data and secrets are never committed.
- Processed personal data: public LinkedIn post URLs, commenter display names, profile URLs, headlines/positions, and comment text. Avatar/picture URLs and reaction lists are dropped.
- The `name` and `profile_url` fields are stripped before the LLM sees input (`ranker/prompt.py` sends only a sequential `id`, `headline`, `country_hint`, `comment_texts`, and `post_snippets`); names, handles, and links that appear inside free-text headlines or comments are not redacted.

## Limitations
- Third-party scraper provenance and incomplete comment capture (`25/30` in run 1, `28` top-level + `2` replies in run 2).
- Hiring-post bias in phrase search results and sparse evidence in short comments.
- Weak subdomain `country_hint` (never used for scoring).
- Manual post selection (`selected_posts.json`) and small hand-labelled evaluation sample (`n=15`).

See [NOTE.md](NOTE.md) for full technical details and evaluation.

## Responsible use
- **Third-party scrapers**:
  - Posts actor (`harvestapi/linkedin-post-search`): `"Search LinkedIn Posts with advanced filters by target profiles or companies. No cookies or account required."` (Apify page, checked 2026-12-16)
  - Comments actor (`jobscrawler/linkedin-post-comments`): `"No cookies or account required : Access comments data without sharing cookies or risking account restrictions"` (Apify page, checked 2026-12-16). Note: the actor page shows **1 total user and no ratings** (provider not independently verified).
- **Compliant production path**: Replace third-party scrapers with official LinkedIn APIs / partner access, licensed B2B data providers, or user-consented/user-supplied post URLs and exports.
