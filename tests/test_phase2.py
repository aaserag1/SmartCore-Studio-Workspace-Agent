from __future__ import annotations

import asyncio
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from browser_agent import BrowserSessionManager, validate_browser_url  # noqa: E402
from media_studio import MediaStore, generate_image, start_video_job  # noqa: E402
import studio_api  # noqa: E402


class BrowserSecurityAndPlaywrightTests(unittest.TestCase):
    def test_validate_browser_url_normalizes_and_blocks_unsafe_targets(self) -> None:
        self.assertEqual(validate_browser_url("example.com"), "https://example.com")
        self.assertEqual(validate_browser_url("localhost:3000/app"), "https://localhost:3000/app")
        self.assertEqual(
            validate_browser_url("http://127.0.0.1:8000/test"),
            "http://127.0.0.1:8000/test",
        )
        for bad in (
            "",
            "file:///etc/passwd",
            "javascript:alert(1)",
            "data:text/html,<script>alert(1)</script>",
            "http://169.254.169.254/latest/meta-data/",
            "http://metadata.google.internal/",
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_browser_url(bad)

    def test_live_playwright_navigation_fill_click_and_screenshot(self) -> None:
        if importlib.util.find_spec("playwright") is None:
            self.skipTest("Playwright is not installed in the validation-only environment")

        class HtmlHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                return

            def do_GET(self) -> None:
                html = (
                    b"<!doctype html><html><head><title>SmartCore Test Page</title></head>"
                    b"<body><h1>Hello Browser</h1>"
                    b"<input id='q' placeholder='Search' />"
                    b"<button id='btn' onclick=\"document.getElementById('out').innerText='Clicked:' + document.getElementById('q').value\">Go</button>"
                    b"<div id='out'>Initial</div>"
                    b"<a href='/next'>Next Page</a></body></html>"
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)

        server = ThreadingHTTPServer(("127.0.0.1", 0), HtmlHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        async def _exercise(snap_dir: Path) -> None:
            mgr = BrowserSessionManager(media_dir=snap_dir)
            try:
                st1 = await mgr.navigate(f"http://127.0.0.1:{port}/", headless=True)
                self.assertEqual(st1["title"], "SmartCore Test Page")
                self.assertIn("Hello Browser", st1["text_excerpt"])
                self.assertTrue((snap_dir / st1["screenshot_file"]).is_file())

                await mgr.fill("#q", "SmartCore")
                st2 = await mgr.click("#btn")
                self.assertIn("Clicked:SmartCore", st2["text_excerpt"])
                self.assertTrue((snap_dir / st2["screenshot_file"]).is_file())
            finally:
                await mgr.close()

        try:
            with tempfile.TemporaryDirectory() as tmp:
                asyncio.run(_exercise(Path(tmp)))
        finally:
            server.shutdown()
            server.server_close()


class MediaStudioTests(unittest.TestCase):
    def test_media_store_crud(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = MediaStore(Path(tmp) / "media.db")
            created = store.create_asset(
                kind="image",
                prompt="A futuristic server",
                provider="gemini",
                model="gemini-2.5-flash-image",
                status="completed",
                file_name="img_test.png",
                mime_type="image/png",
            )
            self.assertEqual(created["file_url"], "/api/media/files/images/img_test.png")
            self.assertEqual(len(store.list_assets(kind="image")), 1)
            updated = store.update_asset(created["id"], status="failed", error="test err")
            assert updated is not None
            self.assertEqual(updated["status"], "failed")
            self.assertEqual(updated["error"], "test err")

    def test_image_and_video_generation_against_mock_endpoints(self) -> None:
        if importlib.util.find_spec("httpx") is None:
            self.skipTest("httpx is not installed in the validation-only environment")

        png_1x1 = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        )
        fake_mp4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"

        import httpx

        def mock_transport_handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if "generateContent" in url:
                return httpx.Response(
                    200,
                    json={
                        "candidates": [
                            {
                                "content": {
                                    "parts": [
                                        {
                                            "inlineData": {
                                                "mimeType": "image/png",
                                                "data": base64.b64encode(png_1x1).decode("ascii"),
                                            }
                                        }
                                    ]
                                }
                            }
                        ]
                    },
                )
            if "predictLongRunning" in url:
                return httpx.Response(200, json={"name": "models/veo-3.1-generate-preview/operations/op123"})
            if "operations/op123" in url:
                return httpx.Response(
                    200,
                    json={
                        "done": True,
                        "response": {
                            "generateVideoResponse": {
                                "generatedSamples": [
                                    {"video": {"uri": "https://generativelanguage.googleapis.com/v1beta/files/vid123:download"}}
                                ]
                            }
                        },
                    },
                )
            if "files/vid123:download" in url:
                return httpx.Response(200, content=fake_mp4, headers={"content-type": "video/mp4"})
            return httpx.Response(404)

        async def _run(tmp_path: Path) -> None:
            store = MediaStore(tmp_path / "media.db")
            media_root = tmp_path / "media"
            env = {"GEMINI_API_KEY": "fake-gemini-key"}
            orig_async_client = httpx.AsyncClient
            transport = httpx.MockTransport(mock_transport_handler)

            def _patched_client(*args, **kwargs):
                kwargs["transport"] = transport
                return orig_async_client(*args, **kwargs)

            with patch("httpx.AsyncClient", side_effect=_patched_client):
                img = await generate_image(
                    store=store,
                    media_root=media_root,
                    environ=env,
                    prompt="Minimal neon cube",
                    provider="gemini",
                )
                self.assertEqual(img["status"], "completed")
                self.assertTrue((media_root / "images" / img["file_name"]).is_file())

                with patch("asyncio.sleep", return_value=None):
                    tasks: set[asyncio.Task] = set()
                    vid = await start_video_job(
                        store=store,
                        media_root=media_root,
                        environ=env,
                        prompt="Spinning cube",
                        provider="gemini",
                        background_tasks=tasks,
                    )
                    self.assertEqual(vid["status"], "running")
                    await asyncio.gather(*tasks)
                    finished = store.get_asset(vid["id"])
                    assert finished is not None
                    self.assertEqual(finished["status"], "completed")
                    self.assertTrue((media_root / "videos" / finished["file_name"]).is_file())

        with tempfile.TemporaryDirectory() as tmp:
            asyncio.run(_run(Path(tmp)))

    def test_video_polling_error_marks_asset_failed(self) -> None:
        if importlib.util.find_spec("httpx") is None:
            self.skipTest("httpx is not installed in the validation-only environment")

        import httpx

        def failing_transport(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if "predictLongRunning" in url:
                return httpx.Response(200, json={"name": "models/veo-3.1-generate-preview/operations/op-fail"})
            raise httpx.ConnectError("transient network drop", request=request)

        async def _run(tmp_path: Path) -> None:
            store = MediaStore(tmp_path / "media.db")
            media_root = tmp_path / "media"
            env = {"GEMINI_API_KEY": "fake-gemini-key"}
            orig_async_client = httpx.AsyncClient
            transport = httpx.MockTransport(failing_transport)

            def _patched_client(*args, **kwargs):
                kwargs["transport"] = transport
                return orig_async_client(*args, **kwargs)

            with patch("httpx.AsyncClient", side_effect=_patched_client):
                with patch("asyncio.sleep", return_value=None):
                    tasks: set[asyncio.Task] = set()
                    vid = await start_video_job(
                        store=store,
                        media_root=media_root,
                        environ=env,
                        prompt="Failing job",
                        provider="gemini",
                        background_tasks=tasks,
                    )
                    await asyncio.gather(*tasks)
                    failed = store.get_asset(vid["id"])
                    assert failed is not None
                    self.assertEqual(failed["status"], "failed")
                    self.assertIn("ConnectError", failed["error"])

        with tempfile.TemporaryDirectory() as tmp:
            asyncio.run(_run(Path(tmp)))

    def test_studio_api_media_file_serving_and_capabilities(self) -> None:
        if importlib.util.find_spec("fastapi") is None or importlib.util.find_spec("httpx") is None:
            self.skipTest("FastAPI and httpx are not installed in the validation-only environment")

        from fastapi.testclient import TestClient

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env.example").write_text(
                (ROOT / ".env.example").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (root / "config.yaml").write_text(
                (ROOT / "config.yaml").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            img_dir = root / ".smartcore" / "media" / "images"
            img_dir.mkdir(parents=True, exist_ok=True)
            (img_dir / "sample.png").write_bytes(b"png-bytes")

            app = studio_api.create_app(
                project_root=root,
                config_path=root / "config.yaml",
                env_path=root / ".env",
                chat_db_path=root / ".smartcore" / "chat.db",
                stats_db_path=root / ".smartcore" / "stats.db",
                media_db_path=root / ".smartcore" / "media.db",
                settings_path=root / ".smartcore" / "settings.json",
                dist_dir=root / "missing-dist",
            )
            with TestClient(app, client=("127.0.0.1", 12345), base_url="http://127.0.0.1") as client:
                token = client.get("/api/session").json()["token"]
                client.headers.update({"X-SmartCore-Studio-Token": token})
                caps = client.get("/api/capabilities").json()
                self.assertGreaterEqual(caps["phase"], 2)
                self.assertTrue(all(m["status"] == "ready" for m in caps["modules"]))

                ok_file = client.get("/api/media/files/images/sample.png")
                self.assertEqual(ok_file.status_code, 200)
                self.assertEqual(ok_file.content, b"png-bytes")

                bad_folder = client.get("/api/media/files/secrets/x.txt")
                self.assertEqual(bad_folder.status_code, 404)

                bad_traversal = client.get("/api/media/files/images/..%2F..%2Fconfig.yaml")
                self.assertIn(bad_traversal.status_code, (400, 404))

                bad_backslash = client.get("/api/media/files/images/..%5Cconfig.yaml")
                self.assertIn(bad_backslash.status_code, (400, 404))

                bad_dotdot = client.get("/api/media/files/images/%2e%2e")
                self.assertIn(bad_dotdot.status_code, (400, 404))

                outside_secret = root / "outside-secret.txt"
                outside_secret.write_text("top-secret", encoding="utf-8")
                escape_path = img_dir / "escape.png"
                try:
                    escape_path.symlink_to(outside_secret)
                except OSError:
                    escape_path.write_bytes(b"placeholder")
                    orig_resolve = Path.resolve

                    def _mock_resolve(path_obj: Path, strict: bool = False) -> Path:
                        resolved = orig_resolve(path_obj, strict=strict)
                        if resolved == orig_resolve(escape_path, strict=strict):
                            return orig_resolve(outside_secret, strict=strict)
                        return resolved

                    with patch.object(Path, "resolve", _mock_resolve):
                        escaped = client.get("/api/media/files/images/escape.png")
                        self.assertEqual(escaped.status_code, 404)
                else:
                    escaped = client.get("/api/media/files/images/escape.png")
                    self.assertEqual(escaped.status_code, 404)

    def test_media_store_direct_imports_and_reexports(self) -> None:
        import media_store  # noqa: E402
        import media_studio  # noqa: E402

        self.assertTrue(set(media_store.__all__).issubset(media_studio.__all__))

        for symbol in (
            "PROJECT_ROOT",
            "_MEDIA_SCHEMA_SQL",
            "_MIME_EXTENSIONS",
            "get_media_root",
            "get_media_db_path",
            "MediaStore",
            "_ext_for_mime",
        ):
            with self.subTest(symbol=symbol):
                self.assertIs(getattr(media_studio, symbol), getattr(media_store, symbol))

        self.assertEqual(media_store._ext_for_mime("image/jpeg", ".png"), ".jpg")
        self.assertEqual(media_store._ext_for_mime("image/webp", ".png"), ".webp")
        self.assertEqual(media_store._ext_for_mime("video/mp4", ".bin"), ".mp4")
        self.assertEqual(media_store._ext_for_mime("application/octet-stream", ".bin"), ".bin")

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            media_root = media_store.get_media_root(base)
            self.assertTrue(media_root.is_dir())
            self.assertEqual(media_root, base / ".smartcore" / "media")
            self.assertEqual(media_store.get_media_db_path(base), base / ".smartcore" / "media.db")

            store = media_store.MediaStore(base / "custom.db")
            created = store.create_asset(
                kind="video",
                prompt="Orbit",
                provider="gemini",
                model="veo-3.1-generate-preview",
                status="running",
            )
            self.assertEqual(created["status"], "running")
            self.assertEqual(store.fail_interrupted_jobs(), 1)
            interrupted = store.get_asset(created["id"])
            assert interrupted is not None
            self.assertEqual(interrupted["status"], "failed")


if __name__ == "__main__":
    unittest.main()
