"""Offline unit tests for Module 5 plumbing (ranker/prompt.py and ranker/rank.py)."""

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from build_commenters import build_commenters
from fetch_comments import attribute_comments, fetch_comments
from ranker.prompt import build_prompt
from ranker.rank import rank_commenters


class MockClient:
    def __init__(self, responses: list[str], model_name: str = "mock-model") -> None:
        self.responses = list(responses)
        self.model_name = model_name
        self.calls: list[str] = []

    def complete(self, prompt: str) -> str:
        self.calls.append(prompt)
        return self.responses.pop(0)


def test_valid_response_accepted() -> None:
    rubric = Path("ranker/rubric.md").read_text(encoding="utf-8")
    commenter = {
        "profile_url": "https://www.linkedin.com/in/test-1",
        "name": "Test Person",
        "headline": "Principal at Oak K12 Academy",
        "country_hint": "us",
        "is_post_author": False,
        "comment_texts": ["We are evaluating K12 curriculum tools."],
        "post_snippets": ["Selling to schools in 2026"],
    }
    valid_json = json.dumps({
        "score": 8,
        "category": "K12 School Leader",
        "indicators": ["Principal", "evaluating K12 curriculum"],
        "evidence": ["Principal at Oak K12 Academy", "evaluating K12 curriculum tools"],
        "reason": "Headline shows school leadership and comment shows active evaluation.",
        "confidence": "high",
    })
    client = MockClient([valid_json])
    with tempfile.TemporaryDirectory() as tmpdir:
        out = rank_commenters(
            [commenter],
            client,
            rubric_path="ranker/rubric.md",
            cache_path=str(Path(tmpdir) / "cache.json"),
        )
        assert len(out) == 1
        assert out[0]["profile_url"] == commenter["profile_url"]
        assert out[0]["score"] == 8
        assert out[0]["confidence"] == "high"
        assert out[0]["evidence_unverified"] is False
        assert out[0]["error"] is None
        assert len(client.calls) == 1
        assert rubric.splitlines()[0] in client.calls[0]


def test_malformed_json_retried_then_marked_error() -> None:
    commenter = {
        "profile_url": "https://www.linkedin.com/in/test-bad",
        "headline": None,
        "country_hint": None,
        "is_post_author": False,
        "comment_texts": ["Interested"],
        "post_snippets": ["Hiring post"],
    }
    client = MockClient(["not json", "{bad json"])
    with tempfile.TemporaryDirectory() as tmpdir:
        out = rank_commenters(
            [commenter],
            client,
            rubric_path="ranker/rubric.md",
            cache_path=str(Path(tmpdir) / "cache.json"),
        )
        assert len(client.calls) == 2
        assert out[0]["score"] is None
        assert out[0]["confidence"] == "low"
        assert out[0]["error"] and out[0]["error"].startswith("invalid_json:")


def test_evidence_not_in_input_dropped_and_flagged() -> None:
    commenter = {
        "profile_url": "https://www.linkedin.com/in/test-ev",
        "headline": "Sales Director",
        "country_hint": "in",
        "is_post_author": False,
        "comment_texts": ["Great insights on schools."],
        "post_snippets": ["K12 sales discussion"],
    }
    reply = json.dumps({
        "score": 5,
        "category": "EdTech Sales",
        "indicators": ["Sales Director"],
        "evidence": ["Sales Director", "Fabricated quote not in input"],
        "reason": "Works in sales.",
        "confidence": "medium",
    })
    client = MockClient([reply])
    with tempfile.TemporaryDirectory() as tmpdir:
        out = rank_commenters(
            [commenter],
            client,
            rubric_path="ranker/rubric.md",
            cache_path=str(Path(tmpdir) / "cache.json"),
        )
        assert out[0]["evidence"] == ["Sales Director"]
        assert out[0]["evidence_unverified"] is True


def test_is_post_author_excluded() -> None:
    commenter = {
        "profile_url": "https://www.linkedin.com/in/post-author",
        "headline": "CEO",
        "country_hint": None,
        "is_post_author": True,
        "comment_texts": ["Thanks for commenting!"],
        "post_snippets": ["My post"],
    }
    client = MockClient([])
    with tempfile.TemporaryDirectory() as tmpdir:
        out = rank_commenters(
            [commenter],
            client,
            rubric_path="ranker/rubric.md",
            cache_path=str(Path(tmpdir) / "cache.json"),
        )
        assert len(client.calls) == 0
        assert out[0]["excluded"] is True
        assert out[0]["score"] is None


def test_cache_hit_makes_zero_client_calls() -> None:
    commenter = {
        "profile_url": "https://www.linkedin.com/in/test-cache",
        "headline": "Teacher",
        "country_hint": "ca",
        "is_post_author": False,
        "comment_texts": ["Helpful post"],
        "post_snippets": ["K12 outreach"],
    }
    reply = json.dumps({
        "score": 4,
        "category": "Educator",
        "indicators": ["Teacher"],
        "evidence": ["Teacher"],
        "reason": "Classroom teacher without purchasing authority mentioned.",
        "confidence": "medium",
    })
    with tempfile.TemporaryDirectory() as tmpdir:
        cache_file = str(Path(tmpdir) / "cache.json")
        c1 = MockClient([reply])
        out1 = rank_commenters([commenter], c1, rubric_path="ranker/rubric.md", cache_path=cache_file)
        assert len(c1.calls) == 1

        c2 = MockClient([])
        out2 = rank_commenters([commenter], c2, rubric_path="ranker/rubric.md", cache_path=cache_file)
        assert len(c2.calls) == 0
        assert out1 == out2


def test_real_commenters_prompt_anonymization() -> None:
    selected = json.loads(Path("raw/selected_posts.json").read_text(encoding="utf-8"))
    raw_rows = fetch_comments([p["post_url"] for p in selected], live=False, cache_dir="raw", selected_posts=selected)
    attributed, _ = attribute_comments(raw_rows, selected)
    built = build_commenters(attributed, selected)
    rubric = Path("ranker/rubric.md").read_text(encoding="utf-8")

    commenters = built["commenters"]
    assert len(commenters) == 25

    checked = 0
    for idx, commenter in enumerate(commenters, start=1):
        prompt = build_prompt(
            {
                "id": f"c{idx:03d}",
                "headline": commenter["headline"],
                "country_hint": commenter["country_hint"],
                "comment_texts": [
                    c["text"] for c in built["comments"] if c["profile_url"] == commenter["profile_url"]
                ],
                "post_snippets": [
                    p["snippet"] for p in selected if p["post_id"] in commenter["post_ids"]
                ],
            },
            rubric,
        )
        assert commenter["profile_url"] not in prompt
        if commenter["name"]:
            assert commenter["name"] not in prompt
        checked += 1

    print(f"ANONYMIZATION_CHECK: checked={checked}, excluded_post_authors={sum(1 for c in commenters if c['is_post_author'])}")


if __name__ == "__main__":
    test_valid_response_accepted()
    print("PASS: test_valid_response_accepted")
    test_malformed_json_retried_then_marked_error()
    print("PASS: test_malformed_json_retried_then_marked_error")
    test_evidence_not_in_input_dropped_and_flagged()
    print("PASS: test_evidence_not_in_input_dropped_and_flagged")
    test_is_post_author_excluded()
    print("PASS: test_is_post_author_excluded")
    test_cache_hit_makes_zero_client_calls()
    print("PASS: test_cache_hit_makes_zero_client_calls")
    test_real_commenters_prompt_anonymization()
    print("PASS: test_real_commenters_prompt_anonymization")
