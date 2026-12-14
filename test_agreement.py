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


if __name__ == "__main__":
    test_spearman_with_tie_within2_top5_and_false_high()
    print("PASS: test_spearman_with_tie_within2_top5_and_false_high")
    test_missing_key_and_missing_ranked_stop()
    print("PASS: test_missing_key_and_missing_ranked_stop")
    test_n_too_small_spearman()
    print("PASS: test_n_too_small_spearman")
