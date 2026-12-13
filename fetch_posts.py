"""Module 1: Fetch LinkedIn posts from cache or Apify."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib import request


def _load_env_token(env_path: str = ".env") -> str:
    """Read APIFY_TOKEN from environment or .env file."""
    token = os.environ.get("APIFY_TOKEN")
    if token:
        return token
    path = Path(env_path)
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if k.strip() == "APIFY_TOKEN":
                    return v.strip().strip('"').strip("'")
    raise RuntimeError("APIFY_TOKEN not found in environment or .env")


def fetch_posts(phrase: str, live: bool = False, cache_dir: str = "raw") -> list[dict]:
    """Return raw posts from the newest cached file or live Apify actor."""
    cache_path = Path(cache_dir)

    if not live:
        if not cache_path.exists():
            raise FileNotFoundError(f"Cache directory not found: {cache_dir}")
        candidates = sorted(
            (
                p for p in cache_path.glob("*.json")
                if not p.name.startswith("INVALID_") and p.name != "selected_posts.json"
            ),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        # Prefer posts_*.json or raw*posts.json if multiple json files exist.
        post_files = [p for p in candidates if "post" in p.name.lower()]
        target = post_files[0] if post_files else (candidates[0] if candidates else None)
        if not target:
            raise FileNotFoundError(f"No cached JSON files found in {cache_dir}")
        return json.loads(target.read_text(encoding="utf-8"))

    # Live path: call Apify harvestapi/linkedin-post-search and cache response.
    token = _load_env_token()
    url = (
        "https://api.apify.com/v2/acts/harvestapi~linkedin-post-search"
        f"/run-sync-get-dataset-items?token={token}"
    )
    payload = json.dumps({
        "searchQueries": [phrase],
        "postedLimit": "month",
        "sortBy": "date",
        "maxPosts": 20,
    }).encode("utf-8")

    req = request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with request.urlopen(req, timeout=120) as resp:
        posts = json.loads(resp.read().decode("utf-8"))

    cache_path.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_file = cache_path / f"posts_{ts}.json"
    out_file.write_text(json.dumps(posts, indent=2), encoding="utf-8")
    return posts
