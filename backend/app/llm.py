"""Azure OpenAI (GPT-4.1) client over REST. Optional: every caller has a deterministic fallback,
so the demo still works with no key configured."""
from __future__ import annotations

import json
import logging

import httpx

from .config import settings

log = logging.getLogger("kernel.llm")


def chat(messages: list[dict], *, json_mode: bool = False, temperature: float = 0.2, max_tokens: int = 900,
         timeout: float = 30.0) -> str | None:
    if not settings.llm_enabled:
        return None
    url = (f"{settings.aoai_endpoint}/openai/deployments/{settings.aoai_deployment}/chat/completions"
           f"?api-version={settings.aoai_version}")
    body: dict = {"messages": messages, "temperature": temperature, "max_tokens": max_tokens}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    try:
        r = httpx.post(url, headers={"api-key": settings.aoai_key, "Content-Type": "application/json"}, json=body,
                       timeout=timeout)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]
    except Exception as e:  # noqa: BLE001
        log.warning("Azure OpenAI call failed: %s", e)
        return None


def chat_json(messages: list[dict], **kw) -> dict | None:
    txt = chat(messages, json_mode=True, **kw)
    if not txt:
        return None
    try:
        return json.loads(txt)
    except Exception:
        return None


def polish(system: str, facts: str, fallback: str, max_tokens: int = 400) -> tuple[str, str]:
    """Ask GPT-4.1 to narrate pre-computed facts. Returns (text, mode). Never invents numbers:
    the prompt forbids it, and the facts are deterministic outputs."""
    out = chat([
        {"role": "system", "content": system + " Use ONLY the numbers in the facts. Do not invent values. "
                                               "Plain business English, short sentences."},
        {"role": "user", "content": facts},
    ], max_tokens=max_tokens, temperature=0.3)
    return (out.strip(), "gpt-4.1") if out else (fallback, "engine")
