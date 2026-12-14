"""Experiment 1 helper: compare captured comments with displayed counts.

Usage: python count_check.py [selected_posts.json] [raw/comments.json]
Matches each comment row to a selected post by searching the row for the post's id.
"""
import json, sys, re
from collections import defaultdict

posts_path = sys.argv[1] if len(sys.argv) > 1 else "selected_posts.json"
comments_path = sys.argv[2] if len(sys.argv) > 2 else "raw/comments.json"

posts = json.load(open(posts_path))
rows = json.load(open(comments_path))
if isinstance(rows, dict):  # some exports wrap rows in a key
    rows = next((v for v in rows.values() if isinstance(v, list)), [])

def norm(url):
    return url.split("?")[0].rstrip("/").lower() if url else None

def find_profile_url(row):
    for key in ("author", "actor", "commenter", "user", "profile"):
        v = row.get(key)
        if isinstance(v, dict):
            for k in ("linkedinUrl", "profileUrl", "url", "profile_url"):
                if v.get(k):
                    return norm(v[k]), f"{key}.{k}"
    for k in ("authorUrl", "authorProfileUrl", "profileUrl", "commenterUrl", "linkedinUrl"):
        if isinstance(row.get(k), str) and "/in/" in row[k]:
            return norm(row[k]), k
    m = re.search(r'https://[a-z.]*linkedin\.com/in/[^"\\?\s]+', json.dumps(row))
    return (norm(m.group(0)), "regex") if m else (None, None)

by_post = defaultdict(list)
unmatched = []
for r in rows:
    blob = json.dumps(r)
    hit = next((p for p in posts if p["post_id"] in blob), None)
    (by_post[hit["post_id"]] if hit else unmatched).append(r)

print(f"Rows in file: {len(rows)} | unmatched to a selected post: {len(unmatched)}")
if rows:
    print("Fields in first row:", list(rows[0].keys()))

commenter_posts = defaultdict(set)
methods = set()
print(f"\n{'Author':28} {'Displayed':>9} {'Captured':>9} {'Unique':>7} {'Coverage':>9}")
tot_d = tot_c = 0
for p in posts:
    rs = by_post[p["post_id"]]
    urls = set()
    for r in rs:
        u, m = find_profile_url(r)
        methods.add(m)
        if u:
            urls.add(u)
            commenter_posts[u].add(p["author_name"])
    d = p["displayed_comment_count"]
    cov = f"{100*len(rs)/d:.0f}%" if d else "n/a"
    print(f"{p['author_name'][:28]:28} {d:>9} {len(rs):>9} {len(urls):>7} {cov:>9}")
    tot_d += d; tot_c += len(rs)
print(f"{'TOTAL':28} {tot_d:>9} {tot_c:>9} {len(commenter_posts):>7} {100*tot_c/tot_d:.0f}%")

print("\nProfile URL found via:", sorted(m for m in methods if m) or "NOT FOUND", "| rows without URL:",
      sum(1 for r in rows if not find_profile_url(r)[0]))
multi = {u: sorted(a) for u, a in commenter_posts.items() if len(a) > 1}
print(f"Commenters on 2+ posts: {len(multi)}")
for u, a in multi.items():
    print("  ", u, "->", ", ".join(a))
print("\nNote: captured rows may include replies; displayed counts may or may not. Check before judging coverage.")
