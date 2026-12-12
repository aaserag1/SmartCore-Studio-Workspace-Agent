from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from agent_protocol import TOOL_JSON_FORMAT_RULE
from chat_engine import stream_chat_completion
from free_catalog import FREE_MODEL, Model, classify, daily_quota, local_models
from free_engine import plan, request_for
from free_state import FreeState
from metrics_callback import SmartCoreMetricsLogger
from openrouter_models import free_catalog, model_capabilities

HAS_HTTP = importlib.util.find_spec("httpx") is not None
MODELS = [
    Model("openrouter", "vendor/alpha:free"),
    Model("openrouter", "vendor/coder:free"),
    Model("openrouter", "vendor/vision:free", frozenset({"vision"})),
    Model("ollama", "local:latest"),
]
ENV = {"OPENROUTER_API_KEY": "fixture", "GEMINI_API_KEY": "paid"}
MESSAGES = [{"role": "user", "content": "اكتب كود"}]


class FreeTests(unittest.TestCase):
    @unittest.skipUnless(HAS_HTTP, "requires httpx")
    def test_account_catalog_is_scoped_and_ignores_tool_only_routes(self):
        from contextlib import contextmanager
        import httpx
        seen = []
        @contextmanager
        def fetch(method, url, **kwargs):
            self.assertEqual(url, "https://openrouter.ai/api/v1/models/user")
            self.assertFalse(kwargs["follow_redirects"])
            token = kwargs["headers"]["Authorization"]
            seen.append(token)
            entries = [{"id": name, "pricing": {"prompt": 0, "completion": 0},
                        "architecture": {"output_modalities": ["text"]}}
                       for name in ("scaledown/toolcall:free", "vendor/ok:free")]
            yield httpx.Response(200 if token == "Bearer first" else 403,
                                 request=httpx.Request(method, url), json={"data": entries})
        with patch("httpx.stream", side_effect=fetch), patch.dict("openrouter_models._catalogs", {}, clear=True):
            self.assertEqual(set(free_catalog("first")), {"openrouter/free", "vendor/ok:free"})
            self.assertEqual(set(free_catalog("second")), {"openrouter/free"})
            self.assertIn("vendor/ok:free", free_catalog("first"))
        self.assertEqual(seen, ["Bearer first", "Bearer second"])

    def test_deepseek_balance_warning(self):
        import doctor
        from unittest.mock import MagicMock
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"is_available":false}'
        with patch("doctor.urllib.request.urlopen", return_value=response):
            probe = doctor.probe_provider_key("deepseek", "fixture")
        self.assertEqual(probe.status, "warn")
        self.assertNotIn("fixture", probe.detail)

    def test_tasks_and_catalog(self):
        self.assertEqual(classify(MESSAGES), "code")
        self.assertEqual(classify([{"role": "user", "content": "حلل"}]), "reasoning")
        self.assertEqual(classify([{"role": "user", "content": "مرحبا"}]), "arabic")
        self.assertEqual(classify([{"role": "system", "content": TOOL_JSON_FORMAT_RULE}]), "tools")
        doc = {"data": [{"id": "vendor/img:free", "pricing": {"prompt": 0, "completion": 0},
                         "architecture": {"output_modalities": ["text"], "input_modalities": ["image"]},
                         "supported_parameters": ["tools", "reasoning"]}]}
        self.assertEqual(model_capabilities(doc)["vendor/img:free"], {"tools", "reasoning", "vision"})
        for unsafe in [Model("gemini", "free"), Model("openrouter", "vendor/paid")]:
            with self.assertRaises(ValueError):
                request_for(unsafe, "fixture", [], 0)

    def test_rating_and_learning_are_task_specific(self):
        with tempfile.TemporaryDirectory() as tmp, patch("free_engine.inventory", return_value=(MODELS, None)):
            state = FreeState(Path(tmp) / "stats.db")
            self.assertEqual(plan("key", state, "chat")[0][0], MODELS[0])
            state.rate("one", MODELS[1].id, "chat", 1)
            self.assertEqual(plan("key", state, "chat")[0][0], MODELS[1])
            self.assertEqual(plan("key", state, "arabic")[0][0], MODELS[0])
            state.rate("one", MODELS[1].id, "chat", -1)
            self.assertEqual(state.ratings(["one"]), {"one": -1})
            self.assertEqual(plan("key", state, "chat")[0][0], MODELS[0])
            state.record(MODELS[0].id, "chat", False, 200, MODELS[0].id)
            self.assertEqual(plan("key", state, "chat")[0][0], MODELS[2])

    @unittest.skipUnless(HAS_HTTP, "requires httpx")
    def test_ollama_only_local_weights(self):
        import httpx
        def respond(req):
            if req.url.path == "/api/tags":
                return httpx.Response(200, json={"models": [
                    {"name": name, "details": {"format": "gguf"}, "size": 100}
                    for name in ("local", "test:cloud", "remote", "embed")
                ]})
            name = json.loads(req.content)["model"]
            self.assertNotIn("cloud", name)
            return httpx.Response(200, json={"remote_host": name == "remote",
                "capabilities": ["completion", "vision"] if name != "embed" else ["embedding"]})
        client = httpx.Client(base_url="http://127.0.0.1:11434", transport=httpx.MockTransport(respond))
        with patch("httpx.Client", return_value=client):
            self.assertEqual(local_models(), [Model("ollama", "local", frozenset({"vision"}))])

    @unittest.skipUnless(HAS_HTTP, "requires httpx")
    def test_quota_filters_private_fields(self):
        import httpx
        counts = {"limit": 50, "used": 8, "remaining": 42}
        response = httpx.Response(200, request=httpx.Request("GET", "https://example.test"),
            json={"data": {"label": "private", "free_model_daily_requests": counts}})
        with patch("httpx.get", return_value=response), patch.dict("free_catalog._quota_cache", {}, clear=True):
            self.assertEqual(daily_quota("fixture"), counts)


def fake_stream(text="ok", end=True):
    import httpx
    data = {"choices": [{"delta": {"content": text}}], "usage": {"total_tokens": 7}}
    return httpx.Response(200, text="data: " + json.dumps(data) + "\n\n" + ("data: [DONE]\n\n" if end else ""))


@unittest.skipUnless(HAS_HTTP, "requires httpx")
class RoutingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.logger = SmartCoreMetricsLogger(self.path / "stats.db")
        self.calls = []

    async def run_case(self, responses, models=MODELS, quota=None, messages=MESSAGES, council=False, public=()):
        import httpx
        def respond(request):
            self.calls.append((request, json.loads(request.content) if request.content else None))
            return responses.pop(0)
        client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        with patch("httpx.AsyncClient", return_value=client), patch("free_engine.inventory", return_value=(models, quota)):
            return [e async for e in stream_chat_completion(
                config_path=self.path / "missing-config", environ=ENV, messages=messages,
                requested_model=FREE_MODEL, gateway_url="http://example.test", master_key="must-not-send",
                preferred_provider="gemini", stats_logger=self.logger, free_council=council,
                free_public_providers=public,
            )]

    async def test_rate_limit_skips_account_and_preserves_context(self):
        import httpx
        events = await self.run_case([httpx.Response(429, headers={"Retry-After": "75"}), fake_stream()])
        self.assertTrue(events[-1]["is_fallback"])
        self.assertEqual(events[-1]["provider"], "ollama")
        (remote, payload), (local, retry) = self.calls
        self.assertEqual(payload["model"], "vendor/coder:free")
        self.assertEqual(payload["provider"]["max_price"], {"prompt": 0, "completion": 0, "request": 0})
        self.assertEqual(payload["messages"], retry["messages"])
        self.assertEqual(remote.headers["authorization"], "Bearer fixture")
        self.assertNotIn("authorization", local.headers)
        self.assertEqual(local.url.host, "127.0.0.1")
        self.assertEqual((await self.run_case([fake_stream()]))[-1]["provider"], "ollama")

    async def test_quota_and_no_paid_escape(self):
        result = await self.run_case([], MODELS[:3], {"remaining": 0})
        self.assertEqual(result[-1]["type"], "error")
        self.assertFalse(self.calls)
        self.assertEqual((await self.run_case([fake_stream()], quota={"remaining": 0}))[-1]["provider"], "ollama")

    async def test_no_replay_on_partial_stream(self):
        events = await self.run_case([fake_stream("partial", False)])
        self.assertEqual([e["type"] for e in events], ["meta", "delta", "error"])
        self.assertEqual(len(self.calls), 1)

    async def test_public_routes_never_receive_private_keys_and_skip_paid_fallback(self):
        import httpx
        from free_public import HORDE_MODEL
        job = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        events = await self.run_case([
            httpx.Response(429), httpx.Response(402),
            httpx.Response(202, json={"id": job}),
            httpx.Response(200, json={"done": True, "generations": [{
                "model": HORDE_MODEL, "message": {"content": "OK"}, "finish_reason": "stop",
            }]}),
        ], public=("kilo", "horde"))
        self.assertEqual(events[-1]["provider"], "horde")
        self.assertTrue(events[-1]["is_fallback"])
        _, (kilo, payload), (horde, queued), (poll, _) = self.calls
        self.assertEqual(kilo.url.host, "ai-gateway.kilo.ai")
        self.assertEqual(payload["model"], "kilo-auto/free")
        self.assertNotIn("authorization", kilo.headers)
        self.assertEqual(horde.url.host, "aihorde.net")
        self.assertNotIn("authorization", horde.headers)
        self.assertEqual(horde.headers["apikey"], "0000000000")
        self.assertEqual(queued["model"], HORDE_MODEL)
        self.assertEqual(queued["messages"], MESSAGES)
        self.assertTrue(poll.url.path.endswith("/status/" + job))

    async def test_overload_on_all_public_routes_uses_local(self):
        import httpx
        events = await self.run_case([
            httpx.Response(402), httpx.Response(429), httpx.Response(429), fake_stream(),
        ], public=("kilo", "horde"))
        self.assertEqual(events[-1]["provider"], "ollama")
        self.assertEqual([r.url.host for r, _ in self.calls],
                         ["openrouter.ai", "ai-gateway.kilo.ai", "aihorde.net", "127.0.0.1"])

    async def test_rate_limit_from_sse_blocks_remote_retries(self):
        import httpx
        failure = httpx.Response(200, text='data: {"error":{"code":429,"message":"private"}}\n\n')
        events = await self.run_case([failure, fake_stream()])
        self.assertEqual(events[-1]["provider"], "ollama")
        self.assertNotIn("private", str(events))

    async def test_council_limits_requests_to_remaining_quota(self):
        events = await self.run_case([fake_stream() for _ in range(4)], quota={"remaining": 2}, council=True)
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(sum(req.url.host == "openrouter.ai" for req, _ in self.calls), 2)
        self.assertEqual(len(set(events[-1]["meta"]["council"])), 3)

    async def test_vision(self):
        msg = [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}}]}]
        self.assertEqual((await self.run_case([fake_stream()], messages=msg))[-1]["model_used"], MODELS[2].name)
        self.assertEqual(self.calls[0][1]["messages"], msg)

    async def test_retry_before_output_only(self):
        import httpx
        events = await self.run_case([httpx.Response(503), fake_stream()])
        self.assertEqual(events[-1]["content"], "ok")
        self.assertTrue(events[-1]["is_fallback"])
        self.assertNotEqual(self.calls[0][1]["model"], self.calls[1][1]["model"])

    async def test_council(self):
        self.assertEqual((await self.run_case([], MODELS[:2], council=True))[-1]["type"], "error")
        events = await self.run_case([fake_stream(s) for s in ("analysis", "draft", "review", "answer")], council=True)
        self.assertEqual([e["content"] for e in events if e["type"] == "delta"], ["answer"])
        self.assertEqual(events[-1]["total_tokens"], 28)
        self.assertEqual(len(set(events[-1]["meta"]["council"])), 4)
        self.assertIn("review", self.calls[-1][1]["messages"][-1]["content"])


@unittest.skipUnless(HAS_HTTP and importlib.util.find_spec("fastapi"), "requires API dependencies")
class FreeApiTests(unittest.TestCase):
    def test_studio_and_gateway(self):
        from fastapi.testclient import TestClient
        import httpx
        import studio_api

        real_client = httpx.AsyncClient
        def upstream(**kwargs):
            return real_client(transport=httpx.MockTransport(lambda req: fake_stream()), **kwargs)

        with tempfile.TemporaryDirectory() as tmp, patch("httpx.AsyncClient", side_effect=upstream), \
                patch("free_engine.inventory", return_value=(MODELS, None)):
            root = Path(tmp)
            (root / "config.yaml").write_text("model_list: []\n", encoding="utf8")
            (root / ".env").write_text("LITELLM_MASTER_KEY=sk-test\nOPENROUTER_API_KEY=fixture\n", encoding="utf8")
            params = dict(project_root=root, stats_db_path=root / "stats.db")
            studio = studio_api.create_app(**params, chat_db_path=root / "chat.db", media_db_path=root / "media.db")
            gateway = studio_api.create_gateway_app(**params)
            for app in (studio, gateway):
                with TestClient(app, client=("127.0.0.1", 8888), base_url="http://127.0.0.1") as client:
                    client.headers.update({"Authorization": "Bearer sk-test"})
                    self.assertIn(FREE_MODEL, [m["id"] for m in client.get("/v1/models").json()["data"]])
                    payload = {"model": FREE_MODEL, "messages": MESSAGES}
                    result = client.post("/v1/chat/completions", json=payload)
                    self.assertEqual(result.json()["choices"][0]["message"]["content"], "ok")
                    self.assertIn("data: [DONE]", client.post("/v1/chat/completions", json={**payload, "stream": True}).text)
                    if app is gateway:
                        continue
                    self.assertEqual(client.get("/api/free/status").status_code, 401)
                    client.get("/api/session")
                    status = client.get("/api/free/status")
                    self.assertEqual(status.status_code, 200)
                    self.assertNotIn("fixture", status.text)
                    cid = client.post("/api/chats", json={"model": FREE_MODEL}).json()["id"]
                    path = f"/api/chats/{cid}/messages"
                    body = {"model": FREE_MODEL, "stream": False, "content": "Hi", "preferred_provider": "web_bridge"}
                    for override in ({"content": "/image test"}, {"free_council": True, "use_computer": True},
                                     {"free_council": True, "model": "smart-core"},
                                     {"free_public_providers": ["kilo"], "workspace_root": "fixture"},
                                     {"free_public_providers": ["horde"], "free_council": True}):
                        self.assertEqual(client.post(path, json={**body, **override}).status_code, 400)
                    self.assertEqual(client.post(path, json={
                        **body, "free_public_providers": ["paid-provider"],
                    }).status_code, 422)
                    msg = client.post(path, json=body).json()["assistant_message"]
                    self.assertEqual(msg["provider"], "openrouter")
                    rating = client.put(path + "/" + msg["id"] + "/rating", json={"rating": 1})
                    self.assertEqual(rating.status_code, 200)
                    self.assertEqual(client.get(f"/api/chats/{cid}").json()["messages"][-1]["meta"]["rating"], 1)
                    council = client.post(path, json={**body, "free_council": True}).json()["assistant_message"]
                    self.assertEqual(len(council["meta"]["council"]), 4)
