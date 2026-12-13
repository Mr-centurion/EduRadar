"""Module 6: Export ranked commenters and post coverage to CSV and JSON."""

import csv
import json
from pathlib import Path

CSV_COLUMNS = [
    "post_url",
    "post_author",
    "post_date",
    "commenter_name",
    "commenter_profile_url",
    "headline",
    "country_hint",
    "comment_text",
    "score",
    "category",
    "indicators",
    "reason",
    "confidence",
    "is_post_author",
    "evidence_unverified",
    "error",
]

_FORMULA_PREFIXES = ("=", "+", "-", "@")


def _sanitize_csv_cell(value: object) -> object:
    """Prefix cells starting with =, +, -, or @ with a single quote to prevent formula injection."""
    if value is None:
        return ""
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        return "'" + value
    return value


def export_results(
    posts: list[dict],
    commenters: list[dict],
    rankings: list[dict],
    out_dir: str = "out",
    comments: list[dict] | None = None,
) -> tuple[Path, Path]:
    """Write out/eduradar_results.csv and out/eduradar_results.json; print counts and paths only."""
    if not rankings:
        raise ValueError("Refusing to export: rankings is missing or empty.")

    rankings_by_url = {r.get("profile_url", ""): r for r in rankings}
    posts_by_id = {str(p.get("post_id") or p.get("id") or ""): p for p in posts}

    comment_text_map: dict[tuple[str, str], str] = {}
    captured_by_post: dict[str, int] = {}
    if comments is not None:
        for c in comments:
            pid = str(c.get("post_id") or "")
            purl = c.get("profile_url") or ""
            captured_by_post[pid] = captured_by_post.get(pid, 0) + 1
            txt = c.get("text") or ""
            key = (pid, purl)
            comment_text_map[key] = f"{comment_text_map[key]}\n{txt}".strip() if key in comment_text_map else txt

    rows_out: list[dict] = []
    pair_counts_by_post: dict[str, int] = {}
    for commenter in commenters:
        purl = commenter.get("profile_url") or ""
        rank = rankings_by_url.get(purl, {})
        is_author = bool(commenter.get("is_post_author") or rank.get("excluded"))
        post_ids = commenter.get("post_ids") or []
        by_post_texts = commenter.get("comment_texts_by_post") or {}

        for pid in post_ids:
            pid_str = str(pid)
            post = posts_by_id.get(pid_str, {})
            pair_counts_by_post[pid_str] = pair_counts_by_post.get(pid_str, 0) + 1

            if (pid_str, purl) in comment_text_map:
                comment_text = comment_text_map[(pid_str, purl)]
            elif pid_str in by_post_texts:
                comment_text = by_post_texts[pid_str]
            else:
                comment_text = ""

            indicators = rank.get("indicators") or []
            indicators_str = "; ".join(indicators) if isinstance(indicators, list) else str(indicators)

            rows_out.append({
                "post_url": post.get("post_url") or post.get("url") or "",
                "post_author": post.get("author_name") or "",
                "post_date": post.get("posted_at") or "",
                "commenter_name": commenter.get("name") or "",
                "commenter_profile_url": purl,
                "headline": commenter.get("headline") if commenter.get("headline") is not None else "",
                "country_hint": commenter.get("country_hint") if commenter.get("country_hint") is not None else "",
                "comment_text": comment_text,
                "score": None if is_author else rank.get("score"),
                "category": rank.get("category") or "",
                "indicators": indicators_str,
                "reason": rank.get("reason") or "",
                "confidence": rank.get("confidence") or "",
                "is_post_author": is_author,
                "evidence_unverified": bool(rank.get("evidence_unverified", False)),
                "error": rank.get("error") or "",
            })

    posts_summary: list[dict] = []
    for post in posts:
        pid = str(post.get("post_id") or post.get("id") or "")
        displayed = int(post.get("displayed_comment_count") or 0)
        captured = captured_by_post.get(pid, pair_counts_by_post.get(pid, 0))
        coverage_pct = round((captured / displayed * 100.0), 1) if displayed else 0.0
        posts_summary.append({
            "post_url": post.get("post_url") or post.get("url") or "",
            "author": post.get("author_name") or "",
            "date": post.get("posted_at") or "",
            "displayed_comment_count": displayed,
            "captured_count": captured,
            "coverage_pct": coverage_pct,
        })

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    csv_path = out_path / "eduradar_results.csv"
    json_path = out_path / "eduradar_results.json"

    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for row in rows_out:
            csv_row = {k: _sanitize_csv_cell(row.get(k)) for k in CSV_COLUMNS}
            if row.get("score") is None:
                csv_row["score"] = ""
            writer.writerow(csv_row)

    json_payload = {"posts": posts_summary, "rows": rows_out}
    json_path.write_text(json.dumps(json_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"Exported {len(rows_out)} rows across {len(posts_summary)} posts -> {csv_path}, {json_path}")
    return csv_path, json_path
