"""Chaining CLI for EduRadar: fetch -> clean -> comments -> commenters -> rank -> export."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from build_commenters import build_commenters
from clean import clean_posts
from export import export_results
from fetch_comments import ACTOR_SCHEMA_VERIFIED, attribute_comments, fetch_comments
from fetch_posts import fetch_posts
from ranker.clients import LLMClient
from ranker.rank import rank_commenters

STAGES = ("fetch", "clean", "comments", "commenters", "rank", "export")


def _check_apify_guard() -> None:
    if not ACTOR_SCHEMA_VERIFIED:
        raise RuntimeError(
            "Live mode blocked: comments actor schema and $0.50 cap are unverified (ACTOR_SCHEMA_VERIFIED=False)."
        )


def _check_rank_live_guards(rubric_path: str) -> None:
    rubric_text = Path(rubric_path).read_text(encoding="utf-8")
    first_line = rubric_text.splitlines()[0] if rubric_text.splitlines() else ""
    if not first_line.startswith("# AUTHOR: "):
        raise RuntimeError("Live mode blocked: first line of rubric must start with '# AUTHOR: '.")


def run_pipeline(
    phrase: str = "K12 B2B Sales",
    live: bool = False,
    from_cache: str = "raw",
    comments_file: str | None = None,
    posts_file: str | None = None,
    selected_file: str | None = None,
    rubric_path: str = "ranker/rubric.md",
    cache_path: str | None = None,
    out_dir: str = "out",
    stage: str | None = None,
    llm_client: Any = None,
    delay_seconds: float | None = None,
    labelled_first: bool = False,
    labels_key_path: str | None = None,
) -> dict:
    """Execute one stage or the full EduRadar pipeline; print counts only."""
    cache_dir = Path(from_cache)
    resolved_cache_path = cache_path if cache_path is not None else str(cache_dir / "rank_cache.json")
    selected_path = Path(selected_file) if selected_file else (cache_dir / "selected_posts.json")
    stages_to_run = (stage,) if stage else STAGES

    if live:
        try:
            if any(s in stages_to_run for s in ("fetch", "comments")):
                _check_apify_guard()
            if "rank" in stages_to_run:
                _check_rank_live_guards(rubric_path)
        except RuntimeError as exc:
            print(str(exc), file=sys.stderr)
            sys.exit(1)

    if not live and any(s in stages_to_run for s in ("comments", "commenters", "rank", "export")):
        if not comments_file:
            print("Error: --comments-file PATH is required in cache mode.", file=sys.stderr)
            sys.exit(1)

    raw_posts: list[dict] = []
    posts: list[dict] = []
    raw_comments: list[dict] = []
    built: dict = {"commenters": [], "comments": [], "unresolved": []}
    rankings: list[dict] = []

    if "fetch" in stages_to_run:
        if posts_file and not live:
            raw_posts = json.loads(Path(posts_file).read_text(encoding="utf-8"))
        else:
            raw_posts = fetch_posts(phrase, live=live, cache_dir=str(cache_dir))
        print(json.dumps({"stage": "fetch", "raw_posts": len(raw_posts)}))

    if "clean" in stages_to_run:
        if not raw_posts:
            src = Path(posts_file) if posts_file else (cache_dir / "posts_20261213_run1.json")
            raw_posts = json.loads(src.read_text(encoding="utf-8"))
        allow_ids = None
        if selected_path.exists():
            sel_data = json.loads(selected_path.read_text(encoding="utf-8"))
            allow_ids = {str(p.get("post_id") or p.get("id")) for p in sel_data}
        posts = clean_posts(raw_posts, allow_ids=allow_ids)
        print(json.dumps({"stage": "clean", "selected_posts": len(posts)}))

    if any(s in stages_to_run for s in ("comments", "commenters", "rank", "export")) and not posts:
        if selected_path.exists():
            posts = json.loads(selected_path.read_text(encoding="utf-8"))

    if "comments" in stages_to_run:
        post_urls = [p.get("post_url") or p.get("url") or "" for p in posts]
        if live:
            raw_comments = fetch_comments(post_urls, live=True, cache_dir=str(cache_dir), selected_posts=posts)
        else:
            # Explicit --comments-file only; never pick newest file implicitly in CLI.
            raw_comments = json.loads(Path(comments_file).read_text(encoding="utf-8"))
        attributed, unattributed = attribute_comments(raw_comments, posts)
        print(json.dumps({
            "stage": "comments",
            "raw_comments": len(raw_comments),
            "attributed": len(attributed),
            "unattributed": len(unattributed),
        }))

    if any(s in stages_to_run for s in ("commenters", "rank", "export")):
        if not raw_comments and comments_file:
            raw_comments = json.loads(Path(comments_file).read_text(encoding="utf-8"))
        attributed, _ = attribute_comments(raw_comments, posts)
        built = build_commenters(attributed, posts)
        if "commenters" in stages_to_run:
            print(json.dumps({
                "stage": "commenters",
                "commenters": len(built["commenters"]),
                "comments": len(built["comments"]),
                "unresolved": len(built["unresolved"]),
            }))

    if "rank" in stages_to_run:
        commenters = built["commenters"]
        if len(commenters) > 30:
            print(f"Aborting: {len(commenters)} commenters exceeds 30-commenter cap.", file=sys.stderr)
            sys.exit(1)

        ordered_commenters = commenters
        if labelled_first:
            key_file = Path(labels_key_path) if labels_key_path else (cache_dir / "labels_key.json")
            if not key_file.exists():
                print(f"Error: labels key file not found: {key_file}", file=sys.stderr)
                sys.exit(1)
            label_urls = set(json.loads(key_file.read_text(encoding="utf-8")).values())
            ordered_commenters = (
                [c for c in commenters if c["profile_url"] in label_urls]
                + [c for c in commenters if c["profile_url"] not in label_urls]
            )

        if llm_client is not None:
            client = llm_client
        elif live:
            client = LLMClient()
        else:
            # Offline cache-only mode: use a cache-only client stub (no network).
            class _CacheOnlyClient:
                model_name = "offline-cache"
                is_live = False

                def complete(self, _prompt: str) -> str:
                    raise RuntimeError("Network/LLM call attempted in offline cache mode.")

            client = _CacheOnlyClient()

        rankings = rank_commenters(
            ordered_commenters,
            client,
            rubric_path=rubric_path,
            cache_path=resolved_cache_path,
            comments=built["comments"],
            posts=posts,
            live=live,
            delay_seconds=delay_seconds,
        )
        if any(r.get("rate_limited") for r in rankings):
            done = sum(1 for r in rankings if not r.get("rate_limited"))
            print(json.dumps({"stage": "rank", "rate_limited": True, "done": done, "remaining": len(commenters) - done}))
            sys.exit(2)

        if labelled_first:
            by_url = {r["profile_url"]: r for r in rankings}
            rankings = [by_url[c["profile_url"]] for c in commenters if c["profile_url"] in by_url]

        ranked_file = cache_dir / "ranked.json"
        ranked_file.parent.mkdir(parents=True, exist_ok=True)
        ranked_file.write_text(json.dumps(rankings, indent=2, ensure_ascii=False), encoding="utf-8")

        print(json.dumps({
            "stage": "rank",
            "ranked": sum(1 for r in rankings if not r.get("excluded")),
            "excluded": sum(1 for r in rankings if r.get("excluded")),
            "errors": sum(1 for r in rankings if r.get("error")),
        }))

    if "export" in stages_to_run:
        if not rankings:
            ranked_file = cache_dir / "ranked.json"
            if ranked_file.exists():
                rankings = json.loads(ranked_file.read_text(encoding="utf-8"))
        export_results(posts, built["commenters"], rankings, out_dir=out_dir, comments=built["comments"])

    return {
        "posts": len(posts),
        "commenters": len(built["commenters"]),
        "rankings": len(rankings),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="EduRadar pipeline CLI.")
    parser.add_argument("--phrase", default="K12 B2B Sales", help="Search phrase.")
    parser.add_argument("--live", action="store_true", help="Enable live network/API calls.")
    parser.add_argument("--from-cache", default="raw", help="Cache directory (default: raw).")
    parser.add_argument("--comments-file", help="Explicit comments JSON file (required in cache mode).")
    parser.add_argument("--out", default="out", help="Output directory (default: out).")
    parser.add_argument("--stage", choices=STAGES, help="Run a single pipeline stage.")
    parser.add_argument("--labelled-first", action="store_true", help="Rank labelled commenters first.")
    args = parser.parse_args()

    run_pipeline(
        phrase=args.phrase,
        live=args.live,
        from_cache=args.from_cache,
        comments_file=args.comments_file,
        out_dir=args.out,
        stage=args.stage,
        labelled_first=args.labelled_first,
    )


if __name__ == "__main__":
    main()
