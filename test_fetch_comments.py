"""Offline tests for Module 3: fetch_comments.py."""

import json
import tempfile
from pathlib import Path
from fetch_comments import (
    ACTOR_ID,
    ACTOR_SCHEMA_VERIFIED,
    FIXTURE_EMPTY,
    FIXTURE_INVALID_POST_SEARCH,
    FIXTURE_UNSUPPORTED,
    attribute_comments,
    classify_comments_fixture,
    fetch_comments,
    summarize_coverage,
)


SYNTHETIC_SELECTED = [
    {
        "post_id": f"post-{i}",
        "post_url": f"https://www.linkedin.com/posts/author{i}_activity-post-{i}",
        "author_name": f"Author {i}",
        "displayed_comment_count": 2,
    }
    for i in range(1, 6)
]


def _load_selected() -> list[dict]:
    return json.loads(Path("raw/selected_posts.json").read_text(encoding="utf-8"))


def test_live_blocked_when_unverified() -> None:
    post_urls = [p["post_url"] for p in SYNTHETIC_SELECTED]
    assert ACTOR_SCHEMA_VERIFIED is False
    try:
        fetch_comments(post_urls, live=True)
        raise AssertionError("Expected RuntimeError when live=True with unverified schema")
    except RuntimeError as exc:
        assert "Live execution blocked" in str(exc)


def test_mocked_actor_client() -> None:
    post_urls = [p["post_url"] for p in SYNTHETIC_SELECTED]
    captured_requests = []

    def fake_actor_client(req: dict) -> list[dict]:
        captured_requests.append(req)
        return [{"id": "c1", "postUrl": post_urls[0], "text": "example"}]

    with tempfile.TemporaryDirectory() as tmpdir:
        rows = fetch_comments(
            post_urls,
            live=True,
            cache_dir=tmpdir,
            actor_client=fake_actor_client,
        )
        assert len(rows) == 1
        assert len(captured_requests) == 1
        req = captured_requests[0]
        assert req["actor_id"] == ACTOR_ID
        assert req["actor_input"]["post_urls"] == post_urls
        assert req["schema_verified"] is False
        assert "client_options" not in req
        assert len(list(Path(tmpdir).glob("comments_*.json"))) == 1


def test_duplicate_comment_id_preserves_both_source_links() -> None:
    selected = SYNTHETIC_SELECTED[:2]
    rows = [
        {"id": "dup-comment-1", "postUrl": selected[0]["post_url"], "text": "first"},
        {"id": "dup-comment-1", "postUrl": selected[1]["post_url"], "text": "second"},
    ]
    attributed, unattributed = attribute_comments(rows, selected)
    assert len(unattributed) == 0
    assert len(attributed) == 2
    assert attributed[0]["source_post_id"] == selected[0]["post_id"]
    assert attributed[1]["source_post_id"] == selected[1]["post_id"]
    assert attributed[0]["source_post_url"] == selected[0]["post_url"]
    assert attributed[1]["source_post_url"] == selected[1]["post_url"]


def test_missing_ambiguous_and_empty_attribution() -> None:
    selected = SYNTHETIC_SELECTED[:2]

    attr_empty, unattr_empty = attribute_comments([], selected)
    assert attr_empty == [] and unattr_empty == []

    rows = [
        {"id": "c-missing", "text": "no source"},
        {
            "id": "c-ambig",
            "postUrl": selected[0]["post_url"],
            "postId": selected[1]["post_id"],
            "text": "conflicting source",
        },
    ]
    attributed, unattributed = attribute_comments(rows, selected)
    assert len(attributed) == 0
    assert len(unattributed) == 2
    assert unattributed[0]["attribution_error"] == "missing_source_post"
    assert unattributed[1]["attribution_error"] == "ambiguous_source_post"


def test_fixture_classification_and_invalid_post_search_rejected() -> None:
    selected = SYNTHETIC_SELECTED
    post_urls = [p["post_url"] for p in selected]

    assert classify_comments_fixture([], selected)[0] == FIXTURE_EMPTY
    assert classify_comments_fixture([{"id": "c1"}], selected)[0] == FIXTURE_UNSUPPORTED

    raw_invalid = [{"type": "post", "id": "p-bad", "query": {"search": "5 URLS"}}]
    if Path("raw/INVALID_5urls_search.json").exists():
        raw_invalid = json.loads(Path("raw/INVALID_5urls_search.json").read_text(encoding="utf-8"))
        selected = _load_selected()
        post_urls = [p["post_url"] for p in selected]
    status, reason = classify_comments_fixture(raw_invalid, selected)
    assert status == FIXTURE_INVALID_POST_SEARCH
    assert 'type=="post"' in reason
    assert 'query.search=="5 URLS"' in reason

    with tempfile.TemporaryDirectory() as tmpdir:
        # INVALID_* files are ignored by cached-file discovery.
        (Path(tmpdir) / "INVALID_5urls_search.json").write_text(
            json.dumps(raw_invalid), encoding="utf-8"
        )
        try:
            fetch_comments(post_urls, live=False, cache_dir=tmpdir, selected_posts=selected)
            raise AssertionError("Expected FileNotFoundError when only INVALID_* exists")
        except FileNotFoundError:
            pass

        # Non-INVALID_ file containing invalid post-search output is rejected.
        (Path(tmpdir) / "comments_bad.json").write_text(
            json.dumps(raw_invalid), encoding="utf-8"
        )
        try:
            fetch_comments(post_urls, live=False, cache_dir=tmpdir, selected_posts=selected)
            raise AssertionError("Expected ValueError for invalid post-search fixture")
        except ValueError as exc:
            msg = str(exc)
            assert 'type=="post"' in msg
            assert 'query.search=="5 URLS"' in msg


def test_optional_offline_coverage_replay() -> None:
    if not Path("raw").exists():
        print("SKIP: raw/ not present")
        return
    selected = _load_selected()
    raw_rows = json.loads(Path("raw/raw_comments_1.json").read_text(encoding="utf-8"))

    attributed, unattributed = attribute_comments(raw_rows, selected)
    summary = summarize_coverage(selected, attributed, unattributed)
    expected = [
        ("Nik Higgins", 5, 6),
        ("Jetup", 3, 6),
        ("Sarabjeet Kaur", 7, 8),
        ("Elizabeth Mee", 8, 8),
        ("Abhineet S. Srivastava", 2, 2),
    ]
    actual = [(p["author_name"], p["captured"], p["displayed"]) for p in summary["per_post"]]
    assert actual == expected
    assert summary["total_captured"] == 25
    assert summary["total_displayed"] == 30
    assert summary["shortfall"] == 5
    assert summary["captured_ratio_pct"] == 83.3
    assert summary["unattributed_count"] == 0
    print("PASS: test_optional_offline_coverage_replay")


def test_file2_attribution_and_urn_crosscheck() -> None:
    # Cross-check: URN postId disagreeing with query.post activity-<id> must be ambiguous.
    s_syn = SYNTHETIC_SELECTED[:2]
    bad_row = {
        "id": "c-disagree",
        "postId": "urn:li:activity:111",
        "query": {"post": "https://www.linkedin.com/posts/x_activity-222"},
    }
    attr_bad, unattr_bad = attribute_comments([bad_row], [
        {"post_id": "111", "post_url": "https://www.linkedin.com/posts/x_activity-111"},
        {"post_id": "222", "post_url": "https://www.linkedin.com/posts/x_activity-222"},
    ])
    assert attr_bad == []
    assert len(unattr_bad) == 1
    assert unattr_bad[0]["attribution_error"] == "ambiguous_source_post"

    if not Path("raw").exists():
        print("SKIP: raw/ not present")
        return
    selected = _load_selected()
    raw_rows = json.loads(Path("raw/raw_comments_2.json").read_text(encoding="utf-8"))
    assert len(raw_rows) == 28
    attributed, unattributed = attribute_comments(raw_rows, selected)
    assert len(attributed) == 28
    assert len(unattributed) == 0


if __name__ == "__main__":
    test_live_blocked_when_unverified()
    print("PASS: test_live_blocked_when_unverified")
    test_mocked_actor_client()
    print("PASS: test_mocked_actor_client")
    test_duplicate_comment_id_preserves_both_source_links()
    print("PASS: test_duplicate_comment_id_preserves_both_source_links")
    test_missing_ambiguous_and_empty_attribution()
    print("PASS: test_missing_ambiguous_and_empty_attribution")
    test_fixture_classification_and_invalid_post_search_rejected()
    print("PASS: test_fixture_classification_and_invalid_post_search_rejected")
    test_optional_offline_coverage_replay()
    test_file2_attribution_and_urn_crosscheck()
    print("PASS: test_file2_attribution_and_urn_crosscheck")
