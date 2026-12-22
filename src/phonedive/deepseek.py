"""Opt-in stateless client for the planning and review lanes only."""

import httpx

from .bailian import DEEPSEEK


class DeepSeekReview:
    model = DEEPSEEK
    endpoint = "https://api.deepseek.com/responses"

    def __init__(self, key, event):
        if not key:
            raise ValueError("DeepSeek planner requires its own key")
        self.key = key
        self.event = event

    async def __aenter__(self):
        self.client = httpx.AsyncClient(
            headers={"Authorization": "Bearer " + self.key},
            http2=True,
            timeout=32,
            trust_env=False,
        )
        return self

    async def __aexit__(self, *args):
        await self.client.aclose()

    def prepare(self, url, body):
        # Common Responses schema. Only allow bounded, standalone snapshots
        # and no server-side tools. Never forward another provider's state.
        if (
            url != "https://api.openai.com/v1/responses"
            or body.get("model") != self.model
            or set(body)
            - {
                "model",
                "input",
                "instructions",
                "reasoning",
                "max_output_tokens",
                "stream",
                "store",
            }
        ):
            raise ValueError("invalid standalone plan")
        self.event("deepseek_request", stream=bool(body.get("stream")))
        return {**body, "store": False}

    async def post(self, url, *, json, timeout):
        return await self.client.post(
            self.endpoint, json=self.prepare(url, json), timeout=timeout
        )

    def stream(self, method, url, *, json, timeout):
        if method != "POST":
            raise ValueError("unexpected planning transport")
        return self.client.stream(
            method, self.endpoint, json=self.prepare(url, json), timeout=timeout
        )
