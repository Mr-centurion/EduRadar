"""Offline synthetic unit tests for agreement.py (no real files)."""

import csv
import json
import math
import tempfile
from pathlib import Path

from agreement import compute_agreement, spearman_correlation


def _write_fixture(
    tmp: Path,
    sheet_rows: list[dict],
    key_map: dict[str, str],
    ranked_rows: list[dict],
) -> tuple[str, str, str, str]:
    sheet_f = tmp / "sheet.csv"
    key_f = tmp / "key.json"
    ranked_f = tmp / "ranked.json"
    report_f = tmp / "report.txt"
    with sheet_f.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["label_id", "your_score", "your_category"])
        writer.writeheader()
        writer.writerows(sheet_rows)
    key_f.write_text(json.dumps(key_map), encoding="utf-8")
    ranked_f.write_text(json.dumps(ranked_rows), encoding="utf-8")
    return str(sheet_f), str(key_f), str(ranked_f), str(report_f)


def test_spearman_with_tie_within2_top5_and_false_high() -> None:
    # 6 paired rows with one tie in human scores: [10, 8, 8, 6, 3, 2]
    # Model scores:                              [ 9, 8, 7, 2, 8, 4]
    # Human ranks: [6.0, 4.5, 4.5, 3.0, 2.0, 1.0]
    # Model ranks: [6.0, 4.5, 3.0, 1.0, 4.5, 2.0]
    rho = spearman_correlation([10, 8, 8, 6, 3, 2], [9, 8, 7, 2, 8, 4])
    assert rho is not None
    assert math.isclose(rho, 41 / 68, rel_tol=1e-6)

    sheet_rows = [
        {"label_id": "L01", "your_score": "10", "your_category": "school_leader"},
        {"label_id": "L02", "your_score": "8", "your_category": "school_leader"},
        {"label_id": "L03", "your_score": "8", "your_category": "education_consultant"},
        {"label_id": "L04", "your_score": "6", "your_category": "education_sector_professional"},
        {"label_id": "L05", "your_score": "3", "your_category": "job_seeker"},
        {"label_id": "L06", "your_score": "2", "your_category": "job_seeker"},
    ]
    key_map = {f"L0{i}": f"https://www.linkedin.com/in/u{i}" for i in range(1, 7)}
    ranked_rows = [
        {"profile_url": "https://www.linkedin.com/in/u1", "score": 9, "category": "school_leader", "confidence": "high", "excluded": False},
        {"profile_url": "https://www.linkedin.com/in/u2", "score": 8, "category": "school_leader", "confidence": "high", "excluded": False},
        {"profile_url": "https://www.linkedin.com/in/u3", "score": 7, "category": "education_consultant", "confidence": "medium", "excluded": False},
        {"profile_url": "https://www.linkedin.com/in/u4", "score": 2, "category": "job_seeker", "confidence": "low", "excluded": False},
        {"profile_url": "https://www.linkedin.com/in/u5", "score": 8, "category": "recruiter_hiring_partner", "confidence": "low", "excluded": False},
        {"profile_url": "https://www.linkedin.com/in/u6", "score": 4, "category": "job_seeker", "confidence": "high", "excluded": False},
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        s, k, r, rep = _write_fixture(Path(tmpdir), sheet_rows, key_map, ranked_rows)
        res = compute_agreement(s, k, r, rep)
        assert math.isclose(res["spearman"], 41 / 68, rel_tol=1e-6)
        assert math.isclose(res["within_2"], 4 / 6, rel_tol=1e-6)
        assert res["top5_overlap"] == 4  # L01, L02, L03, L05 in model top 5 vs human L01..L05
        assert res["false_highs"] == ["L05"]
        assert res["false_lows"] == ["L04"]
        assert Path(rep).exists()


def test_missing_key_and_missing_ranked_stop() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        # 1. Missing label_id in key
        s, k, r, rep = _write_fixture(
            tmp,
            [{"label_id": "L01", "your_score": "5", "your_category": "other"}],
            {},
            [],
        )
        try:
            compute_agreement(s, k, r, rep)
            raise AssertionError("Expected ValueError for missing key")
        except ValueError as exc:
            assert "1 label_id" in str(exc)

        # 2. Missing profile_url in ranked.json
        s2, k2, r2, rep2 = _write_fixture(
            tmp,
            [{"label_id": "L01", "your_score": "5", "your_category": "other"}],
            {"L01": "https://www.linkedin.com/in/missing"},
            [],
        )
        try:
            compute_agreement(s2, k2, r2, rep2)
            raise AssertionError("Expected ValueError for missing ranked row")
        except ValueError as exc:
            assert "1 profile_url" in str(exc)


def test_n_too_small_spearman() -> None:
    sheet_rows = [
        {"label_id": "L01", "your_score": "8", "your_category": "school_leader"},
        {"label_id": "L02", "your_score": "", "your_category": ""},
    ]
    key_map = {"L01": "https://www.linkedin.com/in/u1", "L02": "https://www.linkedin.com/in/u2"}
    ranked_rows = [
        {"profile_url": "https://www.linkedin.com/in/u1", "score": 8, "category": "school_leader", "confidence": "high", "excluded": False},
        {"profile_url": "https://www.linkedin.com/in/u2", "score": None, "category": "unknown", "confidence": "low", "excluded": False},
    ]
    with tempfile.TemporaryDirectory() as tmpdir:
        s, k, r, rep = _write_fixture(Path(tmpdir), sheet_rows, key_map, ranked_rows)
        res = compute_agreement(s, k, r, rep)
        assert res["spearman"] is None
        assert "n too small" in Path(rep).read_text(encoding="utf-8")


def test_spearman_no_ties_extremes_and_four_element_tie() -> None:
    # a. No ties: human [1,2,3,4], model [1,3,2,4] -> rho = 0.8
    rho_a = spearman_correlation([1, 2, 3, 4], [1, 3, 2, 4])
    assert rho_a is not None
    assert math.isclose(rho_a, 0.8, abs_tol=1e-9)

    # b. Perfect positive (1.0) and negative (-1.0)
    assert math.isclose(spearman_correlation([1, 2, 3, 4, 5], [1, 2, 3, 4, 5]), 1.0, abs_tol=1e-9)
    assert math.isclose(spearman_correlation([1, 2, 3, 4, 5], [5, 4, 3, 2, 1]), -1.0, abs_tol=1e-9)

    # c. Tie case: human [1,2,2,4], model [1,3,2,4] -> 4.5 / sqrt(4.5 * 5.0) = sqrt(0.9)
    rho_c = spearman_correlation([1, 2, 2, 4], [1, 3, 2, 4])
    assert rho_c is not None
    assert math.isclose(rho_c, math.sqrt(0.9), abs_tol=1e-9)


def test_four_way_table_and_top5_na_when_both_scored_is_3() -> None:
    # 8 commenters: 3 both_scored, 2 human_scored_model_null, 1 human_null_model_scored, 2 both_null
    sheet_rows = [
        {"label_id": "L01", "your_score": "8", "your_category": "school_leader"},
        {"label_id": "L02", "your_score": "6", "your_category": "education_consultant"},
        {"label_id": "L03", "your_score": "4", "your_category": "other"},
        {"label_id": "L04", "your_score": "7", "your_category": "school_leader"},
        {"label_id": "L05", "your_score": "5", "your_category": "other"},
        {"label_id": "L06", "your_score": "", "your_category": ""},
        {"label_id": "L07", "your_score": "", "your_category": ""},
        {"label_id": "L08", "your_score": "", "your_category": ""},
    ]
    key_map = {f"L0{i}": f"https://www.linkedin.com/in/u{i}" for i in range(1, 9)}
    ranked_rows = [
        {"profile_url": "https://www.linkedin.com/in/u1", "score": 9, "category": "school_leader", "confidence": "high", "excluded": False},
        {"profile_url": "https://www.linkedin.com/in/u2", "score": 6, "category": "education_consultant", "confidence": "medium", "excluded": False},
        {"profile_url": "https://www.linkedin.com/in/u3", "score": 3, "category": "other", "confidence": "low", "excluded": False},
        {"profile_url": "https://www.linkedin.com/in/u4", "score": None, "category": "unknown", "confidence": "low", "excluded": False},
        {"profile_url": "https://www.linkedin.com/in/u5", "score": None, "category": "unknown", "confidence": "low", "excluded": False},
        {"profile_url": "https://www.linkedin.com/in/u6", "score": 5, "category": "other", "confidence": "low", "excluded": False},
        {"profile_url": "https://www.linkedin.com/in/u7", "score": None, "category": "unknown", "confidence": "low", "excluded": False},
        {"profile_url": "https://www.linkedin.com/in/u8", "score": None, "category": "unknown", "confidence": "low", "excluded": False},
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        s, k, r, rep = _write_fixture(Path(tmpdir), sheet_rows, key_map, ranked_rows)
        res = compute_agreement(s, k, r, rep)
        assert res["both_scored"] == 3
        assert res["human_scored_model_null"] == 2
        assert res["human_null_model_scored"] == 1
        assert res["both_null"] == 2
        assert res["both_scored"] + res["human_scored_model_null"] + res["human_null_model_scored"] + res["both_null"] == 8
        assert math.isclose(res["null_handling_agreement"], 5 / 8, abs_tol=1e-9)
        assert res["human_scored_model_null_ids"] == ["L04", "L05"]
        assert res["human_null_model_scored_ids"] == ["L06"]
        assert res["top5_overlap"] is None
        report_txt = Path(rep).read_text(encoding="utf-8")
        assert "Top-5 overlap: n/a (both_scored < 5)" in report_txt
        assert "n too small (n=3)" in report_txt


def test_partial_ranked_subset() -> None:
    sheet_rows = [
        {"label_id": "L01", "your_score": "8", "your_category": "school_leader"},
        {"label_id": "L02", "your_score": "4", "your_category": "other"},
        {"label_id": "L03", "your_score": "", "your_category": ""},
        {"label_id": "L04", "your_score": "7", "your_category": "school_leader"},
        {"label_id": "L05", "your_score": "5", "your_category": "other"},
    ]
    key_map = {f"L0{i}": f"https://www.linkedin.com/in/u{i}" for i in range(1, 6)}
    ranked_rows = [
        {"profile_url": "https://www.linkedin.com/in/u1", "score": 8, "category": "school_leader", "confidence": "high", "excluded": False, "status": "ranked"},
        {"profile_url": "https://www.linkedin.com/in/u2", "score": 6, "category": "other", "confidence": "medium", "excluded": False, "status": "ranked"},
        {"profile_url": "https://www.linkedin.com/in/u3", "score": None, "category": "unknown", "confidence": "low", "excluded": False, "status": "ranked"},
        {"profile_url": "https://www.linkedin.com/in/u4", "score": None, "category": None, "confidence": None, "excluded": False, "status": "unranked", "error": None},
        {"profile_url": "https://www.linkedin.com/in/u5", "score": None, "category": None, "confidence": "low", "excluded": False, "error": "429 RESOURCE_EXHAUSTED"},
    ]
    with tempfile.TemporaryDirectory() as tmpdir:
        s, k, r, rep = _write_fixture(Path(tmpdir), sheet_rows, key_map, ranked_rows)
        res = compute_agreement(s, k, r, rep)
        assert res["n_labelled"] == 5
        assert res["n_ranked"] == 3
        assert res["both_scored"] == 2
        assert res["both_null"] == 1
        assert math.isclose(res["null_handling_agreement"], 1.0, abs_tol=1e-9)
        assert math.isclose(res["mad"], 1.0, abs_tol=1e-9)
        assert math.isclose(res["within_2"], 1.0, abs_tol=1e-9)
        assert res["top5_overlap"] is None
        report_txt = Path(rep).read_text(encoding="utf-8")
        assert "PARTIAL: 3 of 5" in report_txt
        assert "n_ranked=3, n_labelled=5" in report_txt


if __name__ == "__main__":
    test_spearman_with_tie_within2_top5_and_false_high()
    print("PASS: test_spearman_with_tie_within2_top5_and_false_high")
    test_missing_key_and_missing_ranked_stop()
    print("PASS: test_missing_key_and_missing_ranked_stop")
    test_n_too_small_spearman()
    print("PASS: test_n_too_small_spearman")
    test_spearman_no_ties_extremes_and_four_element_tie()
    print("PASS: test_spearman_no_ties_extremes_and_four_element_tie")
    test_four_way_table_and_top5_na_when_both_scored_is_3()
    print("PASS: test_four_way_table_and_top5_na_when_both_scored_is_3")
    test_partial_ranked_subset()
    print("PASS: test_partial_ranked_subset")
