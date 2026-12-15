"""CLI runner for Module 5: rank built commenters from cached comments."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from build_commenters import build_commenters
from fetch_comments import attribute_comments
from ranker.clients import LLMClient
from ranker.rank import rank_commenters


class _CountingClient:
    """Wrap an LLM client to count live API calls made during a run."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.model_name = getattr(inner, "model_name", "unknown")
        self.is_live = getattr(inner, "is_live", True)
        self.calls = 0

    def complete(self, prompt: str) -> str:
        self.calls += 1
        return self._inner.complete(prompt)


def run_ranking(
    live: bool = False,
    comments_path: str = "raw/raw_comments_1.json",
    selected_path: str = "raw/selected_posts.json",
    rubric_path: str = "ranker/rubric.md",
    cache_path: str = "raw/rank_cache.json",
    output_path: str = "raw/ranked.json",
    client: Any = None,
    delay_seconds: float | None = None,
    labelled_first: bool = False,
    labels_key_path: str = "raw/labels_key.json",
) -> dict:
    """Validate guards, rank commenters, write raw/ranked.json, and print counts only."""
    if not live:
        raise RuntimeError("Refusing to run without --live.")

    rubric_text = Path(rubric_path).read_text(encoding="utf-8")
    first_line = rubric_text.splitlines()[0] if rubric_text.splitlines() else ""
    if not first_line.startswith("# AUTHOR: "):
        raise RuntimeError("Refusing to run: first line of rubric must start with '# AUTHOR: '.")

    raw_rows = json.loads(Path(comments_path).read_text(encoding="utf-8"))
    selected = json.loads(Path(selected_path).read_text(encoding="utf-8"))
    attributed, _ = attribute_comments(raw_rows, selected)
    built = build_commenters(attributed, selected)

    commenters = built["commenters"]
    if len(commenters) > 30:
        raise RuntimeError(f"Aborting before API calls: {len(commenters)} commenters exceeds cap of 30.")

    ordered_commenters = commenters
    if labelled_first:
        key_file = Path(labels_key_path)
        if not key_file.exists():
            print(f"Error: labels key file not found: {labels_key_path}", file=sys.stderr)
            sys.exit(1)
        label_urls = set(json.loads(key_file.read_text(encoding="utf-8")).values())
        ordered_commenters = (
            [c for c in commenters if c["profile_url"] in label_urls]
            + [c for c in commenters if c["profile_url"] not in label_urls]
        )

    active_client = _CountingClient(client if client is not None else LLMClient())
    ranked_rows = rank_commenters(
        ordered_commenters,
        active_client,
        rubric_path=rubric_path,
        cache_path=cache_path,
        comments=built["comments"],
        posts=selected,
        live=True,
        delay_seconds=delay_seconds,
    )

    rate_limited = any(r.get("rate_limited") for r in ranked_rows)
    if rate_limited:
        done_count = sum(1 for r in ranked_rows if not r.get("rate_limited"))
        remaining_count = len(commenters) - done_count
        print(json.dumps({"rate_limited": True, "done": done_count, "remaining": remaining_count}))
        sys.exit(2)

    if labelled_first:
        by_url = {r["profile_url"]: r for r in ranked_rows}
        ranked_rows = [by_url[c["profile_url"]] for c in commenters if c["profile_url"] in by_url]

    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(ranked_rows, indent=2, ensure_ascii=False), encoding="utf-8")

    excluded_count = sum(1 for r in ranked_rows if r.get("excluded"))
    error_count = sum(1 for r in ranked_rows if r.get("error"))
    unverified_count = sum(1 for r in ranked_rows if r.get("evidence_unverified"))
    ranked_count = len(ranked_rows) - excluded_count
    api_calls = active_client.calls
    cache_hits = max(0, ranked_count - api_calls) if api_calls <= ranked_count else 0

    hist = Counter(r.get("score") for r in ranked_rows if not r.get("excluded"))
    histogram = {str(i): hist.get(i, 0) for i in range(11)}
    histogram["null"] = hist.get(None, 0)

    conf_hist = Counter(r.get("confidence") for r in ranked_rows if not r.get("excluded"))
    confidence_counts = {
        "low": conf_hist.get("low", 0),
        "medium": conf_hist.get("medium", 0),
        "high": conf_hist.get("high", 0),
    }

    summary = {
        "ranked": ranked_count,
        "excluded": excluded_count,
        "errors": error_count,
        "evidence_unverified": unverified_count,
        "null_scores": hist.get(None, 0),
        "confidence_counts": confidence_counts,
        "cache_hits": cache_hits,
        "api_calls": api_calls,
        "score_histogram": histogram,
    }
    print(json.dumps(summary))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Rank commenters using LLMClient and rubric.md.")
    parser.add_argument("--live", action="store_true", help="Required to execute ranking.")
    parser.add_argument("--comments-file", required=True, help="Explicit comments JSON file (e.g. raw/raw_comments_2.json).")
    parser.add_argument("--labelled-first", action="store_true", help="Rank labelled commenters first before remaining commenters.")
    args = parser.parse_args()
    run_ranking(live=args.live, comments_path=args.comments_file, labelled_first=args.labelled_first)


if __name__ == "__main__":
    main()
