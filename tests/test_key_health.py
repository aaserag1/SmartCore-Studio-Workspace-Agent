from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
try:
    import httpx
except ImportError:
    httpx = None

from key_health import inspect_key


@unittest.skipUnless(httpx is not None, "httpx required")
class KeyHealthTests(unittest.TestCase):
    def run_probe(self, provider, handler, *, generate=False):
        with tempfile.TemporaryDirectory() as tmp:
            real_client = httpx.Client

            def connect(**kwargs):
                self.assertFalse(kwargs["follow_redirects"])
                self.assertFalse(kwargs["trust_env"])
                return real_client(transport=httpx.MockTransport(handler), **kwargs)

            with patch("httpx.Client", side_effect=connect):
                return inspect_key(provider, "private-token", index=1, studio_models=None if provider == "openrouter"
                                   else ["deepseek-flash"], stats_db_path=Path(tmp) / "stats.db", generate=generate)

    def test_balance_and_verified_model_are_separate(self):
        def respond(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.headers["authorization"], "Bearer private-token")
            self.assertEqual(request.url.host, "api.deepseek.com")
            if request.url.path == "/models":
                return httpx.Response(200, json={"data": [{"id": "deepseek-flash"}, {"id": "private-token"}]})
            self.assertEqual(request.url.path, "/user/balance")
            return httpx.Response(200, json={"is_available": False, "balance_infos": [{"currency": "USD", "total_balance": "0.00"}]})

        result = self.run_probe("deepseek", respond)
        self.assertTrue(result["credential_verified"])
        self.assertFalse(result["generation_verified"])
        self.assertEqual(result["reason"], "no_balance")
        self.assertEqual(result["studio_models"], ["deepseek-flash"])
        self.assertEqual(result["balances"], [{"currency": "USD", "amount": "0.00"}])
        self.assertNotIn("private-token", repr(result))

    def test_openrouter_quota_and_price_capped_test(self):
        def run(available, status):
            requests = []

            def respond(request):
                requests.append(request)
                self.assertEqual(request.url.host, "openrouter.ai")
                if request.url.path == "/api/v1/key":
                    return httpx.Response(200, json={"data": {"free_model_daily_requests": {
                        "remaining": available, "used": 50 - available, "limit": 50,
                    }}})
                if request.url.path == "/api/v1/models/user":
                    return httpx.Response(200, json={"data": [
                        {"id": "vendor/chat:free", "pricing": {"prompt": 0, "completion": 0},
                         "architecture": {"output_modalities": ["text"]}},
                        {"id": "vendor/paid:free", "pricing": {"prompt": 1, "completion": 1},
                         "architecture": {"output_modalities": ["text"]}},
                    ]})
                self.assertGreater(available, 0)
                payload = json.loads(request.content)
                self.assertEqual(payload["model"], "vendor/chat:free")
                self.assertEqual(payload["provider"]["max_price"], {"prompt": 0, "completion": 0, "request": 0})
                self.assertEqual(payload["messages"], [{"role": "user", "content": "Reply with OK."}])
                return httpx.Response(status, headers={"Retry-After": "12"}, json={
                    "model": "vendor/chat:free", "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}],
                })

            result = self.run_probe("openrouter", respond, generate=True)
            self.assertEqual(result["models"], ["vendor/chat:free"])
            self.assertEqual([r.method for r in requests], ["GET", "GET"] + (["POST"] if available else []))
            return result

        self.assertEqual(run(0, 200)["reason"], "quota_exhausted")
        self.assertTrue(run(1, 200)["generation_verified"])
        throttled = run(1, 429)
        self.assertFalse(throttled["generation_verified"])
        self.assertEqual(throttled["reason"], "rate_limited")
        self.assertTrue(throttled["retry_at"])

    def test_invalid_gemini_key_reported_without_provider_payload(self):
        def respond(request):
            self.assertEqual(request.headers["x-goog-api-key"], "private-token")
            return httpx.Response(400, json={"error": {"message": "private-token",
                "details": [{"reason": "API_KEY_INVALID"}]}})

        result = self.run_probe("gemini", respond)
        self.assertEqual(result["reason"], "invalid_key")
        self.assertFalse(result["credential_verified"])
        self.assertNotIn("private-token", repr(result))
