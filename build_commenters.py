"""Module 4: Deduplicate commenters by cleaned profile URL and link to source posts."""

from urllib.parse import urlparse
from fetch_comments import attribute_comments


def country_hint_from_url(profile_url: str) -> str | None:
    """Derive country_hint ONLY from the LinkedIn profile URL subdomain.

    This is a weak hint (e.g. 'www' -> None, 'in' -> 'in') and must never be used to score.
    """
    host = (urlparse(profile_url).hostname or "").lower()
    if not host.endswith(".linkedin.com"):
        return None
    sub = host[: -len(".linkedin.com")]
    if not sub or sub == "www":
        return None
    return sub


def clean_profile_url(url: str | None) -> str:
    """Strip query string, lowercase, and remove trailing slash."""
    if not url:
        return ""
    return url.split("?", 1)[0].strip().lower().rstrip("/")


def fix_mojibake(text: str | None) -> str:
    """Attempt to repair UTF-8-decoded-as-Latin-1 mojibake in names."""
    if not text:
        return ""
    try:
        repaired = text.encode("latin-1").decode("utf-8")
        return repaired
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def _clean_headline(raw_headline: str | None) -> str | None:
    if not raw_headline:
        return None
    cleaned = raw_headline.strip()
    if not cleaned or cleaned == "Professional on LinkedIn":
        return None
    return cleaned


def _extract_actor(row: dict) -> dict:
    actor = row.get("actor")
    if isinstance(actor, dict):
        return actor
    author = row.get("author")
    if isinstance(author, dict):
        return author
    return {}


def build_commenters(
    comment_rows: list[dict],
    selected_posts: list[dict],
) -> dict:
    """Deduplicate commenters by cleaned profile URL and preserve all source-post links.

    Returns {"commenters": [...], "comments": [...], "unresolved": [...]}.
    """
    if not comment_rows:
        return {"commenters": [], "comments": [], "unresolved": []}

    post_author_paths_by_id: dict[str, str] = {}
    for post in selected_posts:
        pid = str(post.get("post_id") or post.get("id") or "")
        if pid:
            author_url = clean_profile_url(post.get("author_profile_url"))
            post_author_paths_by_id[pid] = urlparse(author_url).path.rstrip("/").lower() if author_url else ""

    commenters_by_url: dict[str, dict] = {}
    comments_out: list[dict] = []
    unresolved: list[dict] = []

    for idx, row in enumerate(comment_rows):
        # Resolve source post if not already attributed by fetch_comments.
        if row.get("source_post_id") and row.get("source_post_url"):
            resolved_row = row
        else:
            attr, unattr = attribute_comments([row], selected_posts)
            if unattr:
                item = dict(unattr[0])
                item["unresolved_reason"] = item.get("attribution_error", "unattributed")
                unresolved.append(item)
                continue
            resolved_row = attr[0]

        actor = _extract_actor(resolved_row)
        raw_profile_url = (
            actor.get("linkedinUrl")
            or actor.get("profileUrl")
            or resolved_row.get("profile_url")
            or resolved_row.get("commenter_profile_url")
        )
        profile_url = clean_profile_url(raw_profile_url)
        if not profile_url:
            item = dict(resolved_row)
            item["unresolved_reason"] = "missing_profile_url"
            unresolved.append(item)
            continue

        post_id = str(resolved_row["source_post_id"])
        post_url = resolved_row["source_post_url"]
        name = fix_mojibake(actor.get("name") or resolved_row.get("name") or "")
        headline = _clean_headline(actor.get("position") or actor.get("headline") or resolved_row.get("headline"))
        # Weak hint derived solely from profile URL subdomain; never use for scoring.
        country_hint = country_hint_from_url(profile_url)
        text = resolved_row.get("commentary") or resolved_row.get("text") or ""
        commented_at = (
            resolved_row.get("createdAt")
            or resolved_row.get("commented_at")
            or (resolved_row.get("postedAt") or {}).get("date")
            or ""
        )
        raw_comment_id = str(resolved_row.get("id") or "")
        comment_row_id = f"{post_id}:{raw_comment_id}:{idx}" if raw_comment_id else f"{post_id}:row:{idx}"
        profile_path = urlparse(profile_url).path.rstrip("/").lower()
        is_post_author = bool(
            post_author_paths_by_id.get(post_id) and profile_path == post_author_paths_by_id[post_id]
        )

        comments_out.append({
            "comment_row_id": comment_row_id,
            "comment_id": raw_comment_id,
            "post_id": post_id,
            "post_url": post_url,
            "profile_url": profile_url,
            "text": text,
            "commented_at": commented_at,
            "is_post_author": is_post_author,
        })

        if profile_url not in commenters_by_url:
            commenters_by_url[profile_url] = {
                "profile_url": profile_url,
                "name": name,
                "headline": headline,
                "country_hint": country_hint,
                "is_post_author": is_post_author,
                "post_ids": [post_id],
                "post_urls": [post_url],
            }
        else:
            existing = commenters_by_url[profile_url]
            if not existing["headline"] and headline:
                existing["headline"] = headline
            if not existing["country_hint"] and country_hint:
                existing["country_hint"] = country_hint
            if is_post_author:
                existing["is_post_author"] = True
            if post_id not in existing["post_ids"]:
                existing["post_ids"].append(post_id)
            if post_url not in existing["post_urls"]:
                existing["post_urls"].append(post_url)

    return {
        "commenters": list(commenters_by_url.values()),
        "comments": comments_out,
        "unresolved": unresolved,
    }
