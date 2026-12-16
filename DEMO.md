# EduRadar Demo Script (7 min 45 sec)

> **Demo rules:**
> - **Never** show `raw/`, real `out/` files, or any real commenter names, profile URLs, handles, or comment text. Use synthetic fixtures (`tests/fixtures/`) only.
> - **Do not** claim the live Apify fetch path is verified (it is not verified; the demo runs from cache).
> - **Do not** call the `n = 8` agreement numbers conclusive.

---

## 1. Problem & Assignment (0:00 – 0:30, 30s)
- **Goal:** Identify and prioritize LinkedIn commenters who are close to K–12 school buying decisions (school leaders, owners/trustees, education consultants, school-network professionals) for EDXSO outreach.
- **Core challenge:** Real LinkedIn post exports are noisy (duplicate posts, low-engagement posts, hiring-post skew, missing headlines, nested replies, and personal data that must not be leaked).
- **Solution:** An offline-first, 6-stage pipeline with deterministic attribution, strict LLM schema/evidence validation, and reproducible evaluation.

---

## 2. Architecture (0:30 – 1:30, 60s)
Walk through the 6 stages in `README.md` / `cli.py`:
1. `fetch` (`fetch_posts.py`): Loads cached post search results (live Apify blocked by `ACTOR_SCHEMA_VERIFIED = False`).
2. `clean` (`clean.py`): Re-sorts by `postedAt.timestamp`, deduplicates text, enforces `>= 2` comments and one post per author, applies `selected_posts.json`.
3. `comments` (`fetch_comments.py`): Attributes comments via `postId` and `query.post` (never row order).
4. `commenters` (`build_commenters.py`): Flattens replies (`is_reply`, `parent_comment_id`), deduplicates by normalized profile URL, drops picture fields, derives weak `country_hint` (never used to score).
5. `rank` (`ranker/`): Sends anonymized payloads (`id`, `headline`, `country_hint`, `comment_texts`, `post_snippets` — no `name` or `profile_url` fields) to Gemini via `LLMClient`, validates JSON + category enum + verbatim evidence, caches by SHA-256 hash.
6. `export` (`export.py`): Writes formula-safe UTF-8-BOM CSV + coverage-annotated JSON.

---

## 3. Run `cli.py` in Cache Mode on Synthetic Fixtures (1:30 – 2:30, 60s)
Explain that in production/local cache mode the `README.md` command is:
`python3 cli.py --from-cache raw --comments-file raw/raw_comments_2.json --out out`
Say aloud before running:
> "This is a synthetic commenter with a hand-seeded cache row, used to show the pipeline offline. It is not a real model result."

For the live demo, run the exact same CLI flags against a synthetic fixture directory in `/tmp/eduradar_demo` (so zero real data is touched), importing `_cache_key` from `ranker/rank.py` so the seeded cache row matches what `cli.py` looks up:

```bash
python3 - <<'EOF'
import json
from pathlib import Path
from clean import clean_posts
from fetch_comments import attribute_comments
from build_commenters import build_commenters
from ranker.rank import _cache_key, _resolve_texts

cdir = Path("/tmp/eduradar_demo/cache")
cdir.mkdir(parents=True, exist_ok=True)
posts = [{
    "id": "1000000001",
    "linkedinUrl": "https://www.linkedin.com/posts/u1_activity-1000000001",
    "content": "K12 B2B Sales discussion on school procurement.",
    "author": {"name": "Author One"},
    "postedAt": {"timestamp": 1700000000000, "date": "2026-12-01"},
    "engagement": {"comments": 2},
}]
(cdir / "posts_demo.json").write_text(json.dumps(posts), encoding="utf-8")
comments = [{
    "postId": "1000000001",
    "commentary": "I advise 5 K12 schools on curriculum buying.",
    "createdAt": "2026-12-02",
    "actor": {"name": "Synth Commenter", "linkedinUrl": "https://in.linkedin.com/in/synth1", "position": "Education Advisor"},
}]
cfile = cdir / "comments_demo.json"
cfile.write_text(json.dumps(comments), encoding="utf-8")
selected = clean_posts(posts)
attributed, _ = attribute_comments(comments, selected)
built = build_commenters(attributed, selected)
rubric = Path("ranker/rubric.md").read_text(encoding="utf-8")
c = built["commenters"][0]
comment_texts, post_snippets = _resolve_texts(c, built["comments"], selected)
key = _cache_key({
    "headline": c.get("headline"),
    "country_hint": c.get("country_hint"),
    "comment_texts": comment_texts,
    "post_snippets": post_snippets,
}, rubric, "offline-cache")
(cdir / "rank_cache.json").write_text(json.dumps({
    key: {
        "score": 8,
        "category": "education_consultant",
        "indicators": ["advise 5 K12 schools"],
        "evidence": ["I advise 5 K12 schools on curriculum buying."],
        "reason": "Advises multiple K12 schools on buying.",
        "confidence": "high",
        "evidence_unverified": False,
        "error": None,
    }
}), encoding="utf-8")
EOF
```

Then run the CLI command:
```bash
python3 cli.py --from-cache /tmp/eduradar_demo/cache --comments-file /tmp/eduradar_demo/cache/comments_demo.json --out /tmp/eduradar_demo/out
```

Point out the stage-by-stage JSON count logs (no names, URLs, or text printed).

---

## 4. Open the Offline HTML Viewer on Synthetic Fixture Data (2:30 – 4:00, 90s)
Generate and inspect the viewer from `tests/fixtures/ranked_sample.json`:

```bash
python3 make_viewer.py --input tests/fixtures/ranked_sample.json --out /tmp/eduradar_demo/viewer.html
```

Walk through in the browser:
- **Sorting:** Ranked rows sorted by score/confidence (and note deterministic alphabetical tiebreak by `commenter_name`).
- **Filters:** Score threshold, category filter, confidence filter, and toggling **"Show unscored"** to show/hide `null`-score rows.
- **Excluded section:** Scroll to the bottom to show the **"Excluded from ranking"** section (`is_post_author=True` rows kept out of scoring).
- **XSS / HTML safety:** Point out that the fixture row containing `<script>alert(1)</script>` renders harmlessly as plain text (embedded JSON escapes `<`/`>` as `\u003c`/`\u003e` and DOM rendering uses `textContent`, zero `innerHTML`).

---

## 5. CSV Columns & Post-to-Commenter Traceability (4:00 – 4:45, 45s)
Inspect the CSV header generated in `/tmp/eduradar_demo/out/eduradar_results.csv`:

```bash
head -1 /tmp/eduradar_demo/out/eduradar_results.csv
```

Highlight:
- Exact 16 columns: `post_url`, `post_author`, `post_date`, `commenter_name`, `commenter_profile_url`, `headline`, `country_hint`, `comment_text`, `score`, `category`, `indicators`, `reason`, `confidence`, `is_post_author`, `evidence_unverified`, `error`.
- One row per `(post, commenter)` pair for outreach traceability.
- UTF-8 BOM (`utf-8-sig`) for Excel and CSV formula-injection neutralization (`=`, `+`, `-`, `@` prefixed with `'`).

---

## 6. AI Method, Rubric & Evidence Verification (4:45 – 5:45, 60s)
- **Rubric (`ranker/rubric.md`):** Frozen with `# AUTHOR: Anand`; defines `0–10` / `null` bands and confidence levels.
- **Strict JSON + Enum:** `ranker/prompt.py` constrains `category` to the 10-value `VALID_CATEGORIES` enum; invalid JSON or category triggers one retry then records an error.
- **Verbatim Evidence Check (`ranker/rank.py`):** Every quote in `evidence` must appear verbatim as a substring of the anonymized input; non-verbatim quotes are dropped and flagged `evidence_unverified=True`.
- **Quota & Cache Safety:** SHA-256 cache key covers anonymized prompt, `rubric.md`, prompt template hash, and model name; per-row cache persistence + clean HTTP `429` exit code `2` allow exact resume.

---

## 7. Honest Evaluation Summary (5:45 – 6:45, 60s)
- State clearly: **Partial `n = 8` run** (`8` of `15` labelled commenters ranked; `14` of `28` total commenters ranked) because the free-tier Gemini quota was exhausted (HTTP `429`, exit code `2`). The `8` ranked rows are the cached subset, not a random sample.
- Cite the `agreement.py` aggregates from `NOTE.md` without overclaiming:
  - Null-handling agreement: `87.5% (7/8)` (`both_scored=5`, `both_null=2`, `human_null_model_scored=1 [L12]`).
  - `MAD=3.800`, `within_2=20.0%`, `Spearman=0.2368 (n=5)` — **too noisy at `n=5` to support conclusions**.
  - `Top-5 overlap: 5/5` is trivial because `both_scored=5`.

---

## 8. Limitations & Responsible Use (6:45 – 7:45, 60s)
- **Live fetch not verified:** Demo runs from cache; `ACTOR_SCHEMA_VERIFIED = False` blocks live Apify stages.
- **Scraper provenance:** Third-party Apify actors (comments actor has 1 total user and no ratings); run-to-run capture varied (`25/30` vs `28+2/30`).
- **Privacy & data handling:** `raw/` and `out/` are gitignored; `name` and `profile_url` fields are stripped before LLM calls (though free-text headlines/comments are not redacted).
- **Compliant production path:** Replace third-party scrapers with LinkedIn's official APIs, partner access, or user-consented data collection.
