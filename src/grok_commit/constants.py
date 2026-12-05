"""Official Grok API values and local limits.

The endpoint, model, and environment variable match the xAI quickstart and
Responses API guide: https://docs.x.ai/developers/quickstart
"""

API_URL = "https://api.x.ai/v1/responses"
DEFAULT_MODEL = "grok-4.7"
ENV_API_KEY = "XAI_API_KEY"
DEFAULT_TIMEOUT_SECONDS = 180
MAX_CONTEXT_CHARS = 100_000

# Sent on every request so a diff is not kept for later retrieval.
# https://docs.x.ai/developers/model-capabilities/text/generate-text
STORE_RESPONSES = False
