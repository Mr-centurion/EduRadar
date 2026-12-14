"""Create a blind 15-commenter labeling sheet (no names/URLs) and separate key file."""

import argparse
import csv
import json
import random
import tempfile
from pathlib import Path

from build_commenters import build_commenters
from fetch_comments import attribute_comments

SHEET_COLUMNS = [
    "label_id",
    "headline",
    "country_hint",
    "is_reply",
    "comment_text",
    "your_score",
    "your_category",
]


def generate_label_sheet(
    comments_path: str = "raw/raw_comments_2.json",
    selected_path: str = "raw/selected_posts.json",
    sheet_path: str = "raw/labels_sheet.csv",
    key_path: str = "raw/labels_key.json",
    sample_size: int = 15,
    seed: int = 42,
) -> tuple[Path, Path]:
    """Sample non-post-author commenters and write blind CSV + separate key JSON."""
    raw_rows = json.loads(Path(comments_path).read_text(encoding="utf-8"))
    selected = json.loads(Path(selected_path).read_text(encoding="utf-8"))

    attributed, _ = attribute_comments(raw_rows, selected)
    built = build_commenters(attributed, selected)

    pool = [c for c in built["commenters"] if not c["is_post_author"]]
    rng = random.Random(seed)
    chosen = rng.sample(pool, k=min(sample_size, len(pool)))

    comments_by_url: dict[str, list[dict]] = {}
    for c in built["comments"]:
        comments_by_url.setdefault(c["profile_url"], []).append(c)

    sheet_file = Path(sheet_path)
    key_file = Path(key_path)
    sheet_file.parent.mkdir(parents=True, exist_ok=True)
    key_file.parent.mkdir(parents=True, exist_ok=True)

    key_map: dict[str, str] = {}
    with sheet_file.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=SHEET_COLUMNS)
        writer.writeheader()
        for idx, commenter in enumerate(chosen, start=1):
            label_id = f"L{idx:02d}"
            purl = commenter["profile_url"]
            key_map[label_id] = purl
            user_comments = comments_by_url.get(purl, [])
            is_reply = any(c.get("is_reply") for c in user_comments)
            combined_text = " | ".join(c.get("text", "") for c in user_comments if c.get("text"))
            writer.writerow({
                "label_id": label_id,
                "headline": commenter.get("headline") or "",
                "country_hint": commenter.get("country_hint") or "",
                "is_reply": is_reply,
                "comment_text": combined_text[:300],
                "your_score": "",
                "your_category": "",
            })

    key_file.write_text(json.dumps(key_map, indent=2), encoding="utf-8")
    print(f"Label sheet generated: pool={len(pool)}, sampled={len(chosen)}, sheet={sheet_file}, key={key_file}")
    return sheet_file, key_file


def test_seed_reproducibility() -> None:
    """Verify random.seed(42) picks the exact same 15 commenters across two runs."""
    selected = [{"post_id": "p1", "post_url": "https://www.linkedin.com/posts/p1", "author_profile_url": "https://www.linkedin.com/in/author"}]
    raw_rows = [
        {
            "id": f"c{i}",
            "postId": "p1",
            "commentary": f"Comment body {i}",
            "actor": {
                "name": f"Secret Name {i}",
                "linkedinUrl": f"https://in.linkedin.com/in/secret-user-{i}",
                "headline": f"Role {i}",
            },
        }
        for i in range(20)
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        sel_f = tmp / "selected.json"
        com_f = tmp / "comments.json"
        sel_f.write_text(json.dumps(selected), encoding="utf-8")
        com_f.write_text(json.dumps(raw_rows), encoding="utf-8")

        s1, k1 = generate_label_sheet(str(com_f), str(sel_f), str(tmp / "s1.csv"), str(tmp / "k1.json"))
        s2, k2 = generate_label_sheet(str(com_f), str(sel_f), str(tmp / "s2.csv"), str(tmp / "k2.json"))

        key1 = json.loads(k1.read_text(encoding="utf-8"))
        key2 = json.loads(k2.read_text(encoding="utf-8"))
        assert len(key1) == 15
        assert key1 == key2

        sheet_text = s1.read_text(encoding="utf-8-sig")
        assert "Secret Name" not in sheet_text
        assert "linkedin.com" not in sheet_text
        print("PASS: test_seed_reproducibility")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build blind labeling sheet.")
    parser.add_argument("--test", action="store_true", help="Run synthetic reproducibility test.")
    args = parser.parse_args()
    if args.test:
        test_seed_reproducibility()
    else:
        generate_label_sheet()


if __name__ == "__main__":
    main()
