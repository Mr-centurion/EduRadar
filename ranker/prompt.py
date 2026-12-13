"""Module 5 (plumbing): Build anonymized LLM ranking prompts from rubric.md."""

import json

VALID_CATEGORIES = (
    "school_leader",
    "education_consultant",
    "education_entrepreneur",
    "school_network_professional",
    "education_sector_professional",
    "recruiter_hiring_partner",
    "job_seeker",
    "vendor_pitch",
    "other",
    "unknown",
)


def build_prompt(commenter: dict, rubric_text: str) -> str:
    """Build a prompt containing only anonymized commenter fields and the runtime rubric.

    Never includes name or profile_url.
    """
    payload = {
        "id": commenter.get("id") or commenter.get("anon_id") or "c001",
        "headline": commenter.get("headline"),
        "country_hint": commenter.get("country_hint"),
        "comment_texts": list(commenter.get("comment_texts") or []),
        "post_snippets": list(commenter.get("post_snippets") or []),
    }
    categories_str = ", ".join(VALID_CATEGORIES)

    return (
        f"{rubric_text.strip()}\n\n"
        "Evaluate the following anonymized commenter record. "
        "Return ONLY valid JSON matching this schema:\n"
        '{"score": <0-10 or null>, "category": "<enum>", '
        '"indicators": ["<string>", ...], "evidence": ["<verbatim quote>", ...], '
        '"reason": "<= 2 sentences", "confidence": "low"|"medium"|"high"}\n'
        f'"category" MUST be EXACTLY one of: {categories_str}.\n'
        "Each item in evidence must be a short verbatim quote from the input below.\n\n"
        f"Input:\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )
