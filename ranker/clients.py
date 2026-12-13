"""Provider-backed LLM client for Module 5 using the google-genai SDK."""

import os
import time
from typing import Any, Callable

from dotenv import load_dotenv
from google import genai
from google.genai import types

TRANSIENT_HTTP_CODES = {429, 500, 503}
RETRY_DELAYS_SECONDS = (2, 4, 8)


class LLMClient:
    """Google GenAI client wrapper with JSON output, temperature=0, and transient retries."""

    is_live = True

    def __init__(
        self,
        api_key: str | None = None,
        model_name: str | None = None,
        sdk_client: Any = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        load_dotenv(".env")
        self._api_key = api_key if api_key is not None else os.environ.get("LLM_API_KEY", "")
        self.model_name = model_name if model_name is not None else os.environ.get("LLM_MODEL", "")
        if not self._api_key:
            raise RuntimeError("Missing LLM_API_KEY in environment or .env")
        if not self.model_name:
            raise RuntimeError("Missing LLM_MODEL in environment or .env")
        self._client = sdk_client if sdk_client is not None else genai.Client(api_key=self._api_key)
        self._sleep = sleep_fn

    def complete(self, prompt: str) -> str:
        """Send prompt to Gemini with retries on 429/500/503; never echo key, prompt, or body."""
        last_exc: Exception | None = None
        for attempt in range(len(RETRY_DELAYS_SECONDS) + 1):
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
                last_exc = exc
                code = getattr(exc, "code", None)
                if code in TRANSIENT_HTTP_CODES and attempt < len(RETRY_DELAYS_SECONDS):
                    self._sleep(RETRY_DELAYS_SECONDS[attempt])
                    continue
                break

        code = getattr(last_exc, "code", None)
        status = getattr(last_exc, "status", None)
        raise RuntimeError(
            f"LLM API call failed ({type(last_exc).__name__}, code={code}, status={status})"
        ) from None
