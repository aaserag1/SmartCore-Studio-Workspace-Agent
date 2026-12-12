"""Public, fixed-price inference endpoints for opt-in text chat."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
import json
import re

KILO = "https://ai-gateway.kilo.ai/api/v1/chat/completions"
KILO_MODEL = "kilo-auto/free"
HORDE = "https://aihorde.net/api/v2/generate/chat"
HORDE_MODEL = "koboldcpp/Llama-3.2-3B-Instruct"
HORDE_HEADERS = {
    "apikey": "0000000000",  # AI Horde's shared anonymous key, never an account credential.
    "Client-Agent": "SmartCore:2.0.0:github.com/aaserag1/SmartCore-Studio-Workspace-Agent",
}
_JOB_ID = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}")


def text_history(messages: list[dict]) -> list[dict[str, str]]:
    return [
        {"role": row["role"], "content": row["content"]}
        for row in messages
        if row.get("role") in {"system", "user", "assistant"} and isinstance(row.get("content"), str)
    ]


@asynccontextmanager
async def horde_response(client, messages: list[dict], temperature: float):
    """Poll one bounded volunteer job and adapt its final reply to the chat stream."""
    import httpx

    job_url = ""
    finished = False
    response = httpx.Response(503)
    try:
        try:
            async with asyncio.timeout(25):
                queued = await client.post(f"{HORDE}/async", headers=HORDE_HEADERS, json={
                    "model": HORDE_MODEL, "messages": text_history(messages),
                    "max_tokens": 512, "temperature": temperature,
                })
                if queued.status_code != 202:
                    response = queued
                else:
                    job = queued.json().get("id", "")
                    if isinstance(job, str) and _JOB_ID.fullmatch(job):
                        job_url = f"{HORDE}/status/{job}"
                        response, finished = await _wait_for_horde(client, job_url)
        except TimeoutError:
            response = httpx.Response(504)
        yield response
    finally:
        if job_url and not finished:
            with suppress(httpx.HTTPError):
                await client.delete(job_url, headers=HORDE_HEADERS, timeout=2)


async def _wait_for_horde(client, job_url: str):
    import httpx

    while True:
        status = await client.get(job_url, headers=HORDE_HEADERS)
        if status.status_code != 200:
            return status, False
        data = status.json()
        if data.get("faulted"):
            return httpx.Response(503), True
        if data.get("done"):
            results = data.get("generations") or []
            result = results[0] if results else {}
            content = (result.get("message") or {}).get("content")
            if not isinstance(content, str) or not content.strip() or result.get("model") != HORDE_MODEL:
                return httpx.Response(503), True
            event = {
                "choices": [{"delta": {"content": content}, "finish_reason": result.get("finish_reason")}],
                "usage": {"total_tokens": sum(
                    v for field in ("prompt_tokens", "completion_tokens") if type(v := result.get(field)) is int and v > 0
                )},
            }
            return httpx.Response(200, text="data: " + json.dumps(event) + "\n\ndata: [DONE]\n\n"), True
        await asyncio.sleep(1.5)
