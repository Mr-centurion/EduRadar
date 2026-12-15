"""Offline unit tests for ranker/clients.py and run_rank.py (mock client only)."""

import io
import json
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

from ranker.clients import LLMClient
from run_rank import run_ranking


class MockLLMClient:
    is_live = True

    def __init__(self, model_name: str = "mock-gemini") -> None:
        self.model_name = model_name
        self.calls = 0

    def complete(self, prompt: str) -> str:
        self.calls += 1
        return json.dumps({
            "score": 3,
            "category": "other",
            "indicators": [],
            "evidence": [],
            "reason": "Sparse evidence.",
            "confidence": "low",
        })


def test_refuses_without_live() -> None:
    try:
        run_ranking(live=False, client=MockLLMClient())
        raise AssertionError("Expected RuntimeError without --live")
    except RuntimeError as exc:
        assert "--live" in str(exc)


def test_refuses_without_author_header() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        bad_rubric = Path(tmpdir) / "rubric.md"
        bad_rubric.write_text("No author header here\n", encoding="utf-8")
        try:
            run_ranking(live=True, rubric_path=str(bad_rubric), client=MockLLMClient())
            raise AssertionError("Expected RuntimeError when rubric lacks # AUTHOR: ")
        except RuntimeError as exc:
            assert "# AUTHOR: " in str(exc)


def test_aborts_over_30_commenters_before_any_call() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        selected = [{"post_id": "p1", "post_url": "https://www.linkedin.com/posts/p1", "snippet": "S", "author_profile_url": "https://www.linkedin.com/in/author"}]
        raw_comments = [
            {
                "id": f"c{i}",
                "postId": "p1",
                "commentary": f"Comment {i}",
                "actor": {"name": f"User {i}", "linkedinUrl": f"https://www.linkedin.com/in/u{i}"},
            }
            for i in range(31)
        ]
        sel_file = tmp / "selected.json"
        com_file = tmp / "comments.json"
        rub_file = tmp / "rubric.md"
        sel_file.write_text(json.dumps(selected), encoding="utf-8")
        com_file.write_text(json.dumps(raw_comments), encoding="utf-8")
        rub_file.write_text("# AUTHOR: Test\nRubric body\n", encoding="utf-8")

        client = MockLLMClient()
        try:
            run_ranking(
                live=True,
                comments_path=str(com_file),
                selected_path=str(sel_file),
                rubric_path=str(rub_file),
                cache_path=str(tmp / "cache.json"),
                output_path=str(tmp / "ranked.json"),
                client=client,
            )
            raise AssertionError("Expected RuntimeError for > 30 commenters")
        except RuntimeError as exc:
            assert "30" in str(exc)
            assert client.calls == 0


def test_output_rows_excluded_author_and_cache_rerun() -> None:
    if not Path("raw").exists():
        print("SKIP: raw/ not present")
        return
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        out_file = tmp / "ranked.json"
        cache_file = tmp / "cache.json"
        client1 = MockLLMClient()

        summary1 = run_ranking(
            live=True,
            comments_path="raw/raw_comments_1.json",
            selected_path="raw/selected_posts.json",
            rubric_path="ranker/rubric.md",
            cache_path=str(cache_file),
            output_path=str(out_file),
            client=client1,
            delay_seconds=0,
        )
        rows = json.loads(out_file.read_text(encoding="utf-8"))
        assert len(rows) == 25
        assert len({r["profile_url"] for r in rows}) == 25
        excluded = [r for r in rows if r["excluded"]]
        assert len(excluded) == 1
        assert excluded[0]["score"] is None
        assert summary1["ranked"] == 24
        assert summary1["excluded"] == 1
        assert summary1["null_scores"] == 0
        assert summary1["confidence_counts"] == {"low": 24, "medium": 0, "high": 0}
        assert summary1["api_calls"] > 0
        assert summary1["api_calls"] + summary1["cache_hits"] == 24

        client2 = MockLLMClient()
        summary2 = run_ranking(
            live=True,
            comments_path="raw/raw_comments_1.json",
            selected_path="raw/selected_posts.json",
            rubric_path="ranker/rubric.md",
            cache_path=str(cache_file),
            output_path=str(out_file),
            client=client2,
            delay_seconds=0,
        )
        assert client2.calls == 0
        assert summary2["api_calls"] == 0
        assert summary2["cache_hits"] == 24


def test_llm_client_never_leaks_api_key_in_error_or_stdout() -> None:
    secret_key = "SUPER_SECRET_TEST_KEY_12345"

    class FailingModels:
        def generate_content(self, **_kwargs):
            raise ValueError(f"upstream rejected key {secret_key}")

    class FailingSDK:
        models = FailingModels()

    client = LLMClient(api_key=secret_key, model_name="gemini-test", sdk_client=FailingSDK())
    buf = io.StringIO()
    with redirect_stdout(buf):
        try:
            client.complete("secret prompt text")
            raise AssertionError("Expected RuntimeError on SDK failure")
        except RuntimeError as exc:
            assert secret_key not in str(exc)
            assert "secret prompt text" not in str(exc)
    assert secret_key not in buf.getvalue()


def test_429_stops_cleanly_with_exit_code_2_and_resumes() -> None:
    class RateLimitOnThirdClient:
        is_live = True
        model_name = "mock-gemini"

        def __init__(self) -> None:
            self.calls = 0

        def complete(self, prompt: str) -> str:
            self.calls += 1
            if self.calls == 3:
                raise RuntimeError("LLM API call failed (ClientError, code=429, status=RESOURCE_EXHAUSTED)")
            return json.dumps({
                "score": 3,
                "category": "other",
                "indicators": [],
                "evidence": [],
                "reason": "Sparse.",
                "confidence": "low",
            })

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        selected = [{"post_id": "p1", "post_url": "https://www.linkedin.com/posts/p1", "snippet": "S", "author_profile_url": "https://www.linkedin.com/in/author"}]
        raw_comments = [
            {
                "id": f"c{i}",
                "postId": "p1",
                "commentary": f"Comment {i}",
                "actor": {"name": f"User {i}", "linkedinUrl": f"https://www.linkedin.com/in/u{i}"},
            }
            for i in range(4)
        ]
        sel_file = tmp / "selected.json"
        com_file = tmp / "comments.json"
        rub_file = tmp / "rubric.md"
        cache_file = tmp / "cache.json"
        out_file = tmp / "ranked.json"
        sel_file.write_text(json.dumps(selected), encoding="utf-8")
        com_file.write_text(json.dumps(raw_comments), encoding="utf-8")
        rub_file.write_text("# AUTHOR: Test\nRubric body\n", encoding="utf-8")

        buf = io.StringIO()
        with redirect_stdout(buf):
            try:
                run_ranking(
                    live=True,
                    comments_path=str(com_file),
                    selected_path=str(sel_file),
                    rubric_path=str(rub_file),
                    cache_path=str(cache_file),
                    output_path=str(out_file),
                    client=RateLimitOnThirdClient(),
                    delay_seconds=0,
                )
                raise AssertionError("Expected SystemExit(2)")
            except SystemExit as exc:
                assert exc.code == 2

        msg = json.loads(buf.getvalue().strip())
        assert msg == {"rate_limited": True, "done": 2, "remaining": 2}

        # Rerun resumes from cache for the first 2 rows and completes the remaining 2.
        c2 = MockLLMClient()
        summary = run_ranking(
            live=True,
            comments_path=str(com_file),
            selected_path=str(sel_file),
            rubric_path=str(rub_file),
            cache_path=str(cache_file),
            output_path=str(out_file),
            client=c2,
            delay_seconds=0,
        )
        assert c2.calls == 2
        assert summary["ranked"] == 4


def test_llm_client_429_propagates_to_exit_code_2() -> None:
    class Fake429Error(Exception):
        code = 429
        status = "RESOURCE_EXHAUSTED"

    class Models429:
        def __init__(self) -> None:
            self.calls = 0

        def generate_content(self, **_kwargs):
            self.calls += 1
            raise Fake429Error("rate limited")

    sdk = type("SDK", (), {"models": Models429()})()
    client = LLMClient(api_key="KEY", model_name="mock-gemini", sdk_client=sdk)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        selected = [{"post_id": "p1", "post_url": "https://www.linkedin.com/posts/p1", "snippet": "S", "author_profile_url": "https://www.linkedin.com/in/author"}]
        raw_comments = [{"id": "c0", "postId": "p1", "commentary": "Hi", "actor": {"name": "U0", "linkedinUrl": "https://www.linkedin.com/in/u0"}}]
        sel_file = tmp / "selected.json"
        com_file = tmp / "comments.json"
        rub_file = tmp / "rubric.md"
        sel_file.write_text(json.dumps(selected), encoding="utf-8")
        com_file.write_text(json.dumps(raw_comments), encoding="utf-8")
        rub_file.write_text("# AUTHOR: Test\nRubric\n", encoding="utf-8")

        buf = io.StringIO()
        with redirect_stdout(buf):
            try:
                run_ranking(
                    live=True,
                    comments_path=str(com_file),
                    selected_path=str(sel_file),
                    rubric_path=str(rub_file),
                    cache_path=str(tmp / "cache.json"),
                    output_path=str(tmp / "ranked.json"),
                    client=client,
                    delay_seconds=0,
                )
                raise AssertionError("Expected SystemExit(2)")
            except SystemExit as exc:
                assert exc.code == 2
        assert sdk.models.calls == 1
        assert json.loads(buf.getvalue().strip()) == {"rate_limited": True, "done": 0, "remaining": 1}


def test_cli_requires_comments_file() -> None:
    r = subprocess.run([sys.executable, "run_rank.py", "--live"], capture_output=True, text=True)
    assert r.returncode != 0
    assert "--comments-file" in r.stderr


def test_labelled_first_ordering_cache_and_429_resume() -> None:
    class OrderRecordingClient:
        is_live = True
        model_name = "mock-gemini"

        def __init__(self, fail_on_call: int | None = None) -> None:
            self.seen_headlines: list[str] = []
            self.fail_on_call = fail_on_call

        def complete(self, prompt: str) -> str:
            if self.fail_on_call is not None and len(self.seen_headlines) + 1 == self.fail_on_call:
                raise RuntimeError("LLM API call failed (ClientError, code=429, status=RESOURCE_EXHAUSTED)")
            for line in prompt.splitlines():
                if '"headline":' in line:
                    self.seen_headlines.append(line.strip())
                    break
            return json.dumps({
                "score": 4,
                "category": "other",
                "indicators": [],
                "evidence": [],
                "reason": "Test.",
                "confidence": "low",
            })

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        selected = [{"post_id": "p1", "post_url": "https://www.linkedin.com/posts/p1", "snippet": "S", "author_profile_url": "https://www.linkedin.com/in/author"}]
        raw_comments = [
            {"id": "c0", "postId": "p1", "commentary": "A", "actor": {"name": "U0", "linkedinUrl": "https://www.linkedin.com/in/u0", "headline": "H0_unlabelled"}},
            {"id": "c1", "postId": "p1", "commentary": "B", "actor": {"name": "U1", "linkedinUrl": "https://www.linkedin.com/in/u1", "headline": "H1_labelled"}},
            {"id": "c2", "postId": "p1", "commentary": "C", "actor": {"name": "U2", "linkedinUrl": "https://www.linkedin.com/in/u2", "headline": "H2_unlabelled"}},
            {"id": "c3", "postId": "p1", "commentary": "D", "actor": {"name": "U3", "linkedinUrl": "https://www.linkedin.com/in/u3", "headline": "H3_labelled"}},
        ]
        sel_f = tmp / "selected.json"
        com_f = tmp / "comments.json"
        rub_f = tmp / "rubric.md"
        key_f = tmp / "labels_key.json"
        sel_f.write_text(json.dumps(selected), encoding="utf-8")
        com_f.write_text(json.dumps(raw_comments), encoding="utf-8")
        rub_f.write_text("# AUTHOR: Test\nRubric\n", encoding="utf-8")
        key_f.write_text(json.dumps({
            "L01": "https://www.linkedin.com/in/u1",
            "L02": "https://www.linkedin.com/in/u3",
        }), encoding="utf-8")

        # (d) missing labels_key.json exits non-zero
        try:
            run_ranking(
                live=True,
                comments_path=str(com_f),
                selected_path=str(sel_f),
                rubric_path=str(rub_f),
                cache_path=str(tmp / "c_miss.json"),
                output_path=str(tmp / "r_miss.json"),
                client=OrderRecordingClient(),
                delay_seconds=0,
                labelled_first=True,
                labels_key_path=str(tmp / "nonexistent_key.json"),
            )
            raise AssertionError("Expected SystemExit(1) for missing labels_key.json")
        except SystemExit as exc:
            assert exc.code == 1

        # (a) with --labelled-first, uncached labelled commenters called first
        c_first = OrderRecordingClient()
        cache_a = tmp / "cache_a.json"
        out_a = tmp / "ranked_a.json"
        run_ranking(
            live=True,
            comments_path=str(com_f),
            selected_path=str(sel_f),
            rubric_path=str(rub_f),
            cache_path=str(cache_a),
            output_path=str(out_a),
            client=c_first,
            delay_seconds=0,
            labelled_first=True,
            labels_key_path=str(key_f),
        )
        assert c_first.seen_headlines == [
            '"headline": "H1_labelled",',
            '"headline": "H3_labelled",',
            '"headline": "H0_unlabelled",',
            '"headline": "H2_unlabelled",',
        ]

        # (b) & (c) without --labelled-first: same cache keys (0 calls!) and identical ranked.json order
        c_second = OrderRecordingClient()
        out_b = tmp / "ranked_b.json"
        sum_b = run_ranking(
            live=True,
            comments_path=str(com_f),
            selected_path=str(sel_f),
            rubric_path=str(rub_f),
            cache_path=str(cache_a),
            output_path=str(out_b),
            client=c_second,
            delay_seconds=0,
            labelled_first=False,
        )
        assert c_second.seen_headlines == []
        assert sum_b["cache_hits"] == 4
        rows_a = json.loads(out_a.read_text(encoding="utf-8"))
        rows_b = json.loads(out_b.read_text(encoding="utf-8"))
        assert [r["profile_url"] for r in rows_a] == [r["profile_url"] for r in rows_b]

        # (e) 429 mid-run exits with code 2 and rerun resumes
        cache_429 = tmp / "cache_429.json"
        out_429 = tmp / "ranked_429.json"
        c_429 = OrderRecordingClient(fail_on_call=3)
        try:
            run_ranking(
                live=True,
                comments_path=str(com_f),
                selected_path=str(sel_f),
                rubric_path=str(rub_f),
                cache_path=str(cache_429),
                output_path=str(out_429),
                client=c_429,
                delay_seconds=0,
                labelled_first=True,
                labels_key_path=str(key_f),
            )
            raise AssertionError("Expected SystemExit(2)")
        except SystemExit as exc:
            assert exc.code == 2

        c_resume = OrderRecordingClient()
        sum_res = run_ranking(
            live=True,
            comments_path=str(com_f),
            selected_path=str(sel_f),
            rubric_path=str(rub_f),
            cache_path=str(cache_429),
            output_path=str(out_429),
            client=c_resume,
            delay_seconds=0,
            labelled_first=True,
            labels_key_path=str(key_f),
        )
        assert sum_res["api_calls"] == 2
        assert sum_res["cache_hits"] == 2


def test_cache_only_mode_keys_partial_hits_and_guards() -> None:
    class ForbidCallClient:
        is_live = False
        model_name = "shared-model-name"

        def complete(self, _prompt: str) -> str:
            raise AssertionError("LLM client must never be called in --cache-only mode")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        selected = [{"post_id": "p1", "post_url": "https://www.linkedin.com/posts/p1", "snippet": "S", "author_profile_url": "https://www.linkedin.com/in/author"}]
        raw_comments = [
            {"id": "c0", "postId": "p1", "commentary": "A", "actor": {"name": "U0", "linkedinUrl": "https://www.linkedin.com/in/u0", "headline": "H0"}},
            {"id": "c1", "postId": "p1", "commentary": "B", "actor": {"name": "U1", "linkedinUrl": "https://www.linkedin.com/in/u1", "headline": "H1"}},
        ]
        sel_f = tmp / "selected.json"
        com_f = tmp / "comments.json"
        rub_f = tmp / "rubric.md"
        cache_f = tmp / "cache.json"
        sel_f.write_text(json.dumps(selected), encoding="utf-8")
        com_f.write_text(json.dumps(raw_comments), encoding="utf-8")
        rub_f.write_text("# AUTHOR: Test\nRubric\n", encoding="utf-8")

        # Populate cache via live path for U0 only
        class OneShotLive:
            is_live = True
            model_name = "shared-model-name"

            def complete(self, _prompt: str) -> str:
                return json.dumps({
                    "score": 6,
                    "category": "education_consultant",
                    "indicators": [],
                    "evidence": [],
                    "reason": "Consultant.",
                    "confidence": "medium",
                })

        # Seed cache for first commenter only
        from ranker.rank import _cache_key
        key_u0 = _cache_key(
            {"headline": "H0", "country_hint": None, "comment_texts": ["A"], "post_snippets": ["S"]},
            "# AUTHOR: Test\nRubric\n",
            "shared-model-name",
        )
        cache_f.write_text(json.dumps({key_u0: {
            "score": 6, "category": "education_consultant", "indicators": [],
            "evidence": [], "reason": "Consultant.", "confidence": "medium",
            "evidence_unverified": False, "error": None,
        }}), encoding="utf-8")

        out_partial = tmp / "partial.json"
        summary = run_ranking(
            live=False,
            cache_only=True,
            comments_path=str(com_f),
            selected_path=str(sel_f),
            rubric_path=str(rub_f),
            cache_path=str(cache_f),
            output_path=str(out_partial),
            client=ForbidCallClient(),
        )
        assert summary["ranked"] == 1
        assert summary["unranked"] == 1
        assert summary["errors"] == 0
        assert summary["api_calls"] == 0
        rows = json.loads(out_partial.read_text(encoding="utf-8"))
        assert rows[0]["status"] == "ranked" and rows[0]["score"] == 6
        assert rows[1]["status"] == "unranked" and rows[1]["score"] is None and rows[1]["error"] is None

        # Guard: cannot pass both --live and --cache-only
        try:
            run_ranking(live=True, cache_only=True, output_path=str(out_partial))
            raise AssertionError("Expected RuntimeError for --live + --cache-only")
        except RuntimeError:
            pass

        # Guard: cannot write --cache-only to raw/ranked.json
        try:
            run_ranking(live=False, cache_only=True, output_path="raw/ranked.json")
            raise AssertionError("Expected RuntimeError for writing to raw/ranked.json")
        except RuntimeError:
            pass

        # Guard: CLI --cache-only requires --out
        r = subprocess.run(
            [sys.executable, "run_rank.py", "--cache-only", "--comments-file", str(com_f)],
            capture_output=True,
            text=True,
        )
        assert r.returncode != 0
        assert "--out" in r.stderr


if __name__ == "__main__":
    test_refuses_without_live()
    print("PASS: test_refuses_without_live")
    test_refuses_without_author_header()
    print("PASS: test_refuses_without_author_header")
    test_aborts_over_30_commenters_before_any_call()
    print("PASS: test_aborts_over_30_commenters_before_any_call")
    test_output_rows_excluded_author_and_cache_rerun()
    print("PASS: test_output_rows_excluded_author_and_cache_rerun")
    test_llm_client_never_leaks_api_key_in_error_or_stdout()
    print("PASS: test_llm_client_never_leaks_api_key_in_error_or_stdout")
    test_429_stops_cleanly_with_exit_code_2_and_resumes()
    print("PASS: test_429_stops_cleanly_with_exit_code_2_and_resumes")
    test_llm_client_429_propagates_to_exit_code_2()
    print("PASS: test_llm_client_429_propagates_to_exit_code_2")
    test_cli_requires_comments_file()
    print("PASS: test_cli_requires_comments_file")
    test_labelled_first_ordering_cache_and_429_resume()
    print("PASS: test_labelled_first_ordering_cache_and_429_resume")
    test_cache_only_mode_keys_partial_hits_and_guards()
    print("PASS: test_cache_only_mode_keys_partial_hits_and_guards")
