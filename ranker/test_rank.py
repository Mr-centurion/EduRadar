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
from ranker.clients import LLMClient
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
        "category": "school_leader",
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
            delay_seconds=0,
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
            delay_seconds=0,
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
        "category": "other",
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
            delay_seconds=0,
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
            delay_seconds=0,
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
        "category": "education_sector_professional",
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
    if not Path("raw").exists():
        print("SKIP: raw/ not present")
        return
    selected = json.loads(Path("raw/selected_posts.json").read_text(encoding="utf-8"))
    raw_rows = json.loads(Path("raw/raw_comments_1.json").read_text(encoding="utf-8"))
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


def test_llm_client_retries_transient_and_not_4xx() -> None:
    class FakeAPIError(Exception):
        def __init__(self, msg: str, code: int, status: str) -> None:
            super().__init__(msg)
            self.code = code
            self.status = status

    # Transient 503 -> retries 2 times with [2, 4], then raises with code & status.
    sleeps: list[float] = []

    class Always503Models:
        def __init__(self) -> None:
            self.calls = 0

        def generate_content(self, **_kwargs):
            self.calls += 1
            raise FakeAPIError("secret body", 503, "UNAVAILABLE")

    sdk_503 = type("SDK", (), {"models": Always503Models()})()
    c503 = LLMClient(api_key="KEY_SECRET", model_name="m", sdk_client=sdk_503, sleep_fn=sleeps.append)
    try:
        c503.complete("prompt")
        raise AssertionError("Expected RuntimeError on 503")
    except RuntimeError as exc:
        msg = str(exc)
        assert "FakeAPIError" in msg
        assert "503" in msg
        assert "UNAVAILABLE" in msg
        assert "KEY_SECRET" not in msg
        assert "secret body" not in msg
    assert sdk_503.models.calls == 3
    assert sleeps == [2, 4]

    # Non-transient 400, 401, and 429 -> 0 retries (1 call).
    for bad_code, bad_status in (
        (400, "INVALID_ARGUMENT"),
        (401, "UNAUTHENTICATED"),
        (429, "RESOURCE_EXHAUSTED"),
    ):
        sleeps_4xx: list[float] = []

        class Always4xxModels:
            def __init__(self) -> None:
                self.calls = 0

            def generate_content(self, **_kwargs):
                self.calls += 1
                raise FakeAPIError("bad request KEY_SECRET secret_prompt_text", bad_code, bad_status)

        sdk_4xx = type("SDK", (), {"models": Always4xxModels()})()
        c4xx = LLMClient(api_key="KEY_SECRET", model_name="m", sdk_client=sdk_4xx, sleep_fn=sleeps_4xx.append)
        try:
            c4xx.complete("secret_prompt_text")
            raise AssertionError(f"Expected RuntimeError on {bad_code}")
        except RuntimeError as exc:
            msg = str(exc)
            assert str(bad_code) in msg
            assert bad_status in msg
            assert "KEY_SECRET" not in msg
            assert "secret_prompt_text" not in msg
        assert sdk_4xx.models.calls == 1
        assert sleeps_4xx == []


def test_partial_failure_continues_and_caches_first_two() -> None:
    commenters = [
        {
            "profile_url": f"https://www.linkedin.com/in/u{i}",
            "headline": f"Principal {i}",
            "country_hint": "in",
            "is_post_author": False,
            "comment_texts": [f"Comment {i}"],
            "post_snippets": ["K12"],
        }
        for i in range(4)
    ]

    class FailOnThirdClient:
        model_name = "mock-model"

        def __init__(self) -> None:
            self.calls = 0

        def complete(self, prompt: str) -> str:
            self.calls += 1
            if self.calls == 3:
                raise RuntimeError("LLM API call failed (ServerError, code=503, status=UNAVAILABLE)")
            idx = self.calls - 1 if self.calls < 3 else 3
            return json.dumps({
                "score": 8,
                "category": "school_leader",
                "indicators": ["Principal"],
                "evidence": [f"Principal {idx}"],
                "reason": "School leader.",
                "confidence": "high",
            })

    with tempfile.TemporaryDirectory() as tmpdir:
        cache_file = Path(tmpdir) / "cache.json"
        client = FailOnThirdClient()
        out = rank_commenters(
            commenters,
            client,
            rubric_path="ranker/rubric.md",
            cache_path=str(cache_file),
            delay_seconds=0,
        )
        assert len(out) == 4
        assert out[0]["score"] == 8
        assert out[1]["score"] == 8
        assert out[2]["score"] is None
        assert out[2]["confidence"] == "low"
        assert "503" in out[2]["error"]
        assert out[3]["score"] == 8

        saved_cache = json.loads(cache_file.read_text(encoding="utf-8"))
        assert len(saved_cache) == 3  # u0, u1, u3 persisted; failed u2 not cached


def test_invalid_category_retried_and_rejected() -> None:
    commenter = {
        "profile_url": "https://www.linkedin.com/in/bad-cat",
        "headline": "Director",
        "country_hint": None,
        "is_post_author": False,
        "comment_texts": ["Hello"],
        "post_snippets": ["K12"],
    }
    bad_reply = json.dumps({
        "score": 5,
        "category": "invented_category",
        "indicators": [],
        "evidence": [],
        "reason": "Test.",
        "confidence": "low",
    })
    client = MockClient([bad_reply, bad_reply])
    with tempfile.TemporaryDirectory() as tmpdir:
        out = rank_commenters(
            [commenter],
            client,
            rubric_path="ranker/rubric.md",
            cache_path=str(Path(tmpdir) / "cache.json"),
            delay_seconds=0,
        )
        assert len(client.calls) == 2
        assert out[0]["score"] is None
        assert out[0]["confidence"] == "low"
        assert "invalid category" in out[0]["error"]


def test_pacing_sleeps_between_api_calls_only_and_skips_cache() -> None:
    commenters = [
        {
            "profile_url": f"https://www.linkedin.com/in/pace-{i}",
            "headline": f"Principal {i}",
            "country_hint": None,
            "is_post_author": False,
            "comment_texts": [f"Comment {i}"],
            "post_snippets": ["K12"],
        }
        for i in range(3)
    ]
    replies = [
        json.dumps({
            "score": 8,
            "category": "school_leader",
            "indicators": [],
            "evidence": [f"Principal {i}"],
            "reason": "Leader.",
            "confidence": "high",
        })
        for i in range(3)
    ]
    with tempfile.TemporaryDirectory() as tmpdir:
        cache_file = str(Path(tmpdir) / "cache.json")
        sleeps1: list[float] = []
        c1 = MockClient(replies)
        rank_commenters(
            commenters,
            c1,
            rubric_path="ranker/rubric.md",
            cache_path=cache_file,
            delay_seconds=8.0,
            sleep_fn=sleeps1.append,
        )
        assert sleeps1 == [8.0, 8.0]  # 3 calls -> 2 inter-call sleeps

        sleeps2: list[float] = []
        c2 = MockClient([])
        rank_commenters(
            commenters,
            c2,
            rubric_path="ranker/rubric.md",
            cache_path=cache_file,
            delay_seconds=8.0,
            sleep_fn=sleeps2.append,
        )
        assert c2.calls == []
        assert sleeps2 == []  # 0 sleeps on cache hits


def test_prompt_template_change_invalidates_cache() -> None:
    import ranker.rank as rank_mod

    commenter = {
        "profile_url": "https://www.linkedin.com/in/tmpl-1",
        "headline": "Principal",
        "country_hint": None,
        "is_post_author": False,
        "comment_texts": ["Hello"],
        "post_snippets": ["K12"],
    }
    reply = json.dumps({
        "score": 8,
        "category": "school_leader",
        "indicators": ["Principal"],
        "evidence": ["Principal"],
        "reason": "Leader.",
        "confidence": "high",
    })
    with tempfile.TemporaryDirectory() as tmpdir:
        cache_file = str(Path(tmpdir) / "cache.json")
        c1 = MockClient([reply])
        rank_commenters([commenter], c1, rubric_path="ranker/rubric.md", cache_path=cache_file, delay_seconds=0)
        assert len(c1.calls) == 1

        orig_build = rank_mod.build_prompt
        try:
            rank_mod.build_prompt = lambda com, rub: orig_build(com, rub) + "\nEXTRA_TEMPLATE_LINE"
            c2 = MockClient([reply])
            rank_commenters([commenter], c2, rubric_path="ranker/rubric.md", cache_path=cache_file, delay_seconds=0)
            assert len(c2.calls) == 1  # cache miss due to template change
        finally:
            rank_mod.build_prompt = orig_build


def test_pacing_applies_before_retry_attempt() -> None:
    commenter = {
        "profile_url": "https://www.linkedin.com/in/retry-pace",
        "headline": "Principal",
        "country_hint": None,
        "is_post_author": False,
        "comment_texts": ["Hello"],
        "post_snippets": ["K12"],
    }
    good = json.dumps({
        "score": 8,
        "category": "school_leader",
        "indicators": ["Principal"],
        "evidence": ["Principal"],
        "reason": "Leader.",
        "confidence": "high",
    })
    sleeps: list[float] = []
    client = MockClient(["not json", good])
    with tempfile.TemporaryDirectory() as tmpdir:
        out = rank_commenters(
            [commenter],
            client,
            rubric_path="ranker/rubric.md",
            cache_path=str(Path(tmpdir) / "cache.json"),
            delay_seconds=5.0,
            sleep_fn=sleeps.append,
        )
        assert len(client.calls) == 2
        assert out[0]["score"] == 8
        assert sleeps == [5.0]  # slept before the retry attempt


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
    test_llm_client_retries_transient_and_not_4xx()
    print("PASS: test_llm_client_retries_transient_and_not_4xx")
    test_partial_failure_continues_and_caches_first_two()
    print("PASS: test_partial_failure_continues_and_caches_first_two")
    test_invalid_category_retried_and_rejected()
    print("PASS: test_invalid_category_retried_and_rejected")
    test_pacing_sleeps_between_api_calls_only_and_skips_cache()
    print("PASS: test_pacing_sleeps_between_api_calls_only_and_skips_cache")
    test_prompt_template_change_invalidates_cache()
    print("PASS: test_prompt_template_change_invalidates_cache")
    test_pacing_applies_before_retry_attempt()
    print("PASS: test_pacing_applies_before_retry_attempt")
