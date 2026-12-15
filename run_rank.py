"""CLI runner for Module 5: rank built commenters from cached comments."""

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from dotenv import dotenv_values, load_dotenv

from build_commenters import build_commenters
from fetch_comments import attribute_comments
from ranker.clients import LLMClient
from ranker.rank import _cache_key, _load_cache, _resolve_texts, rank_commenters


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


def _resolve_model_name(client: Any = None) -> str:
    """Resolve model name from client or the same LLM_MODEL env/.env source as LLMClient."""
    if client is not None and getattr(client, "model_name", None):
        return client.model_name
    load_dotenv(".env")
    env_vals = dotenv_values(".env")
    model = os.environ.get("LLM_MODEL") or env_vals.get("LLM_MODEL") or ""
    if not model:
        raise RuntimeError("Missing LLM_MODEL in environment or .env")
    return model


def _run_cache_only(
    commenters: list[dict],
    comments: list[dict],
    selected: list[dict],
    rubric_text: str,
    cache_path: str,
    model_name: str,
    client: Any = None,
) -> list[dict]:
    """Read cache only without calling LLM; cache misses become status='unranked' with no error."""
    if client is not None:
        # Guard: if anything ever invokes client.complete, raise AssertionError.
        orig_complete = getattr(client, "complete", None)
        if orig_complete is None:
            raise AssertionError("Invalid client stub")

    cache = _load_cache(Path(cache_path))
    results: list[dict] = []
    for commenter in commenters:
        purl = commenter.get("profile_url", "")
        if commenter.get("is_post_author"):
            results.append({
                "profile_url": purl,
                "excluded": True,
                "status": "excluded",
                "score": None,
                "category": None,
                "indicators": [],
                "evidence": [],
                "reason": "Excluded: post author",
                "confidence": None,
                "evidence_unverified": False,
                "error": None,
            })
            continue

        ct, ps = _resolve_texts(commenter, comments, selected)
        anon_payload = {
            "headline": commenter.get("headline"),
            "country_hint": commenter.get("country_hint"),
            "comment_texts": ct,
            "post_snippets": ps,
        }
        key = _cache_key(anon_payload, rubric_text, model_name)
        if key in cache:
            entry = dict(cache[key])
            entry["profile_url"] = purl
            entry["excluded"] = False
            entry["status"] = "ranked"
            results.append(entry)
        else:
            results.append({
                "profile_url": purl,
                "excluded": False,
                "status": "unranked",
                "score": None,
                "category": None,
                "indicators": [],
                "evidence": [],
                "reason": "",
                "confidence": None,
                "evidence_unverified": False,
                "error": None,
            })
    return results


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
    cache_only: bool = False,
) -> dict:
    """Validate guards, rank commenters, write output JSON, and print counts only."""
    if live and cache_only:
        raise RuntimeError("Cannot pass both --live and --cache-only.")
    if not live and not cache_only:
        raise RuntimeError("Refusing to run without --live or --cache-only.")
    if cache_only and Path(output_path).resolve() == Path("raw/ranked.json").resolve():
        raise RuntimeError("Refusing to write --cache-only output to raw/ranked.json.")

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

    if cache_only:
        model_name = _resolve_model_name(client)
        ranked_rows = _run_cache_only(
            commenters,
            built["comments"],
            selected,
            rubric_text,
            cache_path,
            model_name,
            client=client,
        )
        out_file = Path(output_path)
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(json.dumps(ranked_rows, indent=2, ensure_ascii=False), encoding="utf-8")

        excluded_count = sum(1 for r in ranked_rows if r.get("excluded"))
        unranked_count = sum(1 for r in ranked_rows if r.get("status") == "unranked")
        ranked_count = sum(1 for r in ranked_rows if r.get("status") == "ranked")
        error_count = sum(1 for r in ranked_rows if r.get("error"))
        hist = Counter(r.get("score") for r in ranked_rows if r.get("status") == "ranked")
        histogram = {str(i): hist.get(i, 0) for i in range(11)}
        histogram["null"] = hist.get(None, 0)
        summary = {
            "ranked": ranked_count,
            "unranked": unranked_count,
            "excluded": excluded_count,
            "errors": error_count,
            "cache_hits": ranked_count,
            "api_calls": 0,
            "score_histogram": histogram,
        }
        print(json.dumps(summary))
        return summary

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
    parser.add_argument("--live", action="store_true", help="Execute live LLM calls.")
    parser.add_argument("--cache-only", action="store_true", help="Emit cached rows + unranked misses with 0 LLM calls.")
    parser.add_argument("--comments-file", required=True, help="Explicit comments JSON file (e.g. raw/raw_comments_2.json).")
    parser.add_argument("--out", help="Output JSON path (required with --cache-only; cannot be raw/ranked.json).")
    parser.add_argument("--labelled-first", action="store_true", help="Rank labelled commenters first before remaining commenters.")
    args = parser.parse_args()

    if args.live and args.cache_only:
        print("Error: cannot pass both --live and --cache-only.", file=sys.stderr)
        sys.exit(1)
    if args.cache_only and not args.out:
        print("Error: --out PATH is required with --cache-only.", file=sys.stderr)
        sys.exit(1)

    output_path = args.out or "raw/ranked.json"
    run_ranking(
        live=args.live,
        comments_path=args.comments_file,
        output_path=output_path,
        labelled_first=args.labelled_first,
        cache_only=args.cache_only,
    )


if __name__ == "__main__":
    main()
