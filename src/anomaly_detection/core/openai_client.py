"""
core/openai_client.py — Shared OpenAI client factory (auto-selects API key or WIF).

────────────────────────────────────────────────────────────────────────
Responsibilities (v0.8.29, user decision 2026-12-06):

  Every module that talks to OpenAI (llm_assessor / x llm_classifier /
  truth_social llm_scorer / reference_db) used to build its own
  `AsyncOpenAI(api_key=...)`. They now all go through this helper.

    · Cloud Run  → Workload Identity Federation (WIF).
                   The Google ID token from the metadata server is exchanged
                   for a short-lived OpenAI access token → no long-lived key.
    · Local dev  → OPENAI_API_KEY from .env, exactly as before.

  WIF turns on only when BOTH env vars are set:

    OPENAI_IDENTITY_PROVIDER_ID   identity provider id registered in OpenAI (idp_...)
    OPENAI_SERVICE_ACCOUNT_ID     the mapped OpenAI service account id

  The OpenAI SDK raises if `api_key` and `workload_identity` are passed
  together, so we pass exactly one. In WIF mode the SDK does not read the
  OPENAI_API_KEY env var, so a leftover secret does not conflict.

  Requires openai>=3.65.0 (workload_identity / gcp_id_token_provider).
"""

from __future__ import annotations

import os
from typing import Any

_IDP_ENV = "OPENAI_IDENTITY_PROVIDER_ID"
_SA_ENV = "OPENAI_SERVICE_ACCOUNT_ID"


def wif_enabled() -> bool:
    """True when both WIF env vars are set."""
    return bool(os.getenv(_IDP_ENV, "").strip()) and bool(os.getenv(_SA_ENV, "").strip())


def openai_credentials_available(api_key: str | None) -> bool:
    """True when an API key is present or WIF is enabled.

    Used by each module to decide whether to turn LLM features on. Gating on
    the key alone would silently disable every LLM feature once the key
    secret is removed from Cloud Run.
    """
    return bool(api_key) or wif_enabled()


def auth_mode(api_key: str | None) -> str:
    """Auth-mode label for logs ("wif" / "api_key" / "none")."""
    if wif_enabled():
        return "wif"
    if api_key:
        return "api_key"
    return "none"


def make_async_openai(api_key: str | None = None, **kwargs: Any) -> Any:
    """Build an AsyncOpenAI client — WIF when enabled, otherwise API key.

    Args:
        api_key: key used in API-key mode. None → the SDK reads the
                 OPENAI_API_KEY env var itself (same as previous behavior).
        **kwargs: forwarded to AsyncOpenAI (e.g. timeout=30.0).

    Returns:
        An openai.AsyncOpenAI instance.
    """
    # Lazy import so this module still imports when openai is not installed.
    from openai import AsyncOpenAI

    if wif_enabled():
        from openai.auth import gcp_id_token_provider

        return AsyncOpenAI(
            workload_identity={
                "identity_provider_id": os.environ[_IDP_ENV].strip(),
                "service_account_id": os.environ[_SA_ENV].strip(),
                # Fetch the Google ID token from the Cloud Run metadata server.
                "provider": gcp_id_token_provider(),
            },
            **kwargs,
        )

    return AsyncOpenAI(api_key=api_key, **kwargs)
