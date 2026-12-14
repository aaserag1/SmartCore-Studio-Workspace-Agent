from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, closing
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import chat_engine  # noqa: E402
import chat_store  # noqa: E402
import chat_targets  # noqa: E402
from metrics_callback import SmartCoreMetricsLogger  # noqa: E402
from stats import summarize_stats  # noqa: E402


class _FakeStreamResponse:
    def __init__(
        self,
        *,
        status_code: int = 200,
        lines: list[str] | None = None,
        body: bytes = b"",
        on_close: list[str] | None = None,
        raise_after: Exception | None = None,
    ) -> None:
        self.status_code = status_code
        self._lines = lines or []
        self._body = body
        self._on_close = on_close
        self._raise_after = raise_after

    async def aread(self) -> bytes:
        return self._body

    async def aiter_lines(self):
        for line in self._lines:
            yield line
        if self._raise_after is not None:
            raise self._raise_after

    def mark_closed(self) -> None:
        if self._on_close is not None:
            self._on_close.append("stream_closed")


def _make_fake_httpx(responses: list[_FakeStreamResponse], seen_urls: list[str] | None = None):
    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args) -> None:
            return None

        @asynccontextmanager
        async def stream(self, method: str, url: str, **kwargs):
            if seen_urls is not None:
                seen_urls.append(url)
            yield responses.pop(0)

    return SimpleNamespace(Timeout=lambda *a, **kw: None, AsyncClient=_FakeClient)


class ChatEngineSplitTests(unittest.TestCase):
    def test_reexports_and_dict_identity(self) -> None:
        expected_symbols = (
            "SCRIPTS_DIR",
            "PROJECT_ROOT",
            "DEFAULT_CHAT_DB",
            "_CHAT_SCHEMA_SQL",
            "get_chat_db_path",
            "ChatStore",
            "PROVIDER_OPENAI_BASES",
            "STUDIO_AUTO_MODEL",
            "STUDIO_FREE_MODEL",
            "STUDIO_PROVIDER_MODELS",
            "GROQ_STUDIO_MODELS",
            "_studio_models",
            "studio_model_catalog",
            "ChatTarget",
            "_provider_and_model",
            "resolve_chat_targets",
            "stream_chat_completion",
            "ChatInputMessage",
            "read_config",
            "resolve_provider_keys",
            "collect_environment_references",
            "SmartCoreMetricsLogger",
            "FREE_MODEL",
            "stream_free",
            "LOCAL_MODEL",
            "LocalInference",
            "FREE_ROUTER",
            "free_model_ids",
        )
        for name in expected_symbols:
            with self.subTest(symbol=name):
                self.assertTrue(hasattr(chat_engine, name))

        self.assertIs(chat_engine.PROVIDER_OPENAI_BASES, chat_targets.PROVIDER_OPENAI_BASES)
        self.assertIs(chat_engine.STUDIO_PROVIDER_MODELS, chat_targets.STUDIO_PROVIDER_MODELS)
        self.assertIs(chat_engine.GROQ_STUDIO_MODELS, chat_targets.GROQ_STUDIO_MODELS)
        self.assertIs(chat_engine.ChatStore, chat_store.ChatStore)
        self.assertIs(chat_engine._CHAT_SCHEMA_SQL, chat_store._CHAT_SCHEMA_SQL)
        self.assertIs(chat_engine.ChatTarget, chat_targets.ChatTarget)

    def test_patch_chat_engine_free_model_ids_intercepts_targets_and_catalog(self) -> None:
        env = {"OPENROUTER_API_KEY": "or-fixture-key"}
        # Capture pre-patch reference just as studio_admin_routes.py does at import time.
        imported_catalog_fn = chat_engine.studio_model_catalog
        direct_catalog_fn = chat_targets.studio_model_catalog
        direct_resolve_fn = chat_targets.resolve_chat_targets

        with patch(
            "chat_engine.free_model_ids",
            return_value=("openrouter/free", "vendor/mock-one:free", "vendor/mock-two:free"),
        ):
            via_engine = imported_catalog_fn(env, provider_filter="openrouter")
            via_targets = direct_catalog_fn(env, provider_filter="openrouter")
            self.assertEqual(
                [item["model"] for item in via_engine],
                ["openrouter/free", "vendor/mock-one:free", "vendor/mock-two:free"],
            )
            self.assertEqual(via_engine, via_targets)

            resolved = direct_resolve_fn({}, "studio/openrouter/vendor/mock-two:free", env)
            self.assertEqual(len(resolved), 1)
            self.assertEqual(resolved[0].provider, "openrouter")
            self.assertEqual(resolved[0].upstream_model, "vendor/mock-two:free")

            missing = direct_resolve_fn({}, "studio/openrouter/vendor/unlisted:free", env)
            self.assertEqual(missing, [])

        injected = chat_targets.studio_model_catalog(
            env,
            provider_filter="openrouter",
            free_model_ids_fn=lambda _k: ("openrouter/free", "vendor/injected:free"),
        )
        self.assertEqual(
            [item["model"] for item in injected],
            ["openrouter/free", "vendor/injected:free"],
        )

    def test_imports_and_target_resolution_work_without_httpx(self) -> None:
        probe_script = f"""
import importlib.abc
import sys

BLOCKED = {{"httpx", "fastapi", "litellm", "mcp"}}

class _BlockThirdParty(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        if fullname.split(".", 1)[0] in BLOCKED:
            raise ModuleNotFoundError(f"blocked in PyYAML-only simulation: {{fullname}}")
        return None

sys.meta_path.insert(0, _BlockThirdParty())
sys.path.insert(0, {str(ROOT / "scripts")!r})

import chat_store
import chat_targets
import chat_engine

assert chat_engine.PROVIDER_OPENAI_BASES is chat_targets.PROVIDER_OPENAI_BASES
assert chat_engine.ChatStore is chat_store.ChatStore
targets = chat_targets.resolve_chat_targets(
    {{}},
    "studio/deepseek/deepseek-chat",
    {{"DEEPSEEK_API_KEY": "ds-fixture"}},
)
assert len(targets) == 1 and targets[0].upstream_model == "deepseek-flash"
"""
        proc = subprocess.run(
            [sys.executable, "-B", "-c", probe_script],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)

    def test_chat_store_paths_updates_and_corrupt_meta_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            explicit_db = tmp_path / "custom.db"
            with patch.dict(os.environ, {"SMARTCORE_CHAT_DB": str(explicit_db)}, clear=False):
                self.assertEqual(chat_store.get_chat_db_path(), explicit_db)

            with patch.dict(
                os.environ,
                {"SMARTCORE_CHAT_DB": "", "SMARTCORE_DATA_DIR": str(tmp_path / "data")},
                clear=False,
            ):
                self.assertEqual(
                    chat_store.get_chat_db_path(),
                    tmp_path / "data" / ".smartcore" / "chat.db",
                )

            store = chat_store.ChatStore(tmp_path / "chat.db")
            created = store.create_conversation(title="  ", model="smart-core")
            self.assertEqual(created["title"], "New Chat")
            self.assertFalse(store.update_conversation(created["id"]))
            self.assertTrue(store.update_conversation(created["id"], title="Updated", model="studio/auto"))
            msg1 = store.add_message(created["id"], role="user", content="hi", meta={"k": "v"})
            msg2 = store.add_message(created["id"], role="assistant", content="non-dict")
            msg3 = store.add_message(created["id"], role="assistant", content="scalar")

            with closing(store._connect()) as conn:
                with conn:
                    conn.execute(
                        "UPDATE messages SET meta_json = '{bad-json' WHERE id = ?",
                        (msg1["id"],),
                    )
                    conn.execute(
                        "UPDATE messages SET meta_json = '[1,2]' WHERE id = ?",
                        (msg2["id"],),
                    )
                    conn.execute(
                        "UPDATE messages SET meta_json = '123' WHERE id = ?",
                        (msg3["id"],),
                    )

            detail = store.get_conversation(created["id"])
            assert detail is not None
            self.assertEqual(detail["title"], "Updated")
            self.assertEqual(detail["model"], "studio/auto")
            self.assertEqual(detail["messages"][0]["meta"], {})
            self.assertEqual(detail["messages"][1]["meta"], {})
            self.assertEqual(detail["messages"][2]["meta"], {})

    def test_resolve_chat_targets_malformed_configs_and_inputs(self) -> None:
        env = {"GEMINI_API_KEY": "g1", "DEEPSEEK_API_KEY": "ds1", "OPENAI_API_KEY": "oa1"}
        valid_cfg = {
            "model_list": [
                {
                    "model_name": "smart-core",
                    "litellm_params": {
                        "model": "gemini/gemini-2.5-flash",
                        "api_key": "os.environ/GEMINI_API_KEY",
                    },
                },
                {
                    "model_name": "deepseek-chat",
                    "litellm_params": {
                        "model": "deepseek/deepseek-chat",
                        "api_key": "os.environ/DEEPSEEK_API_KEY",
                    },
                },
            ]
        }

        self.assertEqual(chat_targets.resolve_chat_targets(None, "smart-core", env), [])  # type: ignore[arg-type]
        self.assertEqual(chat_targets.resolve_chat_targets({"model_list": None}, "smart-core", env), [])  # type: ignore[dict-item]
        self.assertEqual(chat_targets.resolve_chat_targets(valid_cfg, None, env), [])  # type: ignore[arg-type]
        self.assertEqual(chat_targets.resolve_chat_targets(valid_cfg, "   ", env), [])
        self.assertEqual(chat_targets._build_fallback_chain(None, "smart-core"), [("smart-core", False)])  # type: ignore[arg-type]

        # Non-list fallbacks (e.g. string) must not iterate characters or crash.
        str_fallbacks_cfg = {**valid_cfg, "router_settings": {"fallbacks": "deepseek-chat"}}
        self.assertEqual(
            [t.model_group for t in chat_targets.resolve_chat_targets(str_fallbacks_cfg, "smart-core", env)],
            ["smart-core"],
        )

        str_entry_fallbacks_cfg = {
            **valid_cfg,
            "router_settings": {"fallbacks": [{"smart-core": "deepseek-chat"}]},
        }
        self.assertEqual(
            [t.model_group for t in chat_targets.resolve_chat_targets(str_entry_fallbacks_cfg, "smart-core", env)],
            ["smart-core"],
        )

        mixed_fallbacks_cfg = {
            **valid_cfg,
            "router_settings": {
                "fallbacks": [{"smart-core": [None, "", "   ", 42, "deepseek-chat"]}]
            },
        }
        self.assertEqual(
            [t.model_group for t in chat_targets.resolve_chat_targets(mixed_fallbacks_cfg, "smart-core", env)],
            ["smart-core", "deepseek-chat"],
        )

        malformed_deployments_cfg = {
            "model_list": [
                None,
                {"model_name": None, "litellm_params": {"model": "gemini/g1", "api_key": "os.environ/GEMINI_API_KEY"}},
                {"model_name": "", "litellm_params": {"model": "gemini/g1", "api_key": "os.environ/GEMINI_API_KEY"}},
                {"model_name": "smart-core", "litellm_params": None},
                {"model_name": "smart-core", "litellm_params": {"model": None, "api_key": "os.environ/GEMINI_API_KEY"}},
                {"model_name": "smart-core", "litellm_params": {"model": "", "api_key": "os.environ/GEMINI_API_KEY"}},
                {"model_name": "smart-core", "litellm_params": {"model": "gemini/", "api_key": "os.environ/GEMINI_API_KEY"}},
                {
                    "model_name": "smart-core",
                    "litellm_params": {
                        "model": "openai/blank-base",
                        "api_base": "   ",
                        "api_key": "os.environ/OPENAI_API_KEY",
                    },
                },
                {
                    "model_name": "smart-core",
                    "litellm_params": {
                        "model": "openai/trimmed-base",
                        "api_base": "  http://127.0.0.1:9000/v1/  ",
                        "api_key": "os.environ/OPENAI_API_KEY",
                    },
                },
            ]
        }
        targets = chat_targets.resolve_chat_targets(malformed_deployments_cfg, "smart-core", env)
        self.assertEqual(len(targets), 1)
        self.assertEqual(targets[0].upstream_model, "trimmed-base")
        self.assertEqual(targets[0].api_base, "http://127.0.0.1:9000/v1")

    def test_helper_functions(self) -> None:
        target = chat_targets.ChatTarget(
            model_group="smart-core",
            provider="gemini",
            upstream_model="gemini-3.1-flash-lite",
            api_base="https://example.invalid/v1",
            api_key="fixture-key",
            key_label="gemini#1",
            is_fallback=False,
        )
        with_gw = chat_engine._build_attempt_list(
            [target],
            requested_model="smart-core",
            gateway_url="http://127.0.0.1:4000/",
            master_key="sk-master",
            preferred_provider=None,
            preferred_key_index=None,
        )
        self.assertEqual([a["provider"] for a in with_gw], ["gateway", "gemini"])
        self.assertEqual(with_gw[0]["url"], "http://127.0.0.1:4000/v1/chat/completions")

        without_gw = chat_engine._build_attempt_list(
            [target],
            requested_model="studio/gemini/gemini-3.1-flash-lite",
            gateway_url="http://127.0.0.1:4000",
            master_key="sk-master",
            preferred_provider=None,
            preferred_key_index=None,
        )
        self.assertEqual([a["provider"] for a in without_gw], ["gemini"])

        unavail_err = chat_engine._no_attempts_error(
            "studio/openrouter/vendor/paid", {"OPENROUTER_API_KEY": "or-key"}
        )
        self.assertIn("unavailable", unavail_err["message"])
        no_key_err = chat_engine._no_attempts_error("smart-core", {})
        self.assertIn("Key Vault", no_key_err["message"])

        formatted = chat_engine._format_chat_error(["e1", "e2", "e3", "e4"])
        self.assertEqual(formatted["message"], "All configured providers failed: e1 | e2 | e3")


class ChatEngineStreamingTests(unittest.IsolatedAsyncioTestCase):
    async def test_midstream_error_emits_empty_replace_and_fails_over(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg = tmp_path / "config.yaml"
            cfg.write_text(
                """model_list:
  - model_name: smart-core
    litellm_params:
      model: openai/mock-primary
      api_base: http://127.0.0.1:1/primary
      api_key: os.environ/GEMINI_API_KEY
  - model_name: deepseek-chat
    litellm_params:
      model: openai/mock-fallback
      api_base: http://127.0.0.1:1/fallback
      api_key: os.environ/DEEPSEEK_API_KEY
router_settings:
  fallbacks:
    - smart-core:
        - deepseek-chat
""",
                encoding="utf-8",
            )
            stats_db = tmp_path / "stats.db"
            logger = SmartCoreMetricsLogger(db_path=stats_db)

            responses = [
                _FakeStreamResponse(
                    status_code=200,
                    lines=[
                        'data: {"model":"mock-primary","choices":[{"delta":{"content":"Partial "}}]}',
                        'data: {"error":{"message":"upstream dropped"}}',
                    ],
                ),
                _FakeStreamResponse(
                    status_code=200,
                    lines=[
                        'data: {"model":"mock-fallback","choices":[{"delta":{"content":"Recovered "}}]}',
                        'data: {"model":"mock-fallback","choices":[{"delta":{"content":"answer"}}],"usage":{"total_tokens":33}}',
                        "data: [DONE]",
                    ],
                ),
            ]
            seen_urls: list[str] = []

            class _FakeClient:
                def __init__(self, *args, **kwargs) -> None:
                    pass

                async def __aenter__(self):
                    return self

                async def __aexit__(self, *args) -> None:
                    return None

                @asynccontextmanager
                async def stream(self, method: str, url: str, **kwargs):
                    seen_urls.append(url)
                    yield responses.pop(0)

            fake_httpx = SimpleNamespace(
                Timeout=lambda *a, **kw: None,
                AsyncClient=_FakeClient,
            )

            with patch.dict(sys.modules, {"httpx": fake_httpx}):
                events = [
                    ev
                    async for ev in chat_engine.stream_chat_completion(
                        config_path=cfg,
                        environ={"GEMINI_API_KEY": "g-key", "DEEPSEEK_API_KEY": "ds-key"},
                        messages=[{"role": "user", "content": "Hello"}],
                        requested_model="smart-core",
                        stats_logger=logger,
                    )
                ]

            self.assertEqual(
                seen_urls,
                [
                    "http://127.0.0.1:1/primary/chat/completions",
                    "http://127.0.0.1:1/fallback/chat/completions",
                ],
            )
            self.assertEqual(
                [ev["type"] for ev in events],
                ["meta", "delta", "replace", "meta", "delta", "delta", "done"],
            )
            self.assertEqual(events[2], {"type": "replace", "content": ""})
            self.assertEqual(events[-1]["content"], "Recovered answer")
            self.assertEqual(events[-1]["total_tokens"], 33)
            self.assertTrue(events[-1]["is_fallback"])
            self.assertEqual(events[-1]["model_used"], "mock-fallback")

            summary = summarize_stats(db_path=stats_db)
            self.assertEqual(summary["total_requests"], 2)
            self.assertEqual(summary["failed_requests"], 1)
            self.assertEqual(summary["fallback_requests"], 1)
            self.assertEqual(summary["total_tokens"], 33)

    async def test_early_stream_close_cleans_up_client_and_stream(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.yaml"
            cfg.write_text(
                """model_list:
  - model_name: smart-core
    litellm_params:
      model: openai/mock-primary
      api_base: http://127.0.0.1:1/primary
      api_key: os.environ/GEMINI_API_KEY
""",
                encoding="utf-8",
            )
            lifecycle: list[str] = []

            class _FakeClient:
                def __init__(self, *args, **kwargs) -> None:
                    lifecycle.append("client_open")

                async def __aenter__(self):
                    return self

                async def __aexit__(self, *args) -> None:
                    lifecycle.append("client_closed")

                @asynccontextmanager
                async def stream(self, method: str, url: str, **kwargs):
                    resp = _FakeStreamResponse(
                        status_code=200,
                        lines=[
                            'data: {"model":"mock-primary","choices":[{"delta":{"content":"First"}}]}',
                            'data: {"model":"mock-primary","choices":[{"delta":{"content":"Second"}}]}',
                            "data: [DONE]",
                        ],
                        on_close=lifecycle,
                    )
                    try:
                        yield resp
                    finally:
                        resp.mark_closed()

            fake_httpx = SimpleNamespace(
                Timeout=lambda *a, **kw: None,
                AsyncClient=_FakeClient,
            )

            with patch.dict(sys.modules, {"httpx": fake_httpx}):
                stream = chat_engine.stream_chat_completion(
                    config_path=cfg,
                    environ={"GEMINI_API_KEY": "g-key"},
                    messages=[{"role": "user", "content": "Hello"}],
                    requested_model="smart-core",
                    stats_logger=SmartCoreMetricsLogger(db_path=Path(tmp) / "stats.db"),
                )
                first = await anext(stream)
                second = await anext(stream)
                self.assertEqual(first["type"], "meta")
                self.assertEqual(second, {"type": "delta", "content": "First"})
                await stream.aclose()

            self.assertEqual(lifecycle, ["client_open", "stream_closed", "client_closed"])

    async def test_http_error_snippet_and_empty_stream_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.yaml"
            cfg.write_text(
                """model_list:
  - model_name: smart-core
    litellm_params:
      model: openai/mock-primary
      api_base: http://127.0.0.1:1/primary
      api_key: os.environ/GEMINI_API_KEY
  - model_name: deepseek-chat
    litellm_params:
      model: deepseek/deepseek-chat
      api_key: os.environ/DEEPSEEK_API_KEY
router_settings:
  fallbacks:
    - smart-core:
        - deepseek-chat
""",
                encoding="utf-8",
            )
            responses = [
                _FakeStreamResponse(status_code=500, body=b"X" * 300),
                _FakeStreamResponse(status_code=429, body=b"secret-upstream-detail"),
            ]

            class _FakeClient:
                def __init__(self, *args, **kwargs) -> None:
                    pass

                async def __aenter__(self):
                    return self

                async def __aexit__(self, *args) -> None:
                    return None

                @asynccontextmanager
                async def stream(self, method: str, url: str, **kwargs):
                    yield responses.pop(0)

            fake_httpx = SimpleNamespace(
                Timeout=lambda *a, **kw: None,
                AsyncClient=_FakeClient,
            )

            with patch.dict(sys.modules, {"httpx": fake_httpx}):
                events = [
                    ev
                    async for ev in chat_engine.stream_chat_completion(
                        config_path=cfg,
                        environ={"GEMINI_API_KEY": "g-key", "DEEPSEEK_API_KEY": "ds-key"},
                        messages=[{"role": "user", "content": "Hello"}],
                        requested_model="smart-core",
                        stats_logger=SmartCoreMetricsLogger(db_path=Path(tmp) / "stats.db"),
                    )
                ]

            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["type"], "error")
            msg = events[0]["message"]
            self.assertIn("HTTP 500: " + ("X" * 180), msg)
            self.assertNotIn("X" * 181, msg)
            self.assertIn("Provider rate limit or quota reached.", msg)
            self.assertNotIn("secret-upstream-detail", msg)

    async def test_midstream_exception_emits_empty_replace_and_fails_over(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg = tmp_path / "config.yaml"
            cfg.write_text(
                """model_list:
  - model_name: smart-core
    litellm_params:
      model: openai/mock-primary
      api_base: http://127.0.0.1:1/primary
      api_key: os.environ/GEMINI_API_KEY
  - model_name: deepseek-chat
    litellm_params:
      model: openai/mock-fallback
      api_base: http://127.0.0.1:1/fallback
      api_key: os.environ/DEEPSEEK_API_KEY
router_settings:
  fallbacks:
    - smart-core:
        - deepseek-chat
""",
                encoding="utf-8",
            )
            stats_db = tmp_path / "stats.db"
            logger = SmartCoreMetricsLogger(db_path=stats_db)
            responses = [
                _FakeStreamResponse(
                    status_code=200,
                    lines=['data: {"model":"mock-primary","choices":[{"delta":{"content":"Partial "}}]}'],
                    raise_after=RuntimeError("socket reset"),
                ),
                _FakeStreamResponse(
                    status_code=200,
                    lines=[
                        'data: {"model":"mock-fallback","choices":[{"delta":{"content":"Recovered"}}],"usage":{"total_tokens":21}}',
                        "data: [DONE]",
                    ],
                ),
            ]
            seen_urls: list[str] = []
            with patch.dict(sys.modules, {"httpx": _make_fake_httpx(responses, seen_urls)}):
                events = [
                    ev
                    async for ev in chat_engine.stream_chat_completion(
                        config_path=cfg,
                        environ={"GEMINI_API_KEY": "g-key", "DEEPSEEK_API_KEY": "ds-key"},
                        messages=[{"role": "user", "content": "Hello"}],
                        requested_model="smart-core",
                        stats_logger=logger,
                    )
                ]

            self.assertEqual(
                seen_urls,
                [
                    "http://127.0.0.1:1/primary/chat/completions",
                    "http://127.0.0.1:1/fallback/chat/completions",
                ],
            )
            self.assertEqual(
                [ev["type"] for ev in events],
                ["meta", "delta", "replace", "meta", "delta", "done"],
            )
            self.assertEqual(events[2], {"type": "replace", "content": ""})
            self.assertEqual(events[-1]["content"], "Recovered")
            self.assertEqual(events[-1]["total_tokens"], 21)
            self.assertTrue(events[-1]["is_fallback"])
            summary = summarize_stats(db_path=stats_db)
            self.assertEqual(summary["total_requests"], 2)
            self.assertEqual(summary["failed_requests"], 1)
            self.assertEqual(summary["fallback_requests"], 1)
            self.assertEqual(summary["total_tokens"], 21)

    async def test_malformed_sse_chunks_and_sanitised_sse_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.yaml"
            cfg.write_text(
                """model_list:
  - model_name: smart-core
    litellm_params:
      model: deepseek/deepseek-chat
      api_key: os.environ/DEEPSEEK_API_KEY
  - model_name: fb-code
    litellm_params:
      model: deepseek/deepseek-reasoner
      api_key: os.environ/DEEPSEEK_API_KEY
  - model_name: fb-raw
    litellm_params:
      model: openai/mock-raw
      api_base: http://127.0.0.1:1/raw
      api_key: os.environ/OPENAI_API_KEY
router_settings:
  fallbacks:
    - smart-core:
        - fb-code
        - fb-raw
""",
                encoding="utf-8",
            )
            responses = [
                _FakeStreamResponse(
                    status_code=200,
                    lines=[
                        "data: [1, 2, 3]",
                        'data: "ping"',
                        'data: {"choices":"bad","usage":{"total_tokens":"not-an-int"}}',
                        'data: {"choices":[{"delta":"bad"}]}',
                        'data: {"error":"secret-upstream-token"}',
                    ],
                ),
                _FakeStreamResponse(
                    status_code=200,
                    lines=['data: {"error":{"code":429,"message":"secret-rate-limit"}}'],
                ),
                _FakeStreamResponse(
                    status_code=200,
                    lines=[f'data: {{"error":"{"Y" * 240}"}}'],
                ),
            ]
            with patch.dict(sys.modules, {"httpx": _make_fake_httpx(responses)}):
                events = [
                    ev
                    async for ev in chat_engine.stream_chat_completion(
                        config_path=cfg,
                        environ={"DEEPSEEK_API_KEY": "ds-key", "OPENAI_API_KEY": "oa-key"},
                        messages=[{"role": "user", "content": "Hello"}],
                        requested_model="smart-core",
                        stats_logger=SmartCoreMetricsLogger(db_path=Path(tmp) / "stats.db"),
                    )
                ]

            self.assertEqual([ev["type"] for ev in events], ["meta", "error"])
            msg = events[-1]["message"]
            self.assertIn("The provider rejected the request.", msg)
            self.assertIn("Provider rate limit or quota reached.", msg)
            self.assertIn("Y" * 180, msg)
            self.assertNotIn("Y" * 181, msg)
            self.assertNotIn("secret-upstream-token", msg)
            self.assertNotIn("secret-rate-limit", msg)

    async def test_empty_stream_error_recorded_despite_key_label_prefix_overlap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.yaml"
            cfg.write_text(
                """model_list:
  - model_name: smart-core
    litellm_params:
      model: gemini/gemini-2.5-flash
      api_key: os.environ/GEMINI_API_KEY
""",
                encoding="utf-8",
            )
            ten_keys = ",".join(f"g{i}" for i in range(1, 11))

            all_fail_responses = [
                _FakeStreamResponse(status_code=500, body=b"slot-10-down"),
                _FakeStreamResponse(status_code=200, lines=["data: [DONE]"]),
                *[_FakeStreamResponse(status_code=502, body=b"other-down") for _ in range(8)],
            ]
            with patch.dict(sys.modules, {"httpx": _make_fake_httpx(all_fail_responses)}):
                err_events = [
                    ev
                    async for ev in chat_engine.stream_chat_completion(
                        config_path=cfg,
                        environ={"GEMINI_API_KEYS": ten_keys},
                        messages=[{"role": "user", "content": "Hello"}],
                        requested_model="smart-core",
                        preferred_key_index=10,
                        stats_logger=SmartCoreMetricsLogger(db_path=Path(tmp) / "stats1.db"),
                    )
                ]

            self.assertEqual(len(err_events), 1)
            self.assertEqual(err_events[0]["type"], "error")
            self.assertIn("gemini#10 HTTP 500: slot-10-down", err_events[0]["message"])
            self.assertIn("gemini#1 returned empty stream.", err_events[0]["message"])

            failover_responses = [
                _FakeStreamResponse(status_code=500, body=b"slot-10-down"),
                _FakeStreamResponse(status_code=200, lines=["data: [DONE]"]),
                _FakeStreamResponse(
                    status_code=200,
                    lines=[
                        'data: {"model":"gemini-2.5-flash","choices":[{"delta":{"content":"Healthy fallback"}}]}',
                        "data: [DONE]",
                    ],
                ),
            ]
            with patch.dict(sys.modules, {"httpx": _make_fake_httpx(failover_responses)}):
                ok_events = [
                    ev
                    async for ev in chat_engine.stream_chat_completion(
                        config_path=cfg,
                        environ={"GEMINI_API_KEYS": ten_keys},
                        messages=[{"role": "user", "content": "Hello"}],
                        requested_model="smart-core",
                        preferred_key_index=10,
                        stats_logger=SmartCoreMetricsLogger(db_path=Path(tmp) / "stats2.db"),
                    )
                ]
            self.assertEqual(ok_events[-1]["type"], "done")
            self.assertEqual(ok_events[-1]["content"], "Healthy fallback")
            self.assertEqual(ok_events[-1]["key_label"], "gemini#2")

    async def test_early_aclose_closes_stream_free_deterministically(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lifecycle: list[str] = []

            async def fake_stream_free(**kwargs):
                lifecycle.append("opened")
                try:
                    yield {
                        "type": "meta",
                        "model_used": "openrouter/free",
                        "provider": "openrouter",
                        "key_label": "openrouter#1",
                        "is_fallback": False,
                    }
                    yield {"type": "delta", "content": "first"}
                    yield {"type": "delta", "content": "second"}
                finally:
                    await asyncio.sleep(0)
                    lifecycle.append("closed")

            with patch.object(chat_engine, "stream_free", side_effect=fake_stream_free):
                stream = chat_engine.stream_chat_completion(
                    config_path=Path(tmp) / "missing.yaml",
                    environ={},
                    messages=[{"role": "user", "content": "Hi"}],
                    requested_model=chat_engine.FREE_MODEL,
                    stats_logger=SmartCoreMetricsLogger(db_path=Path(tmp) / "stats.db"),
                )
                first = await anext(stream)
                second = await anext(stream)
                self.assertEqual(first["type"], "meta")
                self.assertEqual(second, {"type": "delta", "content": "first"})
                await stream.aclose()

            self.assertEqual(lifecycle, ["opened", "closed"])


if __name__ == "__main__":
    unittest.main()
