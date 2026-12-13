"""Module 2: Sort, dedupe, filter, and normalize raw LinkedIn posts."""

import argparse
import hashlib
import json
from pathlib import Path


def _clean_profile_url(url: str | None) -> str:
    """Strip query string, lowercase, and remove trailing slash."""
    if not url:
        return ""
    return url.split("?", 1)[0].strip().lower().rstrip("/")


def _text_hash(text: str | None) -> str:
    """Normalize whitespace and case, then return SHA-256 hex digest."""
    normalized = " ".join((text or "").lower().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _post_score(post: dict) -> tuple[int, int]:
    """Return (comments, timestamp) for keeping the most-commented, newest post."""
    comments = (post.get("engagement") or {}).get("comments") or 0
    timestamp = (post.get("postedAt") or {}).get("timestamp") or 0
    return (comments, timestamp)


def _dedupe_by_key(posts: list[dict], key_fn) -> list[dict]:
    """Keep the post with the highest (comments, timestamp) for each non-empty key."""
    best: dict[str, dict] = {}
    passthrough: list[dict] = []
    for post in posts:
        k = key_fn(post)
        if not k:
            passthrough.append(post)
            continue
        if k not in best or _post_score(post) > _post_score(best[k]):
            best[k] = post
    # Preserve original newest-first order.
    kept_ids = {id(p) for p in best.values()} | {id(p) for p in passthrough}
    return [p for p in posts if id(p) in kept_ids]


def clean_posts(raw_posts: list[dict], allow_ids: set[str] | None = None) -> list[dict]:
    """Sort, dedupe, filter by comments >= 2 and one-per-author, and format posts."""
    total = len(raw_posts)

    # 1. Sort by postedAt.timestamp descending (newest first).
    sorted_posts = sorted(
        raw_posts,
        key=lambda p: (p.get("postedAt") or {}).get("timestamp") or 0,
        reverse=True,
    )

    # 2. Dedupe posts with identical normalized text, keeping most comments.
    deduped = _dedupe_by_key(sorted_posts, lambda p: _text_hash(p.get("content")))
    removed_dupes = total - len(deduped)

    # 3. Keep posts with engagement.comments >= 2.
    enough_comments = [
        p for p in deduped
        if ((p.get("engagement") or {}).get("comments") or 0) >= 2
    ]
    removed_low_comments = len(deduped) - len(enough_comments)

    # 4. Keep one post per author, keeping most comments.
    one_per_author = _dedupe_by_key(
        enough_comments,
        lambda p: _clean_profile_url((p.get("author") or {}).get("linkedinUrl"))
        or str((p.get("author") or {}).get("id") or ""),
    )
    removed_same_author = len(enough_comments) - len(one_per_author)

    # 5. Optional allowlist of post_ids (applied last).
    if allow_ids is not None:
        filtered = [p for p in one_per_author if str(p.get("id")) in allow_ids]
        removed_allowlist = len(one_per_author) - len(filtered)
    else:
        filtered = one_per_author
        removed_allowlist = 0

    print(
        f"clean_posts summary: {total} input -> "
        f"-{removed_dupes} duplicate text, "
        f"-{removed_low_comments} comments < 2, "
        f"-{removed_same_author} same author, "
        f"-{removed_allowlist} allowlist -> "
        f"{len(filtered)} output"
    )

    # 6. Format output dicts.
    result: list[dict] = []
    for post in filtered:
        author = post.get("author") or {}
        posted_at = (post.get("postedAt") or {}).get("date") or ""
        content = post.get("content") or ""
        result.append({
            "post_id": str(post.get("id") or ""),
            "url": post.get("linkedinUrl") or "",
            "author_name": author.get("name") or "",
            "author_profile_url": _clean_profile_url(author.get("linkedinUrl")),
            "posted_at": posted_at,
            "snippet": content[:200],
            "displayed_comment_count": (post.get("engagement") or {}).get("comments") or 0,
        })
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean raw LinkedIn posts.")
    parser.add_argument("input_file", help="Path to raw posts JSON file")
    parser.add_argument("--allow-ids", help="Optional JSON file containing a list of post_ids")
    parser.add_argument("-o", "--output", help="Optional output JSON file path")
    args = parser.parse_args()

    raw_posts = json.loads(Path(args.input_file).read_text(encoding="utf-8"))
    allow_ids = None
    if args.allow_ids:
        allow_ids = {str(pid) for pid in json.loads(Path(args.allow_ids).read_text(encoding="utf-8"))}

    cleaned = clean_posts(raw_posts, allow_ids=allow_ids)
    if args.output:
        Path(args.output).write_text(json.dumps(cleaned, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
