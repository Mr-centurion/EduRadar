# EduRadar: Technical Note

## 1. Architecture
EduRadar is a 6-stage offline-first pipeline (`cli.py`):
`fetch` (`fetch_posts.py`) → `clean` (`clean.py`) → `comments` (`fetch_comments.py`) → `commenters` (`build_commenters.py`) → `rank` (`ranker/`) → `export` (`export.py`).

- **Cache-first & guarded live execution**: Without `--live`, no stage may touch the network (`--comments-file` is explicit; implicit newest-file discovery is disabled in the CLI). Live Apify stages (`fetch`, `comments`) are blocked while `ACTOR_SCHEMA_VERIFIED = False`. Live ranking (`--stage rank --live` / `run_rank.py --live`) requires `# AUTHOR: ` on line 1 of `ranker/rubric.md` and `<= 30` commenters.
- **Identity & traceability**: Posts are keyed by `post_id`; commenters are deduplicated by cleaned LinkedIn profile URL (query string stripped, lowercased, no trailing slash), never by display name, `actor.id`, or repeating `comment.id`. Export (`out/eduradar_results.csv` and `out/eduradar_results.json`) emits one row per `(post, commenter)` pair with per-post capture coverage (`captured_count` / `displayed_comment_count`).

## 2. Data Retrieval & Run-to-Run Variation
Two third-party Apify actors were used:
1. **Post search**: `harvestapi/linkedin-post-search` (`phrase="K12 B2B Sales"`, `postedLimit="month"`, `sortBy="date"`, `maxPosts=20`). Because `sortBy` was ignored upstream, `clean.py` re-sorts by `postedAt.timestamp` descending, deduplicates identical normalized text keeping the copy with the most comments, filters `comments >= 2`, and keeps one post per author. Five posts were manually selected into `selected_posts.json` (total `30` displayed comments).
2. **Comments**: `jobscrawler/linkedin-post-comments` on the 5 selected post URLs (`maxItems=0`, `$0.50` cap). Note: the actor page shows **1 total user and no ratings** (unproven provider).
   - **Run 1 (`raw_comments_1.json`)**: `scrapeReplies` off, short profile mode (`actor.position` returned `"Professional on LinkedIn"` on all rows). Captured `25/30` (`83.3%`): `5/6`, `3/6`, `7/8`, `8/8`, `2/2` (`25` unique commenters).
   - **Run 2 (`raw_comments_2.json`)**: `scrapeReplies` on, `profileScraperMode` `main`, `maxItems=0`. Captured `28` top-level comments + `2` nested replies = `30/30` displayed (`6/6`, `4/6`, `8/8`, `8/8`, `2/2` top-level; `29` unique commenters, `29/29` real headlines). Because multiple settings changed together, the effect of each is not isolated; notably, run 1 missed 3 top-level comments that run 2 returned.

## 3. AI/ML Method
- **Model & client**: Gemini via `google-genai` (`LLMClient` in `ranker/clients.py`, `temperature=0`, `response_mime_type="application/json"`). Transient HTTP `500`/`503` errors retry up to 2 times (`2s`, `4s`); `400`/`401`/`429` do not retry. On `429`, `ranker/rank.py` stops cleanly and `cli.py` / `run_rank.py` exit with code `2` so reruns resume from cache.
- **Anonymization & validation**: `ranker/prompt.py` strips the `name` and `profile_url` fields before the LLM sees input (sending only a sequential `id` `c001...`, `headline`, `country_hint`, `comment_texts`, and `post_snippets`); names, handles, and links that appear inside free-text headlines or comments are not redacted. Output must be valid JSON with `score` (`0-10` or `null`), `confidence` (`low|medium|high`), and `category` matching the 10-value enum (`VALID_CATEGORIES`). Invalid JSON/schema retries once before recording an error.
- **Evidence & caching**: Every `evidence` quote must be a verbatim substring of the model input (otherwise dropped and flagged `evidence_unverified=True`). Insufficient-evidence comments (e.g. `"interested, DM sent"` with no headline) receive `score=null`. `rank_cache.json` keys on SHA-256 of `(anonymized input + rubric.md text + prompt template hash + category enum + model_name)` and writes each successful row immediately. Inter-call pacing defaults to `8s` (`LLM_CALL_DELAY_SECONDS`), skipped on cache hits.

## 4. Ranking Logic
The full scoring rubric (`ranker/rubric.md`) is reproduced verbatim in Appendix A.

## 5. Evaluation (partial: 8 of 15 labelled commenters ranked, n=5 both-scored)
PARTIAL RUN: 8 of 15 labelled commenters were ranked because the free-tier Gemini quota was exhausted (HTTP 429, exit code 2); 14 of 28 commenters were ranked in total. The 8 are the ones that happened to be cached, not a random subset. Agreement was computed on these 8 only.

Fifteen non-post-author commenters were sampled with `random.seed(42)` (`make_label_sheet.py`, blind CSV without names or URLs) and compared against `out/ranked_partial.json` (gitignored, generated locally) using `agreement.py`. Top-5 overlap ties at 5th place are broken deterministically by `label_id` (arbitrary); ties in the HTML viewer (`make_viewer.py`) when `score` and `confidence` match are broken alphabetically by `commenter_name` (arbitrary).

- Labelling timing: I labelled the 15 commenters after the agent printed aggregate counts of an earlier run-1 ranking (row count and a score histogram only). I saw no per-commenter scores, categories or explanations. That ranking used the old rubric and covered a different commenter set than the run-2 sample, so it could not tell me how any labelled commenter would score.
- Label edits before agreement run: Scores were not changed (`0` score edits between `~/labels_before_fix.csv` and `raw/labels_sheet.csv`). Before the `agreement.py` run (`02:13:12`), `your_category` was normalized on `L06` (stripped trailing quote/newlines) and `L12` (lowercased `"Unknown"` to `"unknown"`).
- Counts: `total=8, human_scored=5, human_blank=3, model_null=2, both_scored=5`
- Four-way: `both_scored=5, human_scored_model_null=0, human_null_model_scored=1, both_null=2, null-handling agreement=87.5% (7/8)`
- Null disagreements: `human_scored_model_null=[], human_null_model_scored=[L12]`
- Category exact-match: `0/8 (0.0%)`
- Category note: 3 of the 8 category misses are rows where the human score was left blank (e.g., `job_seeker -> unknown` twice when the model returned `null`); the remaining 5 misses are category disagreements on scored rows (such as `education_entrepreneur -> education_sector_professional`/`vendor_pitch` and `school_network_professional -> recruiter_hiring_partner`).
- Score agreement (n=5): `MAD=3.800, within_2=20.0%, Spearman=0.2368 (n=5)`
- Top-5 overlap: `5/5 (trivial: both_scored=5, so the top 5 is every both-scored row)`
- False highs (model>=6, human<=3): `count=0`
- False lows (model<=3, human>=6): `count=1, ids=[L02]`
- Confidence check: `low n=0, medium n=1 MAD=1.000, high n=4 MAD=4.500`

With n=5 both-scored rows, Spearman and MAD are too noisy to support conclusions; the null-handling table is the more informative figure, also at n=8.

- Disagreement reading: On the 5 both-scored rows, MAD is 3.800 (4 high-confidence rows with MAD 4.500), with 0 false highs and 1 false low (`L02`). This reflects either the model conservatively discounting short text without explicit buying-authority quotes, or the higher human labels (`L02=6`, `L11=8`, `L06=10`) inferring fit beyond what is verbatim quotable under the frozen rubric.

## 6. Limitations
- **Scraper provenance**: Relies on third-party Apify actors; the comments actor has 1 total user and no ratings.
- **Run-to-run variation**: Comment capture varied (`25/30` vs `28+2/30`) with multiple settings changed simultaneously.
- **Hiring-post bias**: Phrase search (`"K12 B2B Sales"`) surfaces hiring posts, skewing commenters toward job seekers and recruiters.
- **Short text / low evidence**: Brief comments (`"interested, DM sent"`) provide insufficient signal for scoring without profile headlines.
- **LLM privacy & terms**: The `name` and `profile_url` fields are stripped before the LLM sees input; names, handles, and links that appear inside free-text headlines or comments are not redacted. Free-tier Gemini terms allow product-improvement use (confirmed: Google AI Studio pricing for `gemini-4-hydrogen` lists `"Used to improve our products": Yes` for the Free tier and `No` for the Paid tier, checked 2026-12-16).
- **Weak `country_hint`**: Derived solely from LinkedIn profile URL subdomain (`www` → `None`); never used for scoring.
- **Upstream name encoding**: Upstream scraper returned encoding artifacts (e.g. `ă` for `ã`); `fix_mojibake` repairs Latin-1/UTF-8 mismatches only.
- **Manual post selection**: The 5 target posts were selected manually (`selected_posts.json`).
- **No cross-post commenters in real data**: Cross-post deduplication is verified on synthetic tests only (`0` cross-post commenters in real runs).
- **Small evaluation sample**: Agreement is measured on 8 ranked labelled commenters, 5 of them scored by both human and model.
- **Quota**: The free-tier quota was exhausted mid-run, so the evaluation is partial (see section 5).
- **Label finalisation**: Confirmed — labels in `raw/labels_sheet.csv` were saved (`02:08:46`) and backed up (`02:12:45`) before `agreement.py` was run (`02:13:12`) and before any per-commenter model output was viewed.
- **Overlapping score bands**: Score bands overlap at 6 (6-7 and 5-6); recruiter scores of 5 and 6 are not cleanly distinguishable from the 6-7 band. The hand labels share the same ambiguity.
- **Upper-band coverage**: The 15 hand labels include `3` scores of 6 and above (`L02=6`, `L11=8`, `L06=10`), all `3` of which are in the `n=8` ranked subset, so the upper bands were exercised in human labelling.

## Author's defence
A recruiter is paid by the employer and controls a pool of candidates, so they are close to a school's hiring, not its buying. They score 5-6 rather than 8-10 because they don't decide what the school buys, and rather than 3-4 because they have indirect access to decision-makers.

---

## Appendix A: Verbatim Rubric (`ranker/rubric.md`)
```markdown
# AUTHOR: Anand

# EduRadar Ranking Rubric

## Target
EDXSO wants people close to school buying decisions: school and education consultants
or advisors, current or former principals, directors, owners and trustees, education
entrepreneurs and school-network professionals, people who work with multiple schools,
and people with direct relationships with school decision-makers. Engaging with a K-12
sales post is NOT itself evidence of fit.

## Evidence rules
- Score only from evidence in the input (headline, comment text, post snippet). Never
  invent a role, employer, location, seniority or authority. A name or country alone
  is never evidence.
- country_hint is a weak hint. It must never raise or lower a score.
- Every explanation must cite verbatim quotes from the input in "evidence".

## Scoring (0-10, or null)
- 8-10: explicit evidence of school leadership, ownership, trusteeship, or working
  directly with several schools' decision-makers.
- 6-7: clear education-sector expertise or advisory work, or direct contact with school
  decision-makers shown in the text.
- 5-6: recruiters or hiring partners who say they can supply K-12 school-partnership
  hires (indirect access to decision-makers). A recruiter who shows direct contact
  with named school leaders scores by the 6-7 rule instead.
- 3-4: relevant sector involvement without evidence of influence.
- 1-2: explicitly says they are looking for a job.
- null: no professional signal in the input, for example "interested, DM sent".
  Do not score from such a comment alone. Reason: "insufficient evidence".

## Missing headline
Score from the comment text only. Confidence is "low" unless the text states a role
or organisation explicitly.

## Confidence
- high: a stated role or organisation plus supporting text
- medium: a stated role or a substantive comment, not both
- low: everything else
```
