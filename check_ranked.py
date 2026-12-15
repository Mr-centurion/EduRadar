"""Print counts-only summary and partial-data status for a ranked.json file."""

import argparse
import json
from collections import Counter
from pathlib import Path


def summarize_ranked(
    ranked_path: str = "raw/ranked.json",
    labels_key_path: str | None = None,
) -> dict:
    """Compute counts-only summary for ranked.json (no names, URLs, or text)."""
    rows = json.loads(Path(ranked_path).read_text(encoding="utf-8"))
    excluded = sum(1 for r in rows if r.get("excluded"))
    errors = sum(1 for r in rows if r.get("error"))
    non_excluded = [r for r in rows if not r.get("excluded")]
    null_scores = sum(1 for r in non_excluded if r.get("score") is None)
    unranked_total = sum(
        1 for r in non_excluded
        if r.get("status") == "unranked" or (r.get("score") is None and r.get("error"))
    )

    hist = Counter(r.get("score") for r in non_excluded if r.get("status") != "unranked")
    score_histogram = {str(i): hist.get(i, 0) for i in range(11)}
    score_histogram["null"] = hist.get(None, 0)

    summary = {
        "rows": len(rows),
        "excluded": excluded,
        "errors": errors,
        "null_scores": null_scores,
        "total_unranked": unranked_total,
        "score_histogram": score_histogram,
    }

    if labels_key_path:
        key_map = json.loads(Path(labels_key_path).read_text(encoding="utf-8"))
        by_url = {r.get("profile_url", ""): r for r in rows}
        labelled_ranked = 0
        labelled_unranked = 0
        for url in key_map.values():
            r = by_url.get(url)
            if r is not None and r.get("status") != "unranked" and not r.get("error"):
                labelled_ranked += 1
            else:
                labelled_unranked += 1
        summary["labelled_ranked"] = labelled_ranked
        summary["labelled_unranked"] = labelled_unranked

    print(json.dumps(summary))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize ranked.json counts.")
    parser.add_argument("--ranked", default="raw/ranked.json", help="Path to ranked.json.")
    parser.add_argument("--labels-key", help="Optional path to labels_key.json.")
    args = parser.parse_args()
    summarize_ranked(ranked_path=args.ranked, labels_key_path=args.labels_key)


if __name__ == "__main__":
    main()
