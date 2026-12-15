"""Offline synthetic tests for check_ranked.py."""

import json
import tempfile
from pathlib import Path

from check_ranked import summarize_ranked


def test_summarize_ranked_with_partial_labels() -> None:
    ranked_rows = [
        {"profile_url": "https://example.invalid/u1", "excluded": False, "score": 8, "error": None},
        {"profile_url": "https://example.invalid/u2", "excluded": False, "score": None, "error": None},
        {"profile_url": "https://example.invalid/u3", "excluded": False, "score": None, "error": "rate_limit"},
        {"profile_url": "https://example.invalid/author", "excluded": True, "score": None, "error": None},
    ]
    labels_key = {
        "L01": "https://example.invalid/u1",
        "L02": "https://example.invalid/u2",
        "L03": "https://example.invalid/u3",
        "L04": "https://example.invalid/u4_missing",
    }

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        rf = tmp / "ranked.json"
        kf = tmp / "labels_key.json"
        rf.write_text(json.dumps(ranked_rows), encoding="utf-8")
        kf.write_text(json.dumps(labels_key), encoding="utf-8")

        s = summarize_ranked(str(rf), str(kf))
        assert s["rows"] == 4
        assert s["excluded"] == 1
        assert s["errors"] == 1
        assert s["null_scores"] == 2
        assert s["total_unranked"] == 1
        assert s["labelled_ranked"] == 2  # u1, u2
        assert s["labelled_unranked"] == 2  # u3 (error), u4 (missing)
        assert s["score_histogram"]["8"] == 1
        assert s["score_histogram"]["null"] == 2


if __name__ == "__main__":
    test_summarize_ranked_with_partial_labels()
    print("PASS: test_summarize_ranked_with_partial_labels")
