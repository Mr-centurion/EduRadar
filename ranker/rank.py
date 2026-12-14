"""Module 5 (plumbing): Rank anonymized commenters with strict validation, pacing, and caching."""

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, Callable

from ranker.prompt import VALID_CATEGORIES, build_prompt

VALID_CONFIDENCE = {"low", "medium", "high"}
DEFAULT_CALL_DELAY_SECONDS = 8.0


def _is_rate_limit_error(exc: Exception) -> bool:
    return getattr(exc, "code", None) == 429 or "code=429" in str(exc)


def _prompt_template_hash() -> str:
    """Hash the full prompt template output so any prompt change invalidates the cache."""
    probe = build_prompt(
        {
            "id": "__TEMPLATE_PROBE__",
            "headline": None,
            "country_hint": None,
            "comment_texts": [],
            "post_snippets": [],
        },
        "__RUBRIC_PROBE__",
    )
    return hashlib.sha256(probe.encode("utf-8")).hexdigest()


def _cache_key(anon_payload: dict, rubric_text: str, model_name: str) -> str:
    """Hash anonymized input + rubric text + prompt template hash + model name."""
    canonical = {
        "input": {
            "headline": anon_payload.get("headline"),
            "country_hint": anon_payload.get("country_hint"),
            "comment_texts": anon_payload.get("comment_texts") or [],
            "post_snippets": anon_payload.get("post_snippets") or [],
        },
        "rubric": rubric_text,
        "prompt_template_hash": _prompt_template_hash(),
        "categories": list(VALID_CATEGORIES),
        "model": model_name,
    }
    raw = json.dumps(canonical, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _load_cache(cache_path: Path) -> dict[str, dict]:
    if not cache_path.exists():
        return {}
    data = json.loads(cache_path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _save_cache(cache_path: Path, cache: dict[str, dict]) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")


def _validate_response(raw_text: str) -> tuple[dict | None, str | None]:
    """Parse and strictly validate LLM JSON response against the ranker schema."""
    try:
        parsed: Any = json.loads(raw_text)
    except (json.JSONDecodeError, TypeError) as exc:
        return None, f"invalid_json: {exc}"

    if not isinstance(parsed, dict):
        return None, "schema_error: response must be a JSON object"

    required = {"score", "category", "indicators", "evidence", "reason", "confidence"}
    missing = required - set(parsed.keys())
    if missing:
        return None, f"schema_error: missing keys {sorted(missing)}"

    score = parsed["score"]
    if score is not None:
        if isinstance(score, bool) or not isinstance(score, (int, float)) or not (0 <= score <= 10):
            return None, "schema_error: score must be 0-10 or null"

    if parsed["category"] not in VALID_CATEGORIES:
        return None, f"schema_error: invalid category {parsed['category']!r}"
    if not isinstance(parsed["reason"], str):
        return None, "schema_error: reason must be a string"
    if parsed["confidence"] not in VALID_CONFIDENCE:
        return None, "schema_error: confidence must be low, medium, or high"
    if not isinstance(parsed["indicators"], list) or not all(isinstance(x, str) for x in parsed["indicators"]):
        return None, "schema_error: indicators must be a list of strings"
    if not isinstance(parsed["evidence"], list) or not all(isinstance(x, str) for x in parsed["evidence"]):
        return None, "schema_error: evidence must be a list of strings"

    return parsed, None


def _verify_evidence(evidence: list[str], anon_payload: dict) -> tuple[list[str], bool]:
    """Keep only verbatim quotes present in the model input; flag if any were dropped."""
    haystacks: list[str] = []
    if anon_payload.get("headline"):
        haystacks.append(str(anon_payload["headline"]))
    if anon_payload.get("country_hint"):
        haystacks.append(str(anon_payload["country_hint"]))
    haystacks.extend(str(t) for t in (anon_payload.get("comment_texts") or []))
    haystacks.extend(str(s) for s in (anon_payload.get("post_snippets") or []))

    verified = [q for q in evidence if q and any(q in h for h in haystacks)]
    return verified, len(verified) != len(evidence)


def _resolve_texts(
    commenter: dict,
    comments: list[dict] | None,
    posts: list[dict] | None,
) -> tuple[list[str], list[str]]:
    """Collect comment_texts and post_snippets for a commenter."""
    profile_url = commenter.get("profile_url", "")
    comment_texts = list(commenter.get("comment_texts") or [])
    if not comment_texts and comments:
        comment_texts = [
            c.get("text", "")
            for c in comments
            if c.get("profile_url") == profile_url and c.get("text")
        ]

    post_snippets = list(commenter.get("post_snippets") or [])
    if not post_snippets and posts:
        by_id = {str(p.get("post_id") or p.get("id") or ""): p.get("snippet", "") for p in posts}
        post_snippets = [
            by_id[str(pid)]
            for pid in (commenter.get("post_ids") or [])
            if str(pid) in by_id and by_id[str(pid)]
        ]
    return comment_texts, post_snippets


def rank_commenters(
    commenters: list[dict],
    client: Any,
    rubric_path: str = "ranker/rubric.md",
    cache_path: str = "raw/rank_cache.json",
    comments: list[dict] | None = None,
    posts: list[dict] | None = None,
    live: bool = False,
    delay_seconds: float | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[dict]:
    """Rank commenters using an injected client, runtime rubric, pacing, and hash cache."""
    if not live and (client is None or getattr(client, "is_live", False)):
        raise RuntimeError("Live ranking is blocked unless live=True is passed explicitly.")
    if client is None:
        raise RuntimeError("No LLM client provided.")

    if delay_seconds is None:
        delay_seconds = float(os.environ.get("LLM_CALL_DELAY_SECONDS", str(DEFAULT_CALL_DELAY_SECONDS)))

    rubric_text = Path(rubric_path).read_text(encoding="utf-8")
    model_name = getattr(client, "model_name", "unknown")
    cache_file = Path(cache_path)
    cache = _load_cache(cache_file)

    results: list[dict] = []
    anon_counter = 0
    api_calls_made = 0

    for commenter in commenters:
        profile_url = commenter.get("profile_url", "")
        if commenter.get("is_post_author"):
            results.append({
                "profile_url": profile_url,
                "excluded": True,
                "score": None,
                "category": None,
                "indicators": [],
                "evidence": [],
                "reason": "Excluded: post author",
                "confidence": None,
                "evidence_unverified": False,
                "error": None,
            })
            continue

        anon_counter += 1
        comment_texts, post_snippets = _resolve_texts(commenter, comments, posts)
        anon_payload = {
            "id": f"c{anon_counter:03d}",
            "headline": commenter.get("headline"),
            "country_hint": commenter.get("country_hint"),
            "comment_texts": comment_texts,
            "post_snippets": post_snippets,
        }

        key = _cache_key(anon_payload, rubric_text, model_name)
        if key in cache:
            entry = dict(cache[key])
            entry["profile_url"] = profile_url
            entry["excluded"] = False
            results.append(entry)
            continue

        parsed = None
        err = None
        client_failed = False
        rate_limited = False
        prompt = build_prompt(anon_payload, rubric_text)
        for _attempt in range(2):
            # Pace before every API call (including retry attempts), never on cache hits.
            if api_calls_made > 0 and delay_seconds > 0:
                sleep_fn(delay_seconds)
            try:
                api_calls_made += 1
                raw_reply = client.complete(prompt)
            except Exception as exc:
                err = str(exc)
                client_failed = True
                rate_limited = _is_rate_limit_error(exc)
                break
            parsed, err = _validate_response(raw_reply)
            if parsed is not None:
                break

        if rate_limited:
            results.append({
                "profile_url": profile_url,
                "excluded": False,
                "score": None,
                "category": None,
                "indicators": [],
                "evidence": [],
                "reason": "",
                "confidence": "low",
                "evidence_unverified": False,
                "error": err,
                "rate_limited": True,
            })
            break

        if parsed is None:
            entry = {
                "score": None,
                "category": None,
                "indicators": [],
                "evidence": [],
                "reason": "",
                "confidence": "low",
                "evidence_unverified": False,
                "error": err,
            }
        else:
            verified_ev, unverified = _verify_evidence(parsed["evidence"], anon_payload)
            entry = {
                "score": parsed["score"],
                "category": parsed["category"],
                "indicators": parsed["indicators"],
                "evidence": verified_ev,
                "reason": parsed["reason"],
                "confidence": parsed["confidence"],
                "evidence_unverified": unverified,
                "error": None,
            }

        # Persist each successful result immediately so failed runs resume without repeating calls.
        if not client_failed:
            cache[key] = entry
            _save_cache(cache_file, cache)

        out_row = dict(entry)
        out_row["profile_url"] = profile_url
        out_row["excluded"] = False
        results.append(out_row)

    return results
