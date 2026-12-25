"""Offline tests for the Streamlit demo data layer (no browser or streamlit required)."""

from demo_data import (
    filter_and_sort_rows,
    format_excluded_table_rows,
    format_ranked_table_rows,
    load_fixture_data,
    rows_to_csv_bytes,
    rows_to_json_bytes,
)


def test_counts_and_excluded_rows() -> None:
    data = load_fixture_data()
    counts = data["counts"]
    assert counts["total"] == 12
    assert counts["excluded"] == 1
    assert counts["scored"] + counts["unscored"] == 11
    assert counts["unscored"] >= 1

    excluded = format_excluded_table_rows(data["excluded_rows"])
    assert len(excluded) == 1
    assert excluded[0]["Reason"] == "Excluded: post author"


def test_sort_order_and_unscored_display() -> None:
    data = load_fixture_data()
    ordered = filter_and_sort_rows(data["main_rows"], show_unscored=True)
    # Sort order: score desc (unscored last), confidence desc, commenter_name asc.
    scored_only = [r for r in ordered if r.get("score") is not None]
    assert scored_only[0]["score"] == 9
    # Two score-8 rows: high confidence before medium confidence.
    score_8 = [r for r in scored_only if r["score"] == 8]
    assert [r["confidence"] for r in score_8] == ["high", "medium"]

    table = format_ranked_table_rows(ordered)
    assert len(table) == 11
    unscored_rows = [r for r in table if r["Score"] == "insufficient evidence"]
    assert len(unscored_rows) == data["counts"]["unscored"]
    assert all(r["Rank"] == "-" for r in unscored_rows)
    scored_ranks = [r["Rank"] for r in table if r["Score"] != "insufficient evidence"]
    assert scored_ranks == list(range(1, len(scored_ranks) + 1))


def test_filters_and_downloads() -> None:
    data = load_fixture_data()
    no_unscored = filter_and_sort_rows(data["main_rows"], show_unscored=False)
    assert all(r.get("score") is not None for r in no_unscored)

    high_only = filter_and_sort_rows(data["main_rows"], confidence="high", min_score=8)
    assert all(r["confidence"] == "high" and r["score"] >= 8 for r in high_only)

    table = format_ranked_table_rows(high_only)
    csv_bytes = rows_to_csv_bytes(table)
    json_bytes = rows_to_json_bytes(high_only)
    assert b"Rank,Score,Confidence" in csv_bytes
    assert b"school_leader" in json_bytes


if __name__ == "__main__":
    test_counts_and_excluded_rows()
    print("PASS: test_counts_and_excluded_rows")
    test_sort_order_and_unscored_display()
    print("PASS: test_sort_order_and_unscored_display")
    test_filters_and_downloads()
    print("PASS: test_filters_and_downloads")
