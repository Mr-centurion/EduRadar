"""Offline unit tests for Module 6: export.py."""

import csv
import json
import tempfile
from pathlib import Path

from build_commenters import build_commenters
from export import CSV_COLUMNS, export_results
from fetch_comments import attribute_comments, fetch_comments


def test_missing_rankings_refuses() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        try:
            export_results([], [], [], out_dir=tmpdir)
            raise AssertionError("Expected ValueError for empty rankings")
        except ValueError:
            pass


def test_synthetic_two_posts_post_author_and_formula_neutralisation() -> None:
    posts = [
        {
            "post_id": "p1",
            "post_url": "https://www.linkedin.com/posts/p1",
            "author_name": "Post Author",
            "posted_at": "2026-12-10",
            "displayed_comment_count": 2,
        },
        {
            "post_id": "p2",
            "post_url": "https://www.linkedin.com/posts/p2",
            "author_name": "Other Author",
            "posted_at": "2026-12-11",
            "displayed_comment_count": 1,
        },
    ]
    commenters = [
        {
            "profile_url": "https://www.linkedin.com/in/two-post-user",
            "name": "Two Post User",
            "headline": "Principal",
            "country_hint": "in",
            "is_post_author": False,
            "post_ids": ["p1", "p2"],
            "comment_texts_by_post": {"p1": "=1+1", "p2": "@SUM(A1)"},
        },
        {
            "profile_url": "https://www.linkedin.com/in/post-author",
            "name": "Post Author",
            "headline": "CEO",
            "country_hint": None,
            "is_post_author": True,
            "post_ids": ["p1"],
            "comment_texts_by_post": {"p1": "Thanks all"},
        },
    ]
    rankings = [
        {
            "profile_url": "https://www.linkedin.com/in/two-post-user",
            "excluded": False,
            "score": 8,
            "category": "School Leader",
            "indicators": ["Principal"],
            "reason": "Principal at school.",
            "confidence": "high",
            "evidence_unverified": False,
            "error": None,
        },
        {
            "profile_url": "https://www.linkedin.com/in/post-author",
            "excluded": True,
            "score": None,
            "category": None,
            "indicators": [],
            "reason": "Excluded: post author",
            "confidence": None,
            "evidence_unverified": False,
            "error": None,
        },
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        csv_path, json_path = export_results(posts, commenters, rankings, out_dir=tmpdir)
        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            csv_rows = list(csv.DictReader(f))

        assert list(csv_rows[0].keys()) == CSV_COLUMNS
        assert len(csv_rows) == sum(len(c["post_ids"]) for c in commenters) == 3

        two_post_rows = [r for r in csv_rows if r["commenter_profile_url"] == "https://www.linkedin.com/in/two-post-user"]
        assert len(two_post_rows) == 2
        assert [r["score"] for r in two_post_rows] == ["8", "8"]
        assert two_post_rows[0]["comment_text"] == "'=1+1"
        assert two_post_rows[1]["comment_text"] == "'@SUM(A1)"

        author_rows = [r for r in csv_rows if r["commenter_profile_url"] == "https://www.linkedin.com/in/post-author"]
        assert len(author_rows) == 1
        assert author_rows[0]["is_post_author"] == "True"
        assert author_rows[0]["score"] == ""

        data = json.loads(json_path.read_text(encoding="utf-8"))
        assert len(data["rows"]) == 3


def test_real_comments_export_coverage_and_shape() -> None:
    if not Path("raw").exists():
        print("SKIP: raw/ not present")
        return
    selected = json.loads(Path("raw/selected_posts.json").read_text(encoding="utf-8"))
    raw_rows = json.loads(Path("raw/raw_comments_1.json").read_text(encoding="utf-8"))
    attributed, _ = attribute_comments(raw_rows, selected)
    built = build_commenters(attributed, selected)

    mock_rankings = [
        {
            "profile_url": c["profile_url"],
            "excluded": c["is_post_author"],
            "score": None if c["is_post_author"] else 3,
            "category": None if c["is_post_author"] else "Commenter",
            "indicators": [],
            "reason": "Excluded: post author" if c["is_post_author"] else "Mock",
            "confidence": None if c["is_post_author"] else "low",
            "evidence_unverified": False,
            "error": None,
        }
        for c in built["commenters"]
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        csv_path, json_path = export_results(
            selected,
            built["commenters"],
            mock_rankings,
            out_dir=tmpdir,
            comments=built["comments"],
        )
        data = json.loads(json_path.read_text(encoding="utf-8"))
        assert len(data["rows"]) == sum(len(c["post_ids"]) for c in built["commenters"]) == 25
        assert [(p["captured_count"], p["displayed_comment_count"]) for p in data["posts"]] == [
            (5, 6),
            (3, 6),
            (7, 8),
            (8, 8),
            (2, 2),
        ]
        assert csv_path.exists()


if __name__ == "__main__":
    test_missing_rankings_refuses()
    print("PASS: test_missing_rankings_refuses")
    test_synthetic_two_posts_post_author_and_formula_neutralisation()
    print("PASS: test_synthetic_two_posts_post_author_and_formula_neutralisation")
    test_real_comments_export_coverage_and_shape()
    print("PASS: test_real_comments_export_coverage_and_shape")
