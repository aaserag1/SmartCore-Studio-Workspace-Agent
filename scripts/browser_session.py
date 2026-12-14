"""Own Playwright browser sessions, page operations and persistent chat lifetimes."""

from __future__ import annotations

import asyncio
from contextlib import aclosing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator, Mapping
from urllib.parse import urljoin
import uuid

from browser_chat import stream_page_chat
from browser_paths import (
    avalidate_agent_browser_url,
    get_browser_media_dir,
    get_browser_profile_dir,
    validate_browser_url,
)


class BrowserSessionManager:
    """Manage a single local Playwright browser session cleanly."""

    def __init__(
        self,
        *,
        media_dir: Path | None = None,
        profile_dir: Path | None = None,
    ) -> None:
        self._media_dir = media_dir
        self._profile_dir = profile_dir
        self._lock = asyncio.Lock()
        self._pw: Any = None
        self._browser: Any = None
        self._context: Any = None
        self._page: Any = None
        self._headless: bool = True
        self._restricted_mode: bool = False
        self._blocked_nav_error: str = ""
        self._engine_label: str = ""
        self._last_state: dict[str, Any] | None = None
        self._persistent_lock = asyncio.Lock()
        self._persistent_pw: Any = None
        self._persistent_context: Any = None
        self._persistent_page: Any = None
        self._persistent_engine: str = ""
        self._persistent_last_state: dict[str, Any] | None = None

    def _screenshot_dir(self) -> Path:
        return self._media_dir or get_browser_media_dir()

    def _resolved_profile_dir(self) -> Path:
        return self._profile_dir or get_browser_profile_dir()

    async def _handle_restricted_route(self, route: Any, request: Any) -> None:
        """Enforce SSRF URL validation on every Playwright request and redirect hop."""
        cur_url = str(getattr(request, "url", "") or "")
        is_nav = bool(request.is_navigation_request()) if hasattr(request, "is_navigation_request") else False
        if cur_url == "about:blank":
            await route.continue_()
            return
        if cur_url.startswith(("data:", "blob:")):
            if is_nav:
                self._blocked_nav_error = "Navigation to data:/blob: URLs is blocked in agent mode."
                await route.abort("accessdenied")
                return
            await route.continue_()
            return
        if not cur_url.startswith(("http://", "https://")):
            if is_nav and not self._blocked_nav_error:
                self._blocked_nav_error = f"Blocked non-HTTP(S) navigation URL {cur_url!r}."
            await route.abort("accessdenied")
            return

        method = str(getattr(request, "method", "GET") or "GET")
        post_data = getattr(request, "post_data_buffer", None)
        for hop in range(6):
            try:
                await avalidate_agent_browser_url(cur_url)
            except ValueError as exc:
                if is_nav and not self._blocked_nav_error:
                    self._blocked_nav_error = str(exc)
                await route.abort("accessdenied")
                return

            try:
                resp = await route.fetch(url=cur_url, method=method, post_data=post_data, max_redirects=0)
            except Exception:
                await route.abort("failed")
                return

            if resp.status in (301, 302, 303, 307, 308):
                loc = (resp.headers.get("location") or "").strip()
                if not loc or hop >= 5:
                    if is_nav and not self._blocked_nav_error:
                        self._blocked_nav_error = "Blocked unsafe or excessive browser redirect."
                    await route.abort("accessdenied")
                    return
                cur_url = urljoin(cur_url, loc)
                if resp.status in (301, 302, 303):
                    method = "GET"
                    post_data = None
                continue

            await route.fulfill(response=resp)
            return

    async def _ensure_page(
        self,
        *,
        headless: bool | None = None,
        restrict_agent_urls: bool = False,
    ) -> Any:
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise RuntimeError(
                "Playwright is not installed. Run: python -m pip install playwright"
            ) from exc

        desired_headless = self._headless if headless is None else headless
        mode_matches = self._restricted_mode == restrict_agent_urls
        if self._page is not None and self._headless == desired_headless and mode_matches:
            try:
                if not self._page.is_closed():
                    return self._page
            except Exception:
                pass

        await self.close(include_persistent=False)
        if not mode_matches:
            self._last_state = None
        self._headless = desired_headless
        self._restricted_mode = restrict_agent_urls
        self._pw = await async_playwright().start()

        launch_errors: list[str] = []
        attempts = [
            ("playwright-chromium", {"headless": desired_headless}),
            ("msedge", {"channel": "msedge", "headless": desired_headless}),
            ("chrome", {"channel": "chrome", "headless": desired_headless}),
        ]
        for label, kwargs in attempts:
            try:
                self._browser = await self._pw.chromium.launch(**kwargs)
                self._engine_label = label
                break
            except Exception as exc:
                launch_errors.append(f"{label}: {type(exc).__name__}: {exc}")

        if self._browser is None:
            await self.close(include_persistent=False)
            raise RuntimeError(
                "Could not launch Chromium, Microsoft Edge, or Google Chrome: "
                + " | ".join(launch_errors)
            )

        context_kwargs: dict[str, Any] = {"viewport": {"width": 1280, "height": 800}}
        if restrict_agent_urls:
            context_kwargs["service_workers"] = "block"
        self._context = await self._browser.new_context(**context_kwargs)
        if restrict_agent_urls:
            await self._context.route("**/*", self._handle_restricted_route)
        self._page = await self._context.new_page()
        self._page.set_default_timeout(15000)
        return self._page

    async def _capture_state(self, page: Any) -> dict[str, Any]:
        snap_name = f"snap_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.png"
        snap_dir = self._screenshot_dir()
        snap_dir.mkdir(parents=True, exist_ok=True)
        snap_path = snap_dir / snap_name
        await page.screenshot(path=str(snap_path), full_page=False)

        title = await page.title()
        snapshot = await page.evaluate(
            """() => {
                const bodyText = (document.body && document.body.innerText) ? document.body.innerText : "";
                const links = Array.from(document.querySelectorAll("a[href]"))
                    .slice(0, 15)
                    .map(a => ({
                        text: (a.innerText || "").trim().slice(0, 60),
                        href: a.href
                    }))
                    .filter(item => item.text || item.href);
                const inputs = Array.from(document.querySelectorAll("input, textarea, select, button"))
                    .slice(0, 15)
                    .map(el => ({
                        tag: el.tagName.toLowerCase(),
                        type: el.getAttribute("type") || "",
                        id: el.id || "",
                        name: el.getAttribute("name") || "",
                        placeholder: el.getAttribute("placeholder") || "",
                        text: (el.innerText || el.value || "").trim().slice(0, 50)
                    }));
                return {
                    text: bodyText.replace(/\\s+/g, " ").trim().slice(0, 3000),
                    links,
                    inputs
                };
            }"""
        )

        state = {
            "active": True,
            "engine": self._engine_label,
            "headless": self._headless,
            "url": page.url,
            "title": title,
            "text_excerpt": snapshot.get("text", ""),
            "links": snapshot.get("links", []),
            "inputs": snapshot.get("inputs", []),
            "screenshot_file": snap_name,
            "screenshot_url": f"/api/media/files/browser/{snap_name}",
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        self._last_state = state
        return state

    def status(self, *, restrict_agent_urls: bool = False) -> dict[str, Any]:
        if restrict_agent_urls and not self._restricted_mode:
            return {
                "active": False,
                "engine": self._engine_label,
                "headless": self._headless,
                "url": "",
                "title": "",
                "text_excerpt": "",
                "links": [],
                "inputs": [],
                "screenshot_file": "",
                "screenshot_url": "",
            }
        active = self._page is not None and not self._page.is_closed()
        if self._last_state:
            return {**self._last_state, "active": active}
        return {
            "active": False,
            "engine": self._engine_label,
            "headless": self._headless,
            "url": "",
            "title": "",
            "text_excerpt": "",
            "links": [],
            "inputs": [],
            "screenshot_file": "",
            "screenshot_url": "",
        }

    async def _ensure_restricted_active(self) -> None:
        if not self._restricted_mode or self._page is None or self._page.is_closed():
            raise ValueError("No active public agent page. Call browser_open/navigate first.")
        if not self._page.url:
            raise ValueError("Active browser page URL is missing.")
        await avalidate_agent_browser_url(self._page.url)

    async def _finalize_action(
        self,
        page: Any,
        *,
        restrict_agent_urls: bool,
        load_state: str | None = None,
        timeout: int = 5000,
    ) -> dict[str, Any]:
        if load_state:
            try:
                await page.wait_for_load_state(load_state, timeout=timeout)
            except Exception:
                pass
        if restrict_agent_urls:
            if self._blocked_nav_error:
                self._last_state = None
                raise ValueError(self._blocked_nav_error)
            if not page.url:
                self._last_state = None
                raise ValueError("Browser page URL missing after action.")
            try:
                await avalidate_agent_browser_url(page.url)
            except ValueError:
                self._last_state = None
                raise
        return await self._capture_state(page)

    async def navigate(
        self,
        url: str,
        *,
        headless: bool | None = None,
        restrict_agent_urls: bool = False,
    ) -> dict[str, Any]:
        safe_url = (
            await avalidate_agent_browser_url(url)
            if restrict_agent_urls
            else validate_browser_url(url)
        )
        async with self._lock:
            self._blocked_nav_error = ""
            page = await self._ensure_page(headless=headless, restrict_agent_urls=restrict_agent_urls)
            try:
                await page.goto(safe_url, wait_until="domcontentloaded", timeout=25000)
            except Exception as exc:
                if restrict_agent_urls and self._blocked_nav_error:
                    self._last_state = None
                    raise ValueError(self._blocked_nav_error) from exc
                raise
            return await self._finalize_action(
                page, restrict_agent_urls=restrict_agent_urls, load_state="networkidle", timeout=3000,
            )

    async def click(self, selector: str, *, restrict_agent_urls: bool = False) -> dict[str, Any]:
        target = selector.strip()
        if not target:
            raise ValueError("Selector cannot be empty.")
        async with self._lock:
            if restrict_agent_urls:
                await self._ensure_restricted_active()
            self._blocked_nav_error = ""
            page = await self._ensure_page(restrict_agent_urls=restrict_agent_urls)
            try:
                await page.locator(target).first.click(timeout=10000)
            except Exception as exc:
                if restrict_agent_urls and self._blocked_nav_error:
                    self._last_state = None
                    raise ValueError(self._blocked_nav_error) from exc
                raise
            return await self._finalize_action(
                page, restrict_agent_urls=restrict_agent_urls, load_state="domcontentloaded", timeout=5000,
            )

    async def fill(
        self,
        selector: str,
        value: str,
        *,
        submit: bool = False,
        restrict_agent_urls: bool = False,
    ) -> dict[str, Any]:
        target = selector.strip()
        if not target:
            raise ValueError("Selector cannot be empty.")
        async with self._lock:
            if restrict_agent_urls:
                await self._ensure_restricted_active()
            self._blocked_nav_error = ""
            page = await self._ensure_page(restrict_agent_urls=restrict_agent_urls)
            locator = page.locator(target).first
            try:
                await locator.fill(value, timeout=10000)
                if submit:
                    await locator.press("Enter")
            except Exception as exc:
                if restrict_agent_urls and self._blocked_nav_error:
                    self._last_state = None
                    raise ValueError(self._blocked_nav_error) from exc
                raise
            return await self._finalize_action(
                page,
                restrict_agent_urls=restrict_agent_urls,
                load_state="domcontentloaded" if submit else None,
                timeout=5000,
            )

    async def screenshot(self, *, headless: bool | None = None) -> dict[str, Any]:
        async with self._lock:
            page = await self._ensure_page(headless=headless)
            return await self._capture_state(page)

    async def close_persistent(self) -> dict[str, Any]:
        for resource_name in ("_persistent_page", "_persistent_context"):
            res = getattr(self, resource_name, None)
            setattr(self, resource_name, None)
            if res is not None:
                try:
                    await res.close()
                except Exception:
                    pass
        if self._persistent_pw is not None:
            pw = self._persistent_pw
            self._persistent_pw = None
            try:
                await pw.stop()
            except Exception:
                pass
        return self.persistent_status()

    def persistent_status(self) -> dict[str, Any]:
        active = False
        url = ""
        title = ""
        if self._persistent_page is not None:
            try:
                if not self._persistent_page.is_closed():
                    active = True
                    url = self._persistent_page.url or ""
            except Exception:
                active = False
        if self._persistent_last_state:
            title = str(self._persistent_last_state.get("title") or "")
            if not url:
                url = str(self._persistent_last_state.get("url") or "")
        return {
            "active": active,
            "engine": self._persistent_engine,
            "url": url,
            "title": title,
            "screenshot_file": (
                self._persistent_last_state.get("screenshot_file", "")
                if self._persistent_last_state
                else ""
            ),
            "screenshot_url": (
                self._persistent_last_state.get("screenshot_url", "")
                if self._persistent_last_state
                else ""
            ),
            "profile_dir": str(self._resolved_profile_dir()),
            "updated_at": (
                self._persistent_last_state.get("updated_at", "")
                if self._persistent_last_state
                else ""
            ),
        }

    async def open_persistent(self, url: str) -> dict[str, Any]:
        """Launch or reuse a visible persistent browser window for logged-in web chats."""
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise RuntimeError(
                "Playwright is not installed. Run: python -m pip install playwright"
            ) from exc

        safe_url = validate_browser_url(url)
        async with self._persistent_lock:
            page = self._persistent_page
            need_launch = page is None
            if page is not None:
                try:
                    need_launch = page.is_closed()
                except Exception:
                    need_launch = True

            if need_launch:
                await self.close_persistent()
                profile_dir = self._resolved_profile_dir()
                profile_dir.mkdir(parents=True, exist_ok=True)
                self._persistent_pw = await async_playwright().start()

                attempts = [
                    ("msedge", {"channel": "msedge", "headless": False}),
                    ("chrome", {"channel": "chrome", "headless": False}),
                    ("playwright-chromium", {"headless": False}),
                ]
                errors: list[str] = []
                for label, kwargs in attempts:
                    try:
                        self._persistent_context = await self._persistent_pw.chromium.launch_persistent_context(
                            str(profile_dir),
                            viewport={"width": 1280, "height": 860},
                            **kwargs,
                        )
                        self._persistent_engine = label
                        break
                    except Exception as exc:
                        errors.append(f"{label}: {type(exc).__name__}: {exc}")

                if self._persistent_context is None:
                    await self.close_persistent()
                    raise RuntimeError(
                        "Could not launch persistent Edge/Chrome/Chromium window: "
                        + " | ".join(errors)
                    )

                pages = list(getattr(self._persistent_context, "pages", []) or [])
                self._persistent_page = (
                    pages[0] if pages else await self._persistent_context.new_page()
                )
                self._persistent_page.set_default_timeout(15000)

            page = self._persistent_page
            await page.goto(safe_url, wait_until="domcontentloaded", timeout=30000)
            try:
                await page.wait_for_load_state("networkidle", timeout=3000)
            except Exception:
                pass
            title = await page.title()
            snap_name = f"bridge_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.png"
            snap_dir = self._screenshot_dir()
            snap_dir.mkdir(parents=True, exist_ok=True)
            try:
                await page.screenshot(path=str(snap_dir / snap_name), full_page=False)
                snap_url = f"/api/media/files/browser/{snap_name}"
            except Exception:
                snap_name = ""
                snap_url = ""

            self._persistent_last_state = {
                "active": True,
                "engine": self._persistent_engine,
                "url": page.url,
                "title": title,
                "screenshot_file": snap_name,
                "screenshot_url": snap_url,
                "profile_dir": str(self._resolved_profile_dir()),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            return dict(self._persistent_last_state)

    async def prompt_persistent_chat(
        self,
        *,
        prompt: str,
        adapter: Mapping[str, Any],
        timeout_s: float = 120.0,
        gate_detector: Any = None,
        attachment: Mapping[str, str] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Send a prompt to the open persistent web-chat page and stream text increments."""
        async with self._persistent_lock:
            events = stream_page_chat(
                self._persistent_page, prompt=prompt, adapter=adapter,
                timeout_s=timeout_s, gate_detector=gate_detector, attachment=attachment,
            )
            async with aclosing(events):
                async for event in events:
                    yield event

    async def close(self, *, include_persistent: bool = False) -> dict[str, Any]:
        for resource_name in ("_page", "_context", "_browser"):
            res = getattr(self, resource_name, None)
            setattr(self, resource_name, None)
            if res is not None:
                try:
                    await res.close()
                except Exception:
                    pass
        if self._pw is not None:
            pw = self._pw
            self._pw = None
            try:
                await pw.stop()
            except Exception:
                pass
        if include_persistent:
            await self.close_persistent()
        return self.status()
