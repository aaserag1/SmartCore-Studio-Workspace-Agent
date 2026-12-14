"""Run with python tests/check_chat_ui.py after installing app and Playwright dependencies."""
from pathlib import Path
import subprocess

from playwright.sync_api import sync_playwright


def bundle_fixture(entry: str) -> str:
    app = Path(__file__).resolve().parents[1] / "app"
    return subprocess.check_output([
        "node", "-e", """
        const result = require('esbuild').buildSync({
          entryPoints: [process.argv[1]], bundle: true, write: false,
          jsx: 'automatic',
        });
        process.stdout.write(result.outputFiles[0].contents);
        """, entry,
    ], cwd=app).decode()


def check_mcp_panel(page):
    labels = page.evaluate("window.labels")

    def button(key):
        return page.get_by_role("button", name=labels[key], exact=True)

    button("mcpEdit").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_text('$ demo "two words"', exact=True).wait_for()
    button("mcpSave").click()
    dialog.wait_for(state="hidden")
    saved = page.evaluate("window.saved")
    assert saved["previous"] == saved["name"] == "fixture"
    assert saved["config"]["args"] == ["two words"]
    assert saved["config"]["env"] == {"TEST": "a=b"}
    page.locator("button[aria-expanded=false]").click()
    button("mcpTryTool").click()
    button("mcpRun").click()
    page.get_by_text("fixture/echo/example", exact=True).wait_for()
    button("mcpAddServer").click()
    assert button("mcpSave").is_disabled()
    dialog.get_by_role("textbox", name=labels["mcpFieldName"], exact=True).fill("remote")
    dialog.get_by_role("combobox").select_option("http")
    dialog.get_by_role("textbox", name=labels["mcpFieldUrl"], exact=True).fill("https://example.test/mcp")
    button("mcpSave").click()
    dialog.wait_for(state="hidden")
    saved = page.evaluate("window.saved")
    assert saved["previous"] is None and saved["config"]["url"] == "https://example.test/mcp"
    assert "command" not in saved["config"]


def _launch_browser(pw):
    """Launch headless Chrome, falling back to Playwright's bundled Chromium."""
    errors: list[str] = []
    for label, kwargs in (
        ("chrome", {"channel": "chrome", "headless": True}),
        ("playwright-chromium", {"headless": True}),
    ):
        try:
            return pw.chromium.launch(**kwargs)
        except Exception as exc:
            errors.append(f"{label}: {type(exc).__name__}: {exc}")
    raise RuntimeError(
        "Could not launch Chrome or Playwright Chromium: " + " | ".join(errors)
    )


def check_chat():
    bundle = bundle_fixture("tests/chat_fixture.tsx")
    mcp_bundle = bundle_fixture("tests/mcp_fixture.tsx")
    key_bundle = bundle_fixture("tests/key_models_fixture.tsx")
    with sync_playwright() as pw:
        browser = _launch_browser(pw)
        try:
            for direction in ("rtl", "ltr"):
                page = browser.new_page()
                page.set_default_timeout(5000)
                errors = []
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.set_content(f'<html dir="{direction}"><body><div id="root"></div></body></html>')
                page.add_script_tag(content=bundle)
                labels = page.evaluate("window.labels")
                button = page.get_by_role("button", name=labels["approveActionBtn"], exact=True)
                button.wait_for()
                assert page.evaluate("calls") == []
                button.click()
                page.get_by_text("stdout-Astderr-B", exact=True).wait_for()
                page.evaluate("finishApproval()")
                page.get_by_text("Auto reply", exact=True).wait_for()
                page.get_by_text("stdout-A stderr-B", exact=True).wait_for()
                assert page.evaluate("calls") == ["fixture/pc_fixture"]
                assert page.get_by_text(labels["continueWithResultBtn"], exact=True).count() == 0
                search = page.get_by_role("searchbox")
                search.fill("missing chat")
                page.get_by_text(labels["noConversationsMatch"]).wait_for()
                search.fill("fixture")
                page.locator("nav").get_by_text("Fixture chat").wait_for()
                editor = page.locator("textarea")
                editor.fill("/pc")
                page.get_by_role("listbox").get_by_role("option").wait_for()
                editor.press("Tab")
                assert editor.input_value() == "/pc "
                page.get_by_role("button", name=labels["filesLabel"]).click()
                page.get_by_text("demo.ts", exact=True).click()
                assert "@demo.ts" in editor.input_value()
                page.get_by_title(labels["routingTitle"]).click()
                page.get_by_role("dialog").wait_for()
                page.goto("about:blank")
                page.set_content(f'<html dir="{direction}"><body><div id="root"></div></body></html>')
                page.add_script_tag(content=mcp_bundle)
                check_mcp_panel(page)
                page.goto("about:blank")
                page.set_content(f'<html dir="{direction}"><body><div id="root"></div></body></html>')
                page.add_script_tag(content=key_bundle)
                labels = page.evaluate("window.labels")
                try_model = page.get_by_role("button", name=labels["studioTryModel"])
                assert try_model.count() == 0
                page.get_by_placeholder(labels["addKeyPlaceholder"]).fill("fixture-key")
                page.get_by_role("button", name=labels["addKey"], exact=True).click()
                page.get_by_text(labels["keyResult_no_balance"], exact=True).wait_for()
                assert page.evaluate("window.diagnosticGenerated") is False
                page.evaluate("window.diagnosticGenerated = null")
                page.get_by_role("button", name=labels["keyScanAll"], exact=True).click()
                page.wait_for_function("window.diagnosticGenerated === false")
                try_model.click()
                picker = page.get_by_role("combobox", name=labels["modelGroup"])
                assert picker.input_value() == "studio/deepseek/deepseek-chat"
                picker.select_option("studio/auto")
                assert picker.input_value() == "studio/auto"
                picker.select_option("smartcore-free")
                page.get_by_text("42/50", exact=True).wait_for()
                page.get_by_role("button", name=labels["freeOnly"]).click()
                public = page.get_by_role("checkbox", name="Kilo", exact=True)
                assert not public.is_checked()
                public.check()
                editor = page.locator("textarea")
                editor.fill("test optional provider")
                editor.press("Enter")
                page.wait_for_function("window.sent?.free_public_providers?.[0] === 'kilo'")
                assert not public.is_checked()
                consent = page.get_by_role("checkbox", name=labels["freeConsent"])
                assert not consent.is_checked()
                consent.check()
                editor = page.locator("textarea")
                editor.fill("test council")
                editor.press("Enter")
                page.wait_for_function("window.sent?.free_council === true")
                assert page.evaluate("sent.model") == "smartcore-free"
                assert page.evaluate("sent.preferred_provider") is None
                assert not consent.is_checked()
                editor.fill("test ordinary")
                editor.press("Enter")
                page.wait_for_function("window.sent?.free_council === false")
                assert not errors, errors
                print(direction, "OK")
                page.close()
        finally:
            browser.close()


if __name__ == "__main__":
    check_chat()
