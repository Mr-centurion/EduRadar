"""Offline synthetic tests for Module 4: build_commenters.py (no real raw comments export)."""

import tempfile
from build_commenters import build_commenters
from fetch_comments import attribute_comments, fetch_comments


SYNTHETIC_POSTS = [
    {
        "post_id": "post-1",
        "post_url": "https://www.linkedin.com/posts/author1_activity-post-1",
        "author_profile_url": "https://www.linkedin.com/in/post-author-1",
    },
    {
        "post_id": "post-2",
        "post_url": "https://www.linkedin.com/posts/author2_activity-post-2",
        "author_profile_url": "https://www.linkedin.com/in/post-author-2",
    },
]


def test_same_profile_different_query_strings_across_two_posts() -> None:
    rows = [
        {
            "id": "c-100",
            "source_post_id": "post-1",
            "source_post_url": SYNTHETIC_POSTS[0]["post_url"],
            "text": "Comment on post 1",
            "actor": {
                "id": "shared-actor-id",
                "name": "Alex Rivera",
                "linkedinUrl": "https://www.linkedin.com/in/alex-rivera/?miniProfileUrn=urn:1",
                "position": "Professional on LinkedIn",
            },
        },
        {
            "id": "c-101",
            "source_post_id": "post-2",
            "source_post_url": SYNTHETIC_POSTS[1]["post_url"],
            "text": "Comment on post 2",
            "actor": {
                "id": "shared-actor-id",
                "name": "Alex Rivera",
                "linkedinUrl": "https://WWW.LINKEDIN.COM/in/alex-rivera?miniProfileUrn=urn:2",
                "position": "VP Sales at EduCo",
            },
        },
    ]
    res = build_commenters(rows, SYNTHETIC_POSTS)
    assert res["unresolved"] == []
    assert len(res["commenters"]) == 1
    commenter = res["commenters"][0]
    assert commenter["profile_url"] == "https://www.linkedin.com/in/alex-rivera"
    assert commenter["post_ids"] == ["post-1", "post-2"]
    assert commenter["post_urls"] == [SYNTHETIC_POSTS[0]["post_url"], SYNTHETIC_POSTS[1]["post_url"]]
    assert commenter["headline"] == "VP Sales at EduCo"
    assert len(res["comments"]) == 2


def test_same_name_and_actor_id_different_profile_urls() -> None:
    rows = [
        {
            "id": "c-200",
            "source_post_id": "post-1",
            "source_post_url": SYNTHETIC_POSTS[0]["post_url"],
            "text": "First Sam",
            "actor": {
                "id": "placeholder-actor-id",
                "name": "Sam Lee",
                "linkedinUrl": "https://www.linkedin.com/in/sam-lee-1",
            },
        },
        {
            "id": "c-201",
            "source_post_id": "post-1",
            "source_post_url": SYNTHETIC_POSTS[0]["post_url"],
            "text": "Second Sam",
            "actor": {
                "id": "placeholder-actor-id",
                "name": "Sam Lee",
                "linkedinUrl": "https://www.linkedin.com/in/sam-lee-2",
            },
        },
    ]
    res = build_commenters(rows, SYNTHETIC_POSTS)
    assert res["unresolved"] == []
    keys = [c["profile_url"] for c in res["commenters"]]
    assert keys == [
        "https://www.linkedin.com/in/sam-lee-1",
        "https://www.linkedin.com/in/sam-lee-2",
    ]
    assert [c["post_ids"] for c in res["commenters"]] == [["post-1"], ["post-1"]]


def test_repeating_comment_id_across_distinct_posts() -> None:
    rows = [
        {
            "id": "repeated-comment-id",
            "source_post_id": "post-1",
            "source_post_url": SYNTHETIC_POSTS[0]["post_url"],
            "text": "On post 1",
            "actor": {"name": "Pat", "linkedinUrl": "https://www.linkedin.com/in/pat-1"},
        },
        {
            "id": "repeated-comment-id",
            "source_post_id": "post-2",
            "source_post_url": SYNTHETIC_POSTS[1]["post_url"],
            "text": "On post 2",
            "actor": {"name": "Taylor", "linkedinUrl": "https://www.linkedin.com/in/taylor-2"},
        },
    ]
    res = build_commenters(rows, SYNTHETIC_POSTS)
    assert res["unresolved"] == []
    assert [(c["post_id"], c["post_url"], c["profile_url"]) for c in res["comments"]] == [
        ("post-1", SYNTHETIC_POSTS[0]["post_url"], "https://www.linkedin.com/in/pat-1"),
        ("post-2", SYNTHETIC_POSTS[1]["post_url"], "https://www.linkedin.com/in/taylor-2"),
    ]
    assert res["comments"][0]["comment_row_id"] != res["comments"][1]["comment_row_id"]


def test_missing_profile_url_and_ambiguous_source_post_unresolved() -> None:
    rows = [
        {
            "id": "c-no-url",
            "source_post_id": "post-1",
            "source_post_url": SYNTHETIC_POSTS[0]["post_url"],
            "text": "No profile URL",
            "actor": {"name": "Anon"},
        },
        {
            "id": "c-ambig",
            "postUrl": SYNTHETIC_POSTS[0]["post_url"],
            "postId": SYNTHETIC_POSTS[1]["post_id"],
            "text": "Ambiguous post",
            "actor": {"name": "Jordan", "linkedinUrl": "https://www.linkedin.com/in/jordan"},
        },
    ]
    res = build_commenters(rows, SYNTHETIC_POSTS)
    assert res["commenters"] == []
    assert res["comments"] == []
    assert [u["unresolved_reason"] for u in res["unresolved"]] == [
        "missing_profile_url",
        "ambiguous_source_post",
    ]


def test_empty_input() -> None:
    res = build_commenters([], SYNTHETIC_POSTS)
    assert res == {"commenters": [], "comments": [], "unresolved": []}


def test_module3_to_module4_integration() -> None:
    post_urls = [p["post_url"] for p in SYNTHETIC_POSTS]
    synthetic_raw_rows = [
        {
            "id": "c-int-1",
            "postUrl": SYNTHETIC_POSTS[0]["post_url"],
            "text": "Great point on K12 outreach",
            "actor": {
                "name": "Morgan Chen",
                "linkedinUrl": "https://www.linkedin.com/in/morgan-chen/?miniProfileUrn=urn:1",
                "position": "Director of Curriculum",
            },
        },
        {
            "id": "c-int-2",
            "postUrl": SYNTHETIC_POSTS[1]["post_url"],
            "text": "Following up on this",
            "actor": {
                "name": "Morgan Chen",
                "linkedinUrl": "https://www.linkedin.com/in/morgan-chen?miniProfileUrn=urn:2",
                "position": "Director of Curriculum",
            },
        },
        {
            "id": "c-int-unresolved",
            "text": "Missing source post link",
            "actor": {
                "name": "Casey",
                "linkedinUrl": "https://www.linkedin.com/in/casey",
            },
        },
    ]

    def fake_actor_client(_req: dict) -> list[dict]:
        return synthetic_raw_rows

    with tempfile.TemporaryDirectory() as tmpdir:
        fetched = fetch_comments(
            post_urls,
            live=True,
            cache_dir=tmpdir,
            actor_client=fake_actor_client,
        )

    # Path A: Module 3 fetch_comments -> attribute_comments -> Module 4 build_commenters
    attributed, unattributed = attribute_comments(fetched, SYNTHETIC_POSTS)
    res_a = build_commenters(attributed, SYNTHETIC_POSTS)

    assert len(res_a["commenters"]) == 1
    commenter = res_a["commenters"][0]
    assert commenter["profile_url"] == "https://www.linkedin.com/in/morgan-chen"
    assert commenter["post_ids"] == ["post-1", "post-2"]
    assert commenter["post_urls"] == [SYNTHETIC_POSTS[0]["post_url"], SYNTHETIC_POSTS[1]["post_url"]]
    assert commenter["country_hint"] is None
    assert len(res_a["comments"]) == 2
    assert len(unattributed) == 1
    assert unattributed[0]["attribution_error"] == "missing_source_post"
    assert res_a["unresolved"] == []
    assert len(res_a["comments"]) + len(unattributed) + len(res_a["unresolved"]) == len(fetched)

    # Path B: Module 3 fetch_comments -> Module 4 build_commenters directly
    res_b = build_commenters(fetched, SYNTHETIC_POSTS)
    assert len(res_b["commenters"]) == 1
    assert res_b["commenters"][0]["post_urls"] == [SYNTHETIC_POSTS[0]["post_url"], SYNTHETIC_POSTS[1]["post_url"]]
    assert len(res_b["comments"]) == 2
    assert len(res_b["unresolved"]) == 1
    assert res_b["unresolved"][0]["unresolved_reason"] == "missing_source_post"
    assert len(res_b["comments"]) + len(res_b["unresolved"]) == len(fetched)


if __name__ == "__main__":
    test_same_profile_different_query_strings_across_two_posts()
    print("PASS: test_same_profile_different_query_strings_across_two_posts")
    test_same_name_and_actor_id_different_profile_urls()
    print("PASS: test_same_name_and_actor_id_different_profile_urls")
    test_repeating_comment_id_across_distinct_posts()
    print("PASS: test_repeating_comment_id_across_distinct_posts")
    test_missing_profile_url_and_ambiguous_source_post_unresolved()
    print("PASS: test_missing_profile_url_and_ambiguous_source_post_unresolved")
    test_empty_input()
    print("PASS: test_empty_input")
    test_module3_to_module4_integration()
    print("PASS: test_module3_to_module4_integration")
