"""Built-in site adapters and login/challenge detection for web chat."""

from __future__ import annotations

from typing import Any, Mapping
from urllib.parse import urlparse

DEFAULT_WEB_ADAPTERS: dict[str, dict[str, Any]] = {
    "deepseek": {
        "id": "deepseek",
        "name": "DeepSeek Web",
        "url": "https://chat.deepseek.com",
        "host_patterns": ["chat.deepseek.com"],
        "input_selectors": [
            "textarea#chat-input",
            "textarea[placeholder*='DeepSeek' i]",
            "textarea",
            "[contenteditable='true'][role='textbox']",
        ],
        "send_selectors": [
            "button[aria-label*='Send' i]",
            "[role='button'][aria-label*='Send' i]",
            "[role='button'][aria-label*='إرسال']",
            "button[type='submit']",
            "div[role='button'][aria-disabled='false']:has(svg)",
        ],
        "response_selectors": [
            "[data-message-author-role='assistant'] .ds-markdown",
            "[data-testid='assistant-message'] .ds-markdown",
            ".ds-markdown",
            "[data-testid='assistant-message']",
            ".fbb737a4",
        ],
        "stop_selectors": [
            "[aria-label*='Stop' i]",
            "[role='button'][title*='Stop' i]",
            "[aria-label*='إيقاف']",
        ],
        "error_selectors": [
            "[role='alert']",
            "[data-testid*='error' i]",
            ".ds-toast",
            ".ds-notification",
        ],
        "submit_on_enter": True,
        "builtin": True,
    },
    "gemini": {
        "id": "gemini",
        "name": "Gemini Web",
        "url": "https://gemini.google.com/app",
        "host_patterns": ["gemini.google.com"],
        "input_selectors": [
            "rich-textarea div.ql-editor[contenteditable='true']",
            "rich-textarea div[contenteditable='true']",
            "div[contenteditable='true'][role='textbox']",
            "div[contenteditable='true'][aria-label*='prompt' i]",
            "textarea",
            "[contenteditable='true']",
        ],
        "send_selectors": [
            "button.send-button",
            "div.send-button-container button",
            "button[aria-label*='إرسال']",
            "button[aria-label*='Send' i]",
            "button[mattooltip*='إرسال']",
            "button[mattooltip*='Send' i]",
        ],
        "response_selectors": [
            "model-response message-content .markdown",
            "model-response message-content",
            "[id^='model-response-message-content']",
            "response-container message-content",
            ".markdown-main-panel",
            "model-response .model-response-text",
            "message-content .markdown",
            "message-content",
        ],
        "stop_selectors": [
            "button[aria-label*='إيقاف']",
            "button[aria-label*='Stop' i]",
            "button.send-button.stop",
            "mat-icon[fonticon='stop']",
        ],
        "error_selectors": [
            "message-content .error",
            "model-response .error",
            "[role='alert']",
            "[data-testid*='error' i]",
            ".mat-mdc-snack-bar-container",
        ],
        "submit_on_enter": True,
        "builtin": True,
    },
    "chatgpt": {
        "id": "chatgpt",
        "name": "ChatGPT Web",
        "url": "https://chatgpt.com",
        "host_patterns": ["chatgpt.com", "chat.openai.com"],
        "input_selectors": [
            "div[contenteditable='true']#prompt-textarea",
            "#prompt-textarea",
            "form [contenteditable='true'][role='textbox']",
            "textarea[data-id='root']",
            "textarea",
        ],
        "send_selectors": [
            "button[data-testid='send-button']",
            "button#composer-submit-button:not([data-testid='stop-button']):not([aria-label*='Stop' i]):not([aria-label*='إيقاف'])",
            "form button[aria-label*='إرسال']",
            "button[aria-label*='Send' i]",
        ],
        "response_selectors": [
            "[data-chatgpt-assistant-response] [data-markdown-text-style='assistant-message']",
            "[data-chatgpt-assistant-response] [data-response-body]",
            "[data-message-author-role='assistant'] .markdown",
            "[data-turn='assistant'] [data-message-author-role='assistant']",
            "[data-turn='assistant'] .markdown",
            "[data-message-author-role='assistant']",
            "[data-turn='assistant']",
            "[data-chatgpt-assistant-response]",
        ],
        "error_selectors": [
            "[data-testid='conversation-error']",
            "[data-testid='regenerate-error']",
            "main [role='alert']",
        ],
        "stop_selectors": [
            "button[data-testid='stop-button']",
            "button#composer-submit-button[aria-label*='Stop' i]",
            "button#composer-submit-button[aria-label*='إيقاف']",
        ],
        "submit_on_enter": True,
        "builtin": True,
    },
    "claude": {
        "id": "claude",
        "name": "Claude Web",
        "url": "https://claude.ai/new",
        "host_patterns": ["claude.ai"],
        "input_selectors": [
            "div[contenteditable='true'].ProseMirror",
            "fieldset div[contenteditable='true']",
            "textarea",
        ],
        "send_selectors": [
            "button[aria-label*='Send' i]",
            "fieldset button[type='button']:not([disabled])",
        ],
        "response_selectors": [
            ".font-claude-response",
            "[data-is-streaming] .font-claude-message",
            ".font-claude-message",
        ],
        "stop_selectors": [
            "button[aria-label*='Stop' i]",
            "[data-is-streaming='true']",
        ],
        "error_selectors": [
            "[data-testid='chat-error']",
            "[role='alert']",
            "[data-testid*='error' i]",
            "[class*='toast' i]",
        ],
        "submit_on_enter": True,
        "builtin": True,
    },
    "qwen": {
        "id": "qwen",
        "name": "Qwen Chat",
        "url": "https://chat.qwen.ai",
        "host_patterns": ["chat.qwen.ai", "qianwen.aliyun.com"],
        "input_selectors": [
            "textarea#chat-input",
            "textarea[placeholder*='Ask' i]",
            "textarea",
            "[contenteditable='true']",
        ],
        "send_selectors": [
            "button[id*='send' i]",
            "button[aria-label*='Send' i]",
            "button[type='submit']",
        ],
        "response_selectors": [
            ".qwen-markdown",
            "[class*='assistant' i] .markdown",
            ".markdown-body",
        ],
        "stop_selectors": [
            "button[aria-label*='Stop' i]",
            "[class*='stop' i]",
        ],
        "error_selectors": [
            "[role='alert']",
            "[data-testid*='error' i]",
            ".ant-message-error",
            ".ant-alert-error",
            "[class*='error-message' i]",
        ],
        "submit_on_enter": True,
        "builtin": True,
    },
    "huggingchat": {
        "id": "huggingchat",
        "name": "HuggingChat",
        "url": "https://huggingface.co/chat",
        "host_patterns": ["huggingface.co/chat"],
        "input_selectors": [
            "textarea[placeholder*='Ask anything' i]",
            "textarea",
        ],
        "send_selectors": [
            "button[type='submit']",
            "button[name='submit']",
        ],
        "response_selectors": [
            "[data-message-role='assistant'] .prose",
            ".prose",
        ],
        "stop_selectors": [
            "button:has-text('Stop generating')",
        ],
        "error_selectors": [
            "[role='alert']",
            "[data-testid*='error' i]",
            "[class*='error' i][role='status']",
            ".text-red-500",
        ],
        "submit_on_enter": True,
        "builtin": True,
    },
    "custom": {
        "id": "custom",
        "name": "Generic Web Chat",
        "url": "https://example.com",
        "host_patterns": [],
        "input_selectors": [
            "textarea:not([disabled])",
            "[contenteditable='true'][role='textbox']",
            "div[contenteditable='true']",
            "input[type='text']",
        ],
        "send_selectors": [
            "button[data-testid*='send' i]",
            "button[aria-label*='Send' i]",
            "button[type='submit']",
        ],
        "response_selectors": [
            "[data-message-author-role='assistant']",
            "[data-message-role='assistant']",
            "[data-role='assistant']",
            "[data-author='assistant']",
            "[data-testid='assistant-message']",
            "[data-turn='assistant']",
            ".assistant-message",
            ".message.assistant",
        ],
        "stop_selectors": [
            "button[data-testid='stop-button']",
            "button[aria-label*='Stop' i]",
        ],
        "error_selectors": [
            "[role='alert']",
            "[data-testid*='error' i]",
            "[aria-live='assertive']",
            ".error-message",
        ],
        "submit_on_enter": True,
        "builtin": True,
    },
}

_CHALLENGE_PHRASES = (
    "verify you are human",
    "verify that you are human",
    "checking your browser before accessing",
    "human verification",
    "complete the security check",
    "confirm you're not a robot",
    "i am not a robot",
    "attention required! | cloudflare",
)

_LOGIN_URL_HINTS = (
    "/login",
    "/signin",
    "/sign-in",
    "/auth/",
    "accounts.google.com/",
)


def detect_site_adapter_id(
    url: str,
    adapters: Mapping[str, Mapping[str, Any]] | None = None,
) -> str:
    """Identify the best matching adapter id for a given tab URL."""
    registry = adapters or DEFAULT_WEB_ADAPTERS
    lower_url = url.strip().lower()
    if not lower_url:
        return "custom"
    parsed = urlparse(lower_url if "://" in lower_url else f"https://{lower_url}")
    host = parsed.hostname or ""
    for adapter_id, spec in registry.items():
        if adapter_id == "custom":
            continue
        patterns = spec.get("host_patterns") or []
        for pattern in patterns:
            pat = str(pattern).strip().lower()
            if not pat:
                continue
            match = urlparse(pat if "://" in pat else f"https://{pat}")
            domain = (match.hostname or "").removeprefix("*.")
            prefix = match.path.rstrip("/")
            if domain and (host == domain or host.endswith("." + domain)) and (
                not prefix or parsed.path == prefix or parsed.path.startswith(prefix + "/")
            ):
                return str(adapter_id)
    return "custom"


def detect_human_gate(
    *,
    title: str = "",
    url: str = "",
    body_text: str = "",
    has_password_input: bool = False,
    challenge_markers: list[str] | tuple[str, ...] = (),
) -> tuple[bool, str]:
    """Detect login walls or human verification gates so automation pauses for the user."""
    if challenge_markers:
        return (
            True,
            "Human verification / anti-bot check detected ("
            + ", ".join(str(m) for m in challenge_markers[:3])
            + "). Complete verification directly in the browser window and retry.",
        )

    lowered_title = title.strip().lower()
    lowered_body = body_text[:2500].strip().lower()
    combined = f"{lowered_title}\n{lowered_body}"
    if lowered_title.startswith("just a moment") or (
        "just a moment" in combined and len(lowered_body) < 700
    ):
        return (
            True,
            "Human verification gate detected ('just a moment'). Complete it directly in the browser window and retry.",
        )
    for phrase in _CHALLENGE_PHRASES:
        if phrase in combined:
            return (
                True,
                f"Human verification gate detected ({phrase!r}). Complete it directly in the browser window and retry.",
            )

    if has_password_input:
        return (
            True,
            "Sign-in form detected in this browser tab. Log in directly in the browser window and retry.",
        )

    lowered_url = url.strip().lower()
    if any(hint in lowered_url for hint in _LOGIN_URL_HINTS) and (
        "sign in" in combined or "log in" in combined or "continue with" in combined
    ):
        return (
            True,
            "Authentication page detected. Sign in directly inside your browser tab first.",
        )

    return False, ""
