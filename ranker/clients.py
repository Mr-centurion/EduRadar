"""Provider-backed LLM client for Module 5 using the google-genai SDK."""

import os
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types


class LLMClient:
    """Google GenAI client wrapper with JSON output and temperature=0."""

    is_live = True

    def __init__(
        self,
        api_key: str | None = None,
        model_name: str | None = None,
        sdk_client: Any = None,
    ) -> None:
        load_dotenv()
        self._api_key = api_key if api_key is not None else os.environ.get("LLM_API_KEY", "")
        self.model_name = model_name if model_name is not None else os.environ.get("LLM_MODEL", "")
        if not self._api_key:
            raise RuntimeError("Missing LLM_API_KEY in environment or .env")
        if not self.model_name:
            raise RuntimeError("Missing LLM_MODEL in environment or .env")
        self._client = sdk_client if sdk_client is not None else genai.Client(api_key=self._api_key)

    def complete(self, prompt: str) -> str:
        """Send prompt to Gemini and return raw response text without echoing secrets or prompt."""
        try:
            resp = self._client.models.generate_content(
                model=self.model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0,
                    response_mime_type="application/json",
                ),
            )
            return resp.text or ""
        except Exception as exc:
            # Never echo the API key, request payload, or prompt in exceptions.
            raise RuntimeError(f"LLM API call failed ({type(exc).__name__})") from None
