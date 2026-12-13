# SchoolScout: SPEC (give this to the coding agent, one module at a time)

## Goal
CLI + minimal UI. Input: a phrase (demo "K12 B2B Sales"). Output: 5 recent LinkedIn posts, all commenters (deduped, with post traceability), ranked by relevance to EDXSO's school-network outreach, with a short explanation per person. Export CSV + JSON.

## Hard rules for the agent
- Do NOT scrape LinkedIn directly. No login, cookies, CAPTCHA or rate-limit bypass, no Playwright/Selenium against linkedin.com.
- Do NOT call Apify yourself while developing. Code against the cached files in `raw/`. Live calls only when the human runs `--live`.
- Token comes from env var `APIFY_TOKEN` (read from `.env`, which is in `.gitignore`). Never print or commit it.
- One module per task. Do not touch files outside the task. Do not write the ranking logic or prompt: the human writes `ranker/rubric.md` and `ranker/prompt.py`.
- Every Apify response is cached to `raw/<stage>_<timestamp>.json` before processing.

## Data sources (disclose in README)
1. Posts: Apify actor `harvestapi/linkedin-post-search` (input: search phrase, postedLimit=month, sortBy=date, max 20).
2. Comments: Apify actor `jobscrawler/linkedin-post-comments` (input: post URLs, max items 0 = all, replies on, profile mode short, $0.50 cost cap).
Both are third-party scrapers. README must state this, quote each actor's no-login claim, and describe a compliant production path (licensed provider, official LinkedIn partner API, or user-supplied post URLs).

## Known data quirks (handle in `clean.py`)
1. Post search ignores `sortBy`: re-sort by `postedAt.timestamp` descending.
2. Duplicate posts (same text from a founder and a company page): dedupe by normalised content hash.
3. Select posts: top 5 most recent, about selling to schools, >= 2 comments, one per author (rule in LOG.md).
4. Profile URL: strip the query string (`?miniProfileUrn=...`), lowercase, no trailing slash. Key commenters on this cleaned URL. Do NOT use `actor.id` or `comment.id`: they repeat/are placeholders.
5. `actor.position == "Professional on LinkedIn"` is a placeholder: treat headline as missing (null).
6. Fix text encoding issues in names (mojibake).
7. Flag `is_post_author` when the commenter's profile URL equals the post author's. Exclude them from ranking, keep them in the export.
8. Coverage: store `displayed_comment_count` and `captured_count` per post; show "captured X of Y" in the UI and export.

## Pipeline modules (build in this order)
| # | File | Does |
|---|---|---|
| 1 | `fetch_posts.py` | phrase -> raw posts (cache) |
| 2 | `clean.py` | sort, dedupe, select 5, write `posts` rows |
| 3 | `fetch_comments.py` | 5 post URLs -> raw comments (cache) |
| 4 | `build_commenters.py` | dedupe commenters by cleaned profile URL, link to post(s) |
| 5 | `ranker/` | HUMAN WRITES rubric + prompt; agent only wires it in |
| 6 | `export.py` | CSV + JSON with post-to-commenter traceability |
| 7 | `app.py` / `cli.py` | phrase input, run stages, show table + explanations |

## Schema (SQLite)
- `posts(post_id PK, url, author_name, author_profile_url, posted_at, snippet, displayed_comments, captured_comments)`
- `commenters(profile_url PK, name, headline NULL, country_hint, is_post_author)`
- `comments(comment_row_id PK, post_id FK, profile_url FK, text, commented_at)`
- `rankings(profile_url PK, score REAL, category, indicators JSON, reason TEXT, confidence TEXT, model, created_at)`
Store only what outreach needs: drop avatar/picture URLs and reaction data.

## Ranker interface (logic is the human's job)
Input per commenter: `{name, headline|null, country_hint, comment_texts[], post_snippets[]}`
Output (JSON): `{score: 0-10, category, indicators: [..], reason: "<= 2 sentences", confidence: "low|medium|high"}`
Rules the human must decide in `rubric.md` (do not leave to the agent):
- How hiring-post job seekers and recruiters score.
- What a commenter with no headline gets (suggest: low confidence, never a high score from a name alone).
- Embedding prefilter vs LLM-only, and why.

## Export columns (CSV; JSON mirrors it)
`post_url, post_author, post_date, commenter_name, commenter_profile_url, headline, country_hint, comment_text, score, category, indicators, reason, confidence, is_post_author`
One row per (post, commenter). A commenter on 2 posts appears twice, with identical ranking.

## CLI
`python cli.py --phrase "K12 B2B Sales" --posts 5 [--live | --from-cache raw/]`

## Definition of done
Phrase in, 5 posts out, all commenters with traceability, ranked with explanations, CSV/JSON exported, README + technical note, 5-10 min demo. Known limitations listed (scraper provenance, coverage gap, missing headlines, hiring-post bias).
