"""Optional Langfuse tracing for LangChain and LangGraph runs."""

from __future__ import annotations

import os

from langfuse.langchain import CallbackHandler


def create_langfuse_handler() -> CallbackHandler | None:
    """Return a Langfuse callback when both project keys are configured."""
    public_key = os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
    secret_key = os.getenv("LANGFUSE_SECRET_KEY", "").strip()
    if not public_key or not secret_key:
        return None
    return CallbackHandler()
