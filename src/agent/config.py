"""Settings read from the environment (.env locally, never committed)."""

import os

from dotenv import load_dotenv

load_dotenv()

MODEL = os.environ.get("ANTHROPIC_MODEL") or "claude-sonnet-5-5"
TODAY = os.environ.get("CLAIMS_TODAY") or "2026-11-24"
MAX_TOKENS = 16000