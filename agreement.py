"""Compute human-vs-model agreement metrics from blind labels and ranked.json."""

import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path


def _parse_score(val: object) -> float | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    return float(s)


def _average_ranks(values: list[float]) -> list[float]:
    """Assign 1-based average ranks for ties."""
    n = len(values)
    indexed = sorted(enumerate(values), key=lambda x: x[1])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i + 1
        while j < n and indexed[j][1] == indexed[i][1]:
            j += 1
        avg_rank = (i + 1 + j) / 2.0
        for k in range(i, j):
            ranks[indexed[k][0]] = avg_rank
        i = j
    return ranks


def spearman_correlation(xs: list[float], ys: list[float]) -> float | None:
    """Compute Spearman rank correlation with average-rank tie handling (no scipy)."""
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    rx = _average_ranks(xs)
    ry = _average_ranks(ys)
    mx = sum(rx) / len(rx)
    my = sum(ry) / len(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den_x = math.sqrt(sum((a - mx) ** 2 for a in rx))
    den_y = math.sqrt(sum((b - my) ** 2 for b in ry))
    if den_x == 0.0 or den_y == 0.0:
        return None
    return num / (den_x * den_y)


def compute_agreement(
    sheet_path: str = "raw/labels_sheet.csv",
    key_path: str = "raw/labels_key.json",
    ranked_path: str = "raw/ranked.json",
    report_path: str = "raw/agreement_report.txt",
) -> dict:
    """Compare human labels against ranked.json; write aggregates-only report."""
    with Path(sheet_path).open("r", encoding="utf-8-sig", newline="") as f:
        sheet_rows = list(csv.DictReader(f))
    key_map: dict[str, str] = json.loads(Path(key_path).read_text(encoding="utf-8"))
    ranked_rows: list[dict] = json.loads(Path(ranked_path).read_text(encoding="utf-8"))
    ranked_by_url = {r.get("profile_url", ""): r for r in ranked_rows}

    missing_key = sum(1 for r in sheet_rows if r.get("label_id", "") not in key_map)
    if missing_key:
        raise ValueError(f"Stopped: {missing_key} label_id(s) in sheet missing from key.")

    missing_ranked = sum(
        1 for r in sheet_rows if key_map[r["label_id"]] not in ranked_by_url
    )
    if missing_ranked:
        raise ValueError(f"Stopped: {missing_ranked} profile_url(s) from key missing from ranked.json.")

    n_labelled = len(sheet_rows)
    paired_all = []
    for r in sheet_rows:
        lid = r["label_id"]
        model_row = ranked_by_url[key_map[lid]]
        # Skip unranked or error rows so partial-cache runs compute only on ranked subset.
        if model_row.get("error") or model_row.get("status") == "unranked":
            continue
        h_score = _parse_score(r.get("your_score"))
        m_score = _parse_score(model_row.get("score"))
        h_cat = (r.get("your_category") or "").strip() or None
        m_cat = (model_row.get("category") or "").strip() or None
        m_conf = (model_row.get("confidence") or "").strip() or "unknown"
        paired_all.append({
            "label_id": lid,
            "h_score": h_score,
            "m_score": m_score,
            "h_cat": h_cat,
            "m_cat": m_cat,
            "m_conf": m_conf,
        })
    n_ranked = len(paired_all)

    human_scored = [p for p in paired_all if p["h_score"] is not None]
    human_blank = [p for p in paired_all if p["h_score"] is None]
    model_null = [p for p in paired_all if p["m_score"] is None]
    both_scored = [p for p in paired_all if p["h_score"] is not None and p["m_score"] is not None]
    human_scored_model_null = [p for p in paired_all if p["h_score"] is not None and p["m_score"] is None]
    human_null_model_scored = [p for p in paired_all if p["h_score"] is None and p["m_score"] is not None]
    both_null = [p for p in paired_all if p["h_score"] is None and p["m_score"] is None]

    total = len(paired_all)
    null_handling_agreement = ((len(both_scored) + len(both_null)) / total) if total else None
    hs_mn_ids = [p["label_id"] for p in human_scored_model_null]
    hn_ms_ids = [p["label_id"] for p in human_null_model_scored]

    both_cats = [p for p in paired_all if p["h_cat"] and p["m_cat"]]
    cat_matches = sum(1 for p in both_cats if p["h_cat"] == p["m_cat"])
    cat_match_rate = (cat_matches / len(both_cats)) if both_cats else None

    if both_scored:
        diffs = [abs(p["h_score"] - p["m_score"]) for p in both_scored]
        mad = sum(diffs) / len(diffs)
        within_2 = sum(1 for d in diffs if d <= 2.0) / len(diffs)
    else:
        mad = None
        within_2 = None

    if len(both_scored) < 5:
        spearman_display = f"n too small (n={len(both_scored)})"
        spearman_val = None
    else:
        spearman_val = spearman_correlation(
            [p["h_score"] for p in both_scored],
            [p["m_score"] for p in both_scored],
        )
        spearman_display = (
            f"{spearman_val:.4f} (n={len(both_scored)})"
            if spearman_val is not None
            else f"undefined (n={len(both_scored)})"
        )

    if len(both_scored) < 5:
        top5_overlap = None
        top5_display = "n/a (both_scored < 5)"
    else:
        human_top5 = {
            p["label_id"]
            for p in sorted(both_scored, key=lambda x: (-x["h_score"], x["label_id"]))[:5]
        }
        model_top5 = {
            p["label_id"]
            for p in sorted(both_scored, key=lambda x: (-x["m_score"], x["label_id"]))[:5]
        }
        top5_overlap = len(human_top5 & model_top5)
        top5_display = f"{top5_overlap}/5"

    confusion = Counter((p["h_cat"] or "none", p["m_cat"] or "none") for p in paired_all)
    false_highs = [p["label_id"] for p in both_scored if p["m_score"] >= 6 and p["h_score"] <= 3]
    false_lows = [p["label_id"] for p in both_scored if p["m_score"] <= 3 and p["h_score"] >= 6]

    conf_groups: dict[str, dict] = {}
    for conf in ("low", "medium", "high"):
        grp = [abs(p["h_score"] - p["m_score"]) for p in both_scored if p["m_conf"] == conf]
        conf_groups[conf] = {
            "count": len(grp),
            "mad": (sum(grp) / len(grp)) if grp else None,
        }

    lines = []
    if n_ranked < n_labelled:
        lines.append(f"PARTIAL: {n_ranked} of {n_labelled}")
    lines.extend([
        f"Ranked subset: n_ranked={n_ranked}, n_labelled={n_labelled}",
        f"Counts: total={total}, human_scored={len(human_scored)}, "
        f"human_blank={len(human_blank)}, model_null={len(model_null)}, both_scored={len(both_scored)}",
        f"Four-way table: both_scored={len(both_scored)}, human_scored_model_null={len(human_scored_model_null)}, "
        f"human_null_model_scored={len(human_null_model_scored)}, both_null={len(both_null)} "
        f"(null-handling agreement={null_handling_agreement:.1%})"
        if null_handling_agreement is not None
        else "Four-way table: total=0",
        f"Null disagreements: human_scored_model_null={hs_mn_ids}, human_null_model_scored={hn_ms_ids}",
        f"Category exact-match: {cat_matches}/{len(both_cats)} ({cat_match_rate:.1%})"
        if cat_match_rate is not None else "Category exact-match: n/a",
        f"Score agreement (n={len(both_scored)}): MAD={mad:.3f}, within_2={within_2:.1%}, Spearman={spearman_display}"
        if mad is not None else f"Score agreement (n=0): MAD=n/a, within_2=n/a, Spearman={spearman_display}",
        f"Top-5 overlap: {top5_display}",
        f"False highs (model>=6, human<=3): count={len(false_highs)}, ids={false_highs}",
        f"False lows (model<=3, human>=6): count={len(false_lows)}, ids={false_lows}",
        "Confidence check: " + ", ".join(
            f"{k}: n={v['count']} MAD={v['mad']:.3f}" if v["mad"] is not None else f"{k}: n=0 MAD=n/a"
            for k, v in conf_groups.items()
        ),
        "Confusion (human -> model): " + ", ".join(
            f"{hc}->{mc}:{cnt}" for (hc, mc), cnt in sorted(confusion.items())
        ),
    ])
    report_text = "\n".join(lines) + "\n"
    print(report_text, end="")
    Path(report_path).parent.mkdir(parents=True, exist_ok=True)
    Path(report_path).write_text(report_text, encoding="utf-8")

    return {
        "n_labelled": n_labelled,
        "n_ranked": n_ranked,
        "total": total,
        "human_scored": len(human_scored),
        "human_blank": len(human_blank),
        "model_null": len(model_null),
        "both_scored": len(both_scored),
        "human_scored_model_null": len(human_scored_model_null),
        "human_null_model_scored": len(human_null_model_scored),
        "both_null": len(both_null),
        "null_handling_agreement": null_handling_agreement,
        "human_scored_model_null_ids": hs_mn_ids,
        "human_null_model_scored_ids": hn_ms_ids,
        "cat_match_rate": cat_match_rate,
        "mad": mad,
        "within_2": within_2,
        "spearman": spearman_val,
        "top5_overlap": top5_overlap,
        "false_highs": false_highs,
        "false_lows": false_lows,
        "conf_groups": conf_groups,
        "confusion": dict(confusion),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Compute human-vs-model agreement metrics.")
    parser.add_argument("--sheet", default="raw/labels_sheet.csv")
    parser.add_argument("--key", default="raw/labels_key.json")
    parser.add_argument("--ranked", default="raw/ranked.json")
    parser.add_argument("--report", default="raw/agreement_report.txt")
    args = parser.parse_args()
    compute_agreement(
        sheet_path=args.sheet,
        key_path=args.key,
        ranked_path=args.ranked,
        report_path=args.report,
    )


if __name__ == "__main__":
    main()
