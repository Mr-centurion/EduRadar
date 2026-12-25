"""Data loading, sorting, and filtering helpers for the EduRadar Streamlit demo app."""

import csv
import io
import json
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent / "tests" / "fixtures" / "ranked_sample.json"
CONFIDENCE_RANK = {"high": 3, "medium": 2, "low": 1}


def load_fixture_data(path: Path | str = FIXTURE_PATH) -> dict[str, Any]:
    """Load the synthetic fixture JSON and split main vs excluded rows."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = raw.get("rows") or []
    main_rows = [r for r in rows if not r.get("is_post_author")]
    excluded_rows = [r for r in rows if r.get("is_post_author")]
    scored_count = sum(1 for r in main_rows if r.get("score") is not None)
    unscored_count = len(main_rows) - scored_count
    return {
        "posts": raw.get("posts") or [],
        "rows": rows,
        "main_rows": main_rows,
        "excluded_rows": excluded_rows,
        "counts": {
            "total": len(rows),
            "scored": scored_count,
            "unscored": unscored_count,
            "excluded": len(excluded_rows),
        },
    }


def sort_key(row: dict[str, Any]) -> tuple[float, int, str]:
    """Match make_viewer.py sort order: score desc, confidence desc, commenter_name asc."""
    score = row.get("score")
    score_val = -1.0 if score is None else float(score)
    conf_val = CONFIDENCE_RANK.get(str(row.get("confidence") or "").lower(), 0)
    name_val = str(row.get("commenter_name") or "")
    return (-score_val, -conf_val, name_val)


def filter_and_sort_rows(
    main_rows: list[dict[str, Any]],
    *,
    category: str = "All",
    confidence: str = "All",
    source_post: str = "All",
    min_score: int | None = None,
    show_unscored: bool = True,
) -> list[dict[str, Any]]:
    """Filter non-excluded rows and sort them with sort_key."""
    filtered: list[dict[str, Any]] = []
    for row in main_rows:
        score = row.get("score")
        is_unscored = score is None
        if is_unscored and not show_unscored:
            continue
        if not is_unscored and min_score is not None and float(score) < min_score:
            continue
        if is_unscored and min_score is not None and min_score > 0:
            continue
        if category != "All" and (row.get("category") or "") != category:
            continue
        if confidence != "All" and (row.get("confidence") or "") != confidence:
            continue
        if source_post != "All" and (row.get("post_url") or "") != source_post:
            continue
        filtered.append(row)
    return sorted(filtered, key=sort_key)


def format_ranked_table_rows(sorted_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Format ranked rows with Rank ('-' when unscored) and 'insufficient evidence'."""
    formatted: list[dict[str, Any]] = []
    rank_num = 0
    for row in sorted_rows:
        score = row.get("score")
        if score is None:
            rank_display: str | int = "-"
            score_display: str | int | float = "insufficient evidence"
        else:
            rank_num += 1
            rank_display = rank_num
            score_display = score
        formatted.append({
            "Rank": rank_display,
            "Score": score_display,
            "Confidence": str(row.get("confidence") or ""),
            "Category": str(row.get("category") or ""),
            "Explanation": str(row.get("reason") or ""),
            "Source post": str(row.get("post_url") or ""),
            "Evidence quote": str(row.get("indicators") or ""),
        })
    return formatted


def format_excluded_table_rows(excluded_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Format excluded post-author rows for display."""
    return [
        {
            "Commenter": str(row.get("commenter_name") or ""),
            "Headline": str(row.get("headline") or ""),
            "Source post": str(row.get("post_url") or ""),
            "Reason": str(row.get("reason") or "Excluded: post author"),
        }
        for row in excluded_rows
    ]


def rows_to_csv_bytes(table_rows: list[dict[str, Any]]) -> bytes:
    """Serialize shown table rows to UTF-8 BOM CSV."""
    if not table_rows:
        return b""
    buf = io.StringIO()
    fieldnames = list(table_rows[0].keys())
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for row in table_rows:
        safe = {}
        for k, v in row.items():
            s = str(v)
            if s.startswith(("=", "+", "-", "@")) and not (k == "Rank" and s == "-"):
                s = "'" + s
            safe[k] = s
        writer.writerow(safe)
    return buf.getvalue().encode("utf-8-sig")


def rows_to_json_bytes(raw_rows: list[dict[str, Any]]) -> bytes:
    """Serialize shown rows to pretty JSON bytes."""
    return json.dumps(raw_rows, indent=2, ensure_ascii=False).encode("utf-8")
