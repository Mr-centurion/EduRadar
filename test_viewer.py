"""Offline tests for make_viewer.py using tests/fixtures/ranked_sample.json."""

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from make_viewer import build_viewer

FIXTURE = Path("tests/fixtures/ranked_sample.json")


def test_generate_and_row_counts_and_size() -> None:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    excluded_count = sum(1 for r in data["rows"] if r.get("is_post_author"))
    assert len(data["rows"]) == 12
    assert excluded_count == 1

    with tempfile.TemporaryDirectory() as tmpdir:
        out_html = Path(tmpdir) / "viewer.html"
        build_viewer(str(FIXTURE), str(out_html))
        html = out_html.read_text(encoding="utf-8")

        # (f) under 2 MB
        assert out_html.stat().st_size < 2 * 1024 * 1024

        # (a) embedded JSON has 12 rows (11 non-excluded, 1 excluded)
        match = re.search(r'<script type="application/json" id="eduradar-data">(.*?)</script>', html, re.DOTALL)
        assert match is not None
        embedded = json.loads(match.group(1))
        non_excluded = [r for r in embedded["rows"] if not r.get("is_post_author")]
        assert len(non_excluded) == 12 - excluded_count == 11

        # (b) no literal <script>alert(1)</script> anywhere in HTML; escaped form present
        assert "<script>alert(1)</script>" not in html
        assert "\\u003cscript\\u003ealert(1)\\u003c/script\\u003e" in html

        # (c) no external resource references (outside embedded JSON data)
        outside_json = html.replace(match.group(1), "")
        assert "http://" not in outside_json
        assert "https://" not in outside_json
        assert not re.search(r'(?:src|href)\s*=\s*["\']https?://', html, re.IGNORECASE)
        assert not re.search(r'url\(\s*["\']?https?://', html, re.IGNORECASE)
        assert "@import" not in outside_json
        assert "fetch(" not in outside_json
        assert "innerHTML" not in outside_json

        # (d) null-score rows present and labelled "insufficient evidence"
        null_rows = [r for r in non_excluded if r["score"] is None]
        assert len(null_rows) == 2
        assert "insufficient evidence" in html


def test_missing_or_malformed_input_exits_nonzero_and_writes_no_file() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        out_missing = tmp / "should_not_exist_1.html"
        r1 = subprocess.run(
            [sys.executable, "make_viewer.py", "--input", str(tmp / "nope.json"), "--out", str(out_missing)],
            capture_output=True,
            text=True,
        )
        assert r1.returncode != 0
        assert not out_missing.exists()

        bad_json = tmp / "bad.json"
        bad_json.write_text("{not valid json", encoding="utf-8")
        out_bad = tmp / "should_not_exist_2.html"
        r2 = subprocess.run(
            [sys.executable, "make_viewer.py", "--input", str(bad_json), "--out", str(out_bad)],
            capture_output=True,
            text=True,
        )
        assert r2.returncode != 0
        assert not out_bad.exists()


if __name__ == "__main__":
    test_generate_and_row_counts_and_size()
    print("PASS: test_generate_and_row_counts_and_size")
    test_missing_or_malformed_input_exits_nonzero_and_writes_no_file()
    print("PASS: test_missing_or_malformed_input_exits_nonzero_and_writes_no_file")
