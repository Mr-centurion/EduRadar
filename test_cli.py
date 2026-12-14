"""Offline tests for cli.py using synthetic fixtures and patched network layer."""

import json
import tempfile
import urllib.request
from pathlib import Path

from cli import run_pipeline


class MockClient:
    is_live = False
    model_name = "mock-cli"

    def __init__(self, fail_on_call: int | None = None) -> None:
        self.calls = 0
        self.fail_on_call = fail_on_call

    def complete(self, _prompt: str) -> str:
        self.calls += 1
        if self.fail_on_call is not None and self.calls == self.fail_on_call:
            raise RuntimeError("LLM API call failed (ClientError, code=429, status=RESOURCE_EXHAUSTED)")
        return json.dumps({
            "score": 7,
            "category": "education_consultant",
            "indicators": ["Consultant"],
            "evidence": [],
            "reason": "Mock evaluation.",
            "confidence": "medium",
        })


def _make_synthetic_fixtures(tmp: Path) -> tuple[Path, Path, Path, Path]:
    posts = [
        {
            "id": "p1",
            "linkedinUrl": "https://www.linkedin.com/posts/author1_activity-p1",
            "content": "Selling K12 software to school districts",
            "author": {"name": "Author One", "linkedinUrl": "https://www.linkedin.com/in/author1"},
            "postedAt": {"timestamp": 1000, "date": "2026-12-10T00:00:00Z"},
            "engagement": {"comments": 2},
        }
    ]
    selected = [
        {
            "post_id": "p1",
            "post_url": "https://www.linkedin.com/posts/author1_activity-p1",
            "author_name": "Author One",
            "author_profile_url": "https://www.linkedin.com/in/author1",
            "posted_at": "2026-12-10T00:00:00Z",
            "snippet": "Selling K12 software to school districts",
            "displayed_comment_count": 2,
        }
    ]
    comments = [
        {
            "id": "c1",
            "postId": "p1",
            "commentary": "Great K12 discussion",
            "createdAt": "2026-12-10T01:00:00Z",
            "actor": {"name": "Commenter One", "linkedinUrl": "https://in.linkedin.com/in/c1", "headline": "K12 Consultant"},
        },
        {
            "id": "c2",
            "postId": "p1",
            "commentary": "Interested",
            "createdAt": "2026-12-10T02:00:00Z",
            "actor": {"name": "Commenter Two", "linkedinUrl": "https://www.linkedin.com/in/c2", "headline": "Teacher"},
        },
    ]
    posts_f = tmp / "posts_syn.json"
    sel_f = tmp / "selected_posts.json"
    com_f = tmp / "comments_syn.json"
    rub_f = tmp / "rubric.md"
    posts_f.write_text(json.dumps(posts), encoding="utf-8")
    sel_f.write_text(json.dumps(selected), encoding="utf-8")
    com_f.write_text(json.dumps(comments), encoding="utf-8")
    rub_f.write_text("# AUTHOR: Test\nRubric body\n", encoding="utf-8")
    return posts_f, sel_f, com_f, rub_f


def test_full_pipeline_offline_with_network_blocked() -> None:
    orig_urlopen = urllib.request.urlopen

    def forbid_network(*_args, **_kwargs):
        raise AssertionError("Network call attempted in offline mode")

    urllib.request.urlopen = forbid_network
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            posts_f, sel_f, com_f, rub_f = _make_synthetic_fixtures(tmp)
            out_dir = tmp / "out"
            cache_file = tmp / "rank_cache.json"
            client = MockClient()

            res = run_pipeline(
                phrase="K12 B2B Sales",
                live=False,
                from_cache=str(tmp),
                comments_file=str(com_f),
                posts_file=str(posts_f),
                selected_file=str(sel_f),
                rubric_path=str(rub_f),
                cache_path=str(cache_file),
                out_dir=str(out_dir),
                llm_client=client,
                delay_seconds=0,
            )
            assert res == {"posts": 1, "commenters": 2, "rankings": 2}
            assert (out_dir / "eduradar_results.csv").exists()
            assert (out_dir / "eduradar_results.json").exists()
            assert client.calls == 2
    finally:
        urllib.request.urlopen = orig_urlopen


def test_comments_file_required_in_cache_mode() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        try:
            run_pipeline(live=False, from_cache=tmpdir, comments_file=None, stage="comments")
            raise AssertionError("Expected SystemExit(1) when --comments-file is omitted")
        except SystemExit as exc:
            assert exc.code == 1


def test_live_mode_blocked_when_actor_schema_unverified() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        try:
            run_pipeline(live=True, from_cache=tmpdir)
            raise AssertionError("Expected SystemExit(1) when live=True with unverified actor schema")
        except SystemExit as exc:
            assert exc.code == 1


def test_429_exit_code_2_propagates_and_rerun_resumes() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        posts_f, sel_f, com_f, rub_f = _make_synthetic_fixtures(tmp)
        cache_file = tmp / "rank_cache.json"
        out_dir = tmp / "out"

        c1 = MockClient(fail_on_call=2)
        try:
            run_pipeline(
                live=False,
                from_cache=str(tmp),
                comments_file=str(com_f),
                posts_file=str(posts_f),
                selected_file=str(sel_f),
                rubric_path=str(rub_f),
                cache_path=str(cache_file),
                out_dir=str(out_dir),
                llm_client=c1,
                delay_seconds=0,
            )
            raise AssertionError("Expected SystemExit(2)")
        except SystemExit as exc:
            assert exc.code == 2

        # Rerun resumes from cache: only 1 remaining commenter calls the client.
        c2 = MockClient()
        res = run_pipeline(
            live=False,
            from_cache=str(tmp),
            comments_file=str(com_f),
            posts_file=str(posts_f),
            selected_file=str(sel_f),
            rubric_path=str(rub_f),
            cache_path=str(cache_file),
            out_dir=str(out_dir),
            llm_client=c2,
            delay_seconds=0,
        )
        assert c2.calls == 1
        assert res["rankings"] == 2


if __name__ == "__main__":
    test_full_pipeline_offline_with_network_blocked()
    print("PASS: test_full_pipeline_offline_with_network_blocked")
    test_comments_file_required_in_cache_mode()
    print("PASS: test_comments_file_required_in_cache_mode")
    test_live_mode_blocked_when_actor_schema_unverified()
    print("PASS: test_live_mode_blocked_when_actor_schema_unverified")
    test_429_exit_code_2_propagates_and_rerun_resumes()
    print("PASS: test_429_exit_code_2_propagates_and_rerun_resumes")
