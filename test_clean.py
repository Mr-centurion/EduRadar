"""Tests for clean_posts pipeline order, deduping, filtering, and allowlist."""

import json
from pathlib import Path
from clean import clean_posts


def _make_post(
    post_id: str,
    timestamp: int,
    comments: int,
    content: str,
    author_url: str,
    author_name: str = "Author",
) -> dict:
    return {
        "id": post_id,
        "linkedinUrl": f"https://www.linkedin.com/posts/{post_id}",
        "content": content,
        "author": {"name": author_name, "linkedinUrl": author_url},
        "postedAt": {"timestamp": timestamp, "date": f"2026-12-01T00:00:{timestamp % 60:02d}Z"},
        "engagement": {"comments": comments},
    }


def test_real_raw_posts() -> None:
    if not Path("raw").exists():
        print("SKIP: raw/ not present")
        return
    raw_posts = json.loads(Path("raw/posts_20261213_run1.json").read_text(encoding="utf-8"))
    selected = json.loads(Path("raw/selected_posts.json").read_text(encoding="utf-8"))

    # 1. Without allowlist: exact 8 post IDs and authors in newest-first order.
    cleaned_all = clean_posts(raw_posts)
    expected_all = [
        ("7536904901956784129", "Nik Higgins"),
        ("7535572569966579712", "Jetup"),
        ("7534726121670619137", "Chelsea Maude Avirett, Ph.D."),
        ("7533867264350121984", "Rishi Sundara"),
        ("7533776780999131137", "Sarabjeet Kaur"),
        ("7533205881375752192", "Kathryn Berkhimer"),
        ("7533187572488142848", "Elizabeth Mee"),
        ("7532294195320020992", "Abhineet S. Srivastava"),
    ]
    assert [(p["post_id"], p["author_name"]) for p in cleaned_all] == expected_all

    # Sarabjeet's 8-comment copy must be retained, not Corrigent's 0-comment copy.
    sarab = next(p for p in cleaned_all if p["post_id"] == "7533776780999131137")
    assert sarab["displayed_comment_count"] == 8
    assert all(p["post_id"] != "7533777002714017792" for p in cleaned_all)

    # 2. With allowlist from selected_posts.json: exact 5 post IDs and authors.
    allow_ids = {str(p["post_id"]) for p in selected}
    cleaned_selected = clean_posts(raw_posts, allow_ids=allow_ids)
    expected_selected = [
        ("7536904901956784129", "Nik Higgins"),
        ("7535572569966579712", "Jetup"),
        ("7533776780999131137", "Sarabjeet Kaur"),
        ("7533187572488142848", "Elizabeth Mee"),
        ("7532294195320020992", "Abhineet S. Srivastava"),
    ]
    assert [(p["post_id"], p["author_name"]) for p in cleaned_selected] == expected_selected


def test_filter_rules_and_order() -> None:
    posts = [
        # Duplicate text: newer has 2 comments, older has 5 -> older must win.
        _make_post("dup_new_low", 300, 2, "Same  Text\nHere", "https://linkedin.com/in/a1"),
        _make_post("dup_old_high", 200, 5, "same text here", "https://linkedin.com/in/a2"),
        # Duplicate text tie-break: equal comments (3) -> newer must win.
        _make_post("tie_old", 100, 3, "Tie Text", "https://linkedin.com/in/a3"),
        _make_post("tie_new", 400, 3, "tie text", "https://linkedin.com/in/a4"),
        # Comment filter: < 2 removed even if in allow_ids.
        _make_post("low_comments", 500, 1, "Low comments", "https://linkedin.com/in/a5"),
        # One per author: older has 6 comments, newer has 2 -> older must win.
        _make_post("auth_new_low", 450, 2, "Author post 1", "https://linkedin.com/in/same?miniProfileUrn=1"),
        _make_post("auth_old_high", 150, 6, "Author post 2", "https://linkedin.com/in/SAME/"),
        # One per author tie-break: equal comments (4) -> newer must win.
        _make_post("auth_tie_old", 120, 4, "Author tie 1", "https://linkedin.com/in/tieuser"),
        _make_post("auth_tie_new", 350, 4, "Author tie 2", "https://linkedin.com/in/tieuser"),
    ]

    out = clean_posts(posts)
    assert [p["post_id"] for p in out] == [
        "tie_new",
        "auth_tie_new",
        "dup_old_high",
        "auth_old_high",
    ]

    # allow_ids runs last: including dropped IDs (dup_new_low, low_comments, auth_new_low)
    # must NOT resurrect them.
    out_allowed = clean_posts(posts, allow_ids={"dup_new_low", "low_comments", "auth_new_low", "dup_old_high"})
    assert [p["post_id"] for p in out_allowed] == ["dup_old_high"]


if __name__ == "__main__":
    test_real_raw_posts()
    test_filter_rules_and_order()
    print("PASS: all clean_posts assertions passed.")
