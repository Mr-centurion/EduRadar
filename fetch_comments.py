"""Module 3: Fetch LinkedIn post comments from cache or Apify and preserve source post links."""

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

ACTOR_ID = "jobscrawler/linkedin-post-comments"

# Local project does not establish exact parameter names for this actor or client run options.
ACTOR_SCHEMA_VERIFIED = False
UNRESOLVED_ACTOR_INPUT_SETTINGS = (
    "post URLs list key",
    "max items = 0 (all available comments)",
    "replies enabled",
    "profile mode = short",
)
# Unresolved client-level run option (not passed as a verified request option):
# - $0.50 run cost cap
UNRESOLVED_CLIENT_RUN_OPTIONS = (
    "$0.50 run cap (client-level run option, not an item limit)",
)

FIXTURE_VALID = "valid_comments_fixture"
FIXTURE_INVALID_POST_SEARCH = "invalid_post_search_output"
FIXTURE_UNSUPPORTED = "unsupported_or_unattributable_data"
FIXTURE_EMPTY = "empty_data"


def _normalize_url(url: str | None) -> str:
    if not url:
        return ""
    return url.split("?", 1)[0].strip().lower().rstrip("/")


def _extract_post_id(val: object) -> str | None:
    """Extract exact post_id string, unwrapping 'urn:li:activity:<digits>' if present."""
    if val is None:
        return None
    s = str(val).strip()
    if s.startswith("urn:li:activity:"):
        tail = s[len("urn:li:activity:"):]
        return tail if tail.isdigit() else None
    return s or None


def _extract_activity_id_from_url(url: object) -> str | None:
    """Extract numeric activity ID from a LinkedIn post URL containing 'activity-<digits>'."""
    if not url:
        return None
    m = re.search(r"activity-(\d+)", str(url))
    return m.group(1) if m else None


def build_actor_request(post_urls: list[str], actor_input_overrides: dict | None = None) -> dict:
    """Build request descriptor with selected URLs; unresolved settings are omitted."""
    actor_input = {"post_urls": list(post_urls)}
    if actor_input_overrides:
        actor_input.update(actor_input_overrides)
    return {
        "actor_id": ACTOR_ID,
        "actor_input": actor_input,
        "schema_verified": ACTOR_SCHEMA_VERIFIED,
    }


def _has_source_post_field(row: dict) -> bool:
    query = row.get("query") if isinstance(row.get("query"), dict) else {}
    return any(
        val is not None
        for val in (
            row.get("postUrl"),
            row.get("post_url"),
            row.get("sourcePostUrl"),
            row.get("inputUrl"),
            row.get("postId"),
            row.get("post_id"),
            row.get("sourcePostId"),
            query.get("postUrl"),
            query.get("url"),
            query.get("post"),
            query.get("postId"),
        )
    )


def classify_comments_fixture(
    raw_rows: object,
    selected_posts: list[dict] | None = None,
) -> tuple[str, str]:
    """Classify loaded JSON data as valid, invalid post-search, unsupported, or empty."""
    if not isinstance(raw_rows, list):
        return FIXTURE_UNSUPPORTED, f"Expected JSON list, got {type(raw_rows).__name__}"
    if len(raw_rows) == 0:
        return FIXTURE_EMPTY, "Fixture contains 0 rows"

    dict_rows = [r for r in raw_rows if isinstance(r, dict)]
    if len(dict_rows) != len(raw_rows):
        return FIXTURE_UNSUPPORTED, "Fixture contains non-object rows"

    post_rows = [r for r in dict_rows if r.get("type") == "post"]
    if post_rows:
        searches = sorted({
            str((r.get("query") or {}).get("search"))
            for r in post_rows
            if isinstance(r.get("query"), dict) and (r.get("query") or {}).get("search") is not None
        })
        search_detail = (
            f' with query.search=="{searches[0]}"' if searches == ["5 URLS"] else (
                f" with query.search in {searches}" if searches else ""
            )
        )
        return (
            FIXTURE_INVALID_POST_SEARCH,
            f'Invalid post-search output: found {len(post_rows)} rows with type=="post"{search_detail}',
        )

    if selected_posts is not None:
        attributed, _ = attribute_comments(dict_rows, selected_posts)
        if not attributed:
            return (
                FIXTURE_UNSUPPORTED,
                "Unsupported or unattributable data: 0 rows linked to selected posts",
            )
    elif not any(_has_source_post_field(r) for r in dict_rows):
        return (
            FIXTURE_UNSUPPORTED,
            "Unsupported or unattributable data: no source-post link fields found",
        )

    return FIXTURE_VALID, f"Valid comments fixture ({len(dict_rows)} rows)"


def fetch_comments(
    post_urls: list[str],
    live: bool = False,
    cache_dir: str = "raw",
    actor_client: Callable[[dict], list[dict]] | None = None,
    actor_input_overrides: dict | None = None,
    selected_posts: list[dict] | None = None,
) -> list[dict]:
    """Load newest valid cached comments JSON or fetch via injected actor_client.

    Live execution without an injected test client is blocked until actor input
    and client run-option parameter names are verified.
    """
    cache_path = Path(cache_dir)

    if not live:
        if not cache_path.exists():
            raise FileNotFoundError(f"Cache directory not found: {cache_dir}")
        candidates = sorted(
            (p for p in cache_path.glob("*.json") if not p.name.startswith("INVALID_")),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        comment_files = [p for p in candidates if "comment" in p.name.lower()]
        target = comment_files[0] if comment_files else (candidates[0] if candidates else None)
        if not target:
            raise FileNotFoundError(f"No cached comments JSON found in {cache_dir}")
        rows = json.loads(target.read_text(encoding="utf-8"))
        status, reason = classify_comments_fixture(rows, selected_posts=selected_posts)
        if status != FIXTURE_VALID:
            raise ValueError(f"{target}: {reason}")
        return rows

    if actor_client is None and not ACTOR_SCHEMA_VERIFIED:
        unresolved = ", ".join(UNRESOLVED_ACTOR_INPUT_SETTINGS + UNRESOLVED_CLIENT_RUN_OPTIONS)
        raise RuntimeError(
            f"Live execution blocked: unverified {ACTOR_ID} configuration ({unresolved})."
        )

    req = build_actor_request(post_urls, actor_input_overrides=actor_input_overrides)
    rows = actor_client(req)

    cache_path.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_file = cache_path / f"comments_{ts}.json"
    out_file.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    return rows


def attribute_comments(
    raw_rows: list[dict],
    selected_posts: list[dict],
) -> tuple[list[dict], list[dict]]:
    """Link each comment row to its source post; never use comment ID or row order.

    Returns (attributed_rows, unattributed_rows). Unattributed rows include
    both missing-source and ambiguous-source rows with an explicit reason.
    """
    by_url: dict[str, tuple[str, str]] = {}
    by_id: dict[str, tuple[str, str]] = {}
    for post in selected_posts:
        pid = str(post.get("post_id") or post.get("id") or "")
        purl = post.get("post_url") or post.get("url") or ""
        if purl:
            by_url[_normalize_url(purl)] = (pid, purl)
        if pid:
            by_id[pid] = (pid, purl)

    attributed: list[dict] = []
    unattributed: list[dict] = []

    for row in raw_rows:
        if row.get("type") == "post":
            flagged = dict(row)
            flagged["attribution_error"] = "post_record_not_comment"
            unattributed.append(flagged)
            continue

        query = row.get("query") if isinstance(row.get("query"), dict) else {}
        candidate_urls = [
            row.get("postUrl"),
            row.get("post_url"),
            row.get("sourcePostUrl"),
            row.get("inputUrl"),
            query.get("postUrl"),
            query.get("url"),
            query.get("post"),
        ]
        candidate_ids = [
            row.get("postId"),
            row.get("post_id"),
            row.get("sourcePostId"),
            query.get("postId"),
        ]

        matches: dict[str, tuple[str, str]] = {}
        explicit_ids_seen: set[str] = set()
        for u in candidate_urls:
            norm = _normalize_url(u)
            if norm in by_url:
                pid, purl = by_url[norm]
                matches[pid] = (pid, purl)
            url_id = _extract_activity_id_from_url(u)
            if url_id:
                explicit_ids_seen.add(url_id)
                if url_id in by_id:
                    pid, purl = by_id[url_id]
                    matches[pid] = (pid, purl)
        for cid in candidate_ids:
            extracted = _extract_post_id(cid)
            if extracted:
                explicit_ids_seen.add(extracted)
                if extracted in by_id:
                    pid, purl = by_id[extracted]
                    matches[pid] = (pid, purl)

        if len(matches) == 0:
            flagged = dict(row)
            flagged["attribution_error"] = "missing_source_post"
            unattributed.append(flagged)
            continue
        if len(matches) > 1 or len(explicit_ids_seen) > 1:
            flagged = dict(row)
            flagged["attribution_error"] = "ambiguous_source_post"
            unattributed.append(flagged)
            continue

        pid, purl = next(iter(matches.values()))
        enriched = dict(row)
        enriched["source_post_id"] = pid
        enriched["source_post_url"] = purl
        attributed.append(enriched)

    return attributed, unattributed


def summarize_coverage(
    selected_posts: list[dict],
    attributed_rows: list[dict],
    unattributed_rows: list[dict],
) -> dict:
    """Compute captured vs displayed comment counts per post and total."""
    counts: dict[str, int] = {}
    for row in attributed_rows:
        pid = row["source_post_id"]
        counts[pid] = counts.get(pid, 0) + 1

    per_post = []
    total_captured = 0
    total_displayed = 0
    for post in selected_posts:
        pid = str(post.get("post_id") or post.get("id") or "")
        displayed = int(post.get("displayed_comment_count") or 0)
        captured = counts.get(pid, 0)
        total_captured += captured
        total_displayed += displayed
        per_post.append({
            "post_id": pid,
            "author_name": post.get("author_name") or "",
            "captured": captured,
            "displayed": displayed,
        })

    ratio = (total_captured / total_displayed * 100.0) if total_displayed else 0.0
    return {
        "per_post": per_post,
        "total_captured": total_captured,
        "total_displayed": total_displayed,
        "shortfall": total_displayed - total_captured,
        "captured_ratio_pct": round(ratio, 1),
        "unattributed_count": len(unattributed_rows),
    }
