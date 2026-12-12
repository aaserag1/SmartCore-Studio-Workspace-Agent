"""Send prompts and images to an open Playwright chat page and stream replies."""

from __future__ import annotations

import asyncio
from base64 import b64decode
from typing import Any, AsyncIterator, Mapping


async def _inspect_persistent_chat(
    page: Any, adapter: Mapping[str, Any]
) -> dict[str, Any]:
    title = await page.title()
    res_selectors = [str(s) for s in (adapter.get("response_selectors") or []) if str(s).strip()]
    stop_selectors = [str(s) for s in (adapter.get("stop_selectors") or []) if str(s).strip()]
    data = await page.evaluate(
        """({ responseSelectors, stopSelectors }) => {
            const bodyText = (document.body && document.body.innerText) ? document.body.innerText : "";
            const hasPassword = Boolean(document.querySelector("input[type='password']"));
            const challengeChecks = [
                "[class*='cf-turnstile']",
                "iframe[src*='challenges.cloudflare.com']",
                "iframe[src*='recaptcha']",
                "iframe[src*='hcaptcha']",
                "#challenge-running",
            ];
            const challengeMarkers = challengeChecks.filter(sel => {
                try { return Boolean(document.querySelector(sel)); } catch { return false; }
            });

            let responses = [];
            for (const sel of responseSelectors) {
                try {
                    const nodes = Array.from(document.querySelectorAll(sel));
                    if (nodes.length > 0) {
                        responses = nodes
                            .map(el => (el.innerText || el.textContent || "").trim())
                            .filter(Boolean);
                        if (responses.length > 0) break;
                    }
                } catch {}
            }

            let generating = false;
            for (const sel of stopSelectors) {
                try {
                    const el = document.querySelector(sel);
                    if (el && el.offsetParent !== null) {
                        generating = true;
                        break;
                    }
                } catch {}
            }

            return {
                url: window.location.href,
                body_text: bodyText.slice(0, 3000),
                has_password_input: hasPassword,
                challenge_markers: challengeMarkers,
                responses,
                generating
            };
        }""",
        {"responseSelectors": res_selectors, "stopSelectors": stop_selectors},
    )
    return {"title": title, **data}


async def stream_page_chat(
    page: Any,
    *,
    prompt: str,
    adapter: Mapping[str, Any],
    timeout_s: float = 120.0,
    gate_detector: Any = None,
    attachment: Mapping[str, str] | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Send a prompt to the open persistent web-chat page and stream text increments."""
    if page is None or page.is_closed():
        yield {
            "type": "error",
            "code": "not_open",
            "message": "Persistent browser chat tab is not open.",
        }
        return

    initial = await _inspect_persistent_chat(page, adapter)
    if gate_detector is not None:
        blocked, reason = gate_detector(
            title=initial.get("title", ""),
            url=initial.get("url", ""),
            body_text=initial.get("body_text", ""),
            has_password_input=bool(initial.get("has_password_input")),
            challenge_markers=initial.get("challenge_markers") or (),
        )
        if blocked:
            yield {"type": "error", "code": "needs_human_action", "message": reason}
            return

    baseline_responses = list(initial.get("responses") or [])
    baseline_count = len(baseline_responses)
    baseline_last = baseline_responses[-1] if baseline_responses else ""
    if initial.get("generating"):
        yield {"type": "error", "code": "busy", "message": "This browser tab is already generating a reply."}
        return

    input_selectors = [
        str(s) for s in (adapter.get("input_selectors") or []) if str(s).strip()
    ]
    input_locator = None
    for sel in input_selectors:
        try:
            loc = page.locator(sel).first
            if await loc.is_visible(timeout=800):
                input_locator = loc
                break
        except Exception:
            continue

    if input_locator is None:
        yield {
            "type": "error",
            "code": "adapter_error",
            "message": "Could not find a visible chat input box on this page. Check site login or update the adapter selectors.",
        }
        return

    try:
        if await input_locator.evaluate("el => (el.isContentEditable ? el.innerText : el.value || '').trim()"):
            raise ValueError("The browser tab has an unsent draft.")
        if attachment:
            await _attach_persistent_image(page, input_locator, adapter, attachment)
        await input_locator.click(timeout=5000)
        try:
            await input_locator.fill(prompt, timeout=5000)
        except Exception:
            await input_locator.evaluate(
                """(el, val) => {
                    if (el.isContentEditable) {
                        el.focus();
                        el.textContent = val;
                    } else {
                        el.value = val;
                    }
                    el.dispatchEvent(new Event('input', { bubbles: true }));
                }""",
                prompt,
            )
    except Exception as exc:
        yield {
            "type": "error",
            "code": "adapter_error",
            "message": f"Failed to type prompt into page: {exc}",
        }
        return

    send_button = None
    for sel in adapter.get("send_selectors") or []:
        try:
            btn = page.locator(str(sel)).first
            if await btn.is_visible(timeout=500) and await btn.is_enabled(timeout=500):
                send_button = btn
                break
        except Exception:
            continue
    if send_button is not None:
        await send_button.click(timeout=3000)
    elif not attachment and adapter.get("submit_on_enter", True):
        await input_locator.press("Enter")
    else:
        yield {
            "type": "error",
            "code": "adapter_error",
            "message": "Could not trigger Send button on this page.",
        }
        return

    emitted = ""
    clock = asyncio.get_running_loop().time
    start_t = quiet_since = clock()
    saw_generating = False
    while clock() - start_t < timeout_s:
        await asyncio.sleep(0.25)
        snap = await _inspect_persistent_chat(page, adapter)
        if gate_detector is not None:
            blocked, reason = gate_detector(
                title=snap.get("title", ""),
                url=snap.get("url", ""),
                body_text=snap.get("body_text", ""),
                has_password_input=bool(snap.get("has_password_input")),
                challenge_markers=snap.get("challenge_markers") or (),
            )
            if blocked:
                yield {"type": "error", "code": "needs_human_action", "message": reason}
                return

        responses = list(snap.get("responses") or [])
        latest = ""
        if len(responses) > baseline_count:
            latest = responses[-1]
        elif responses and responses[-1] != baseline_last and responses[-1] not in baseline_responses:
            latest = responses[-1]
            if baseline_last and latest.startswith(baseline_last + "\n"):
                latest = latest[len(baseline_last):].strip()

        if snap.get("generating"):
            saw_generating = True
            quiet_since = clock()
        if latest and latest != emitted:
            quiet_since = clock()
            if latest.startswith(emitted):
                yield {"type": "delta", "content": latest[len(emitted):]}
            else:
                yield {"type": "replace", "content": latest}
            emitted = latest
        elif latest and not snap.get("generating") and clock() - quiet_since >= (1.2 if saw_generating else 3):
            yield {"type": "done", "content": emitted}
            return

    yield {
        "type": "error",
        "code": "timeout",
        "message": "The persistent browser did not finish its reply before timeout.",
    }


async def _attach_persistent_image(page: Any, composer: Any, adapter: Mapping[str, Any], attachment: Mapping[str, str]) -> None:
    selectors = adapter.get("attachment_input_selectors") or ()

    async def locate_input() -> Any:
        for selector in selectors:
            field = page.locator(selector).and_(page.locator("input[type='file']:not([disabled])"))
            if await field.count() == 1:
                return field
        field = page.locator("input[type='file'][accept*='image/' i]:not([disabled]), input[type='file'][accept*='.png' i]:not([disabled])")
        if await field.count() == 1:
            return field
        local = composer.locator("xpath=ancestor::form[1]").locator("input[type='file']:not([disabled]):not([accept])")
        return local if await local.count() == 1 else None

    field = await locate_input()
    if field is None:
        for selector in adapter.get("attachment_button_selectors") or ():
            button = page.locator(selector).first
            if await button.is_visible():
                await button.click(timeout=2000)
                for _ in range(20):
                    field = await locate_input()
                    if field is not None:
                        break
                    await asyncio.sleep(0.1)
                break
    if field is None:
        raise ValueError("This tab has no usable image upload input. Configure the attachment selectors or use a vision API model.")
    await field.set_input_files({
        "name": "smartcore-screen.png",
        "mimeType": "image/png",
        "buffer": b64decode(attachment["base64"], validate=True),
    }, timeout=5000)
    ready = adapter.get("attachment_ready_selectors") or ()
    if ready:
        await page.locator(", ".join(ready)).first.wait_for(state="visible", timeout=10000)
    else:
        await asyncio.sleep(0.5)
