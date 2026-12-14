import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";
import { detectSiteId } from "../extension/site_detection.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const BRIDGE_SCRIPT_PATH = path.resolve(__dirname, "..", "extension", "bridge_content.js");
const BRIDGE_SOURCE = fs.readFileSync(BRIDGE_SCRIPT_PATH, "utf8");

function matchesSingleSelector(el, rawSelector) {
  const sel = rawSelector.trim();
  if (!sel || !el || el.nodeType !== 1) return false;
  if (sel === "*") return true;

  let rest = sel;
  let requiredTag = null;
  const tagMatch = /^([a-z0-9_-]+)/i.exec(rest);
  if (tagMatch) {
    requiredTag = tagMatch[1].toUpperCase();
    rest = rest.slice(tagMatch[0].length);
  }
  if (requiredTag && el.tagName !== requiredTag) return false;

  while (rest.length > 0) {
    if (rest.startsWith("#")) {
      const m = /^#([a-z0-9_-]+)/i.exec(rest);
      if (!m || el.id !== m[1]) return false;
      rest = rest.slice(m[0].length);
    } else if (rest.startsWith(".")) {
      const m = /^\.([a-z0-9_-]+)/i.exec(rest);
      const classes = String(el.className || "").split(/\s+/).filter(Boolean);
      if (!m || !classes.includes(m[1])) return false;
      rest = rest.slice(m[0].length);
    } else if (rest.startsWith(":not(")) {
      const end = rest.indexOf(")");
      if (end === -1) return false;
      const inner = rest.slice(5, end);
      if (inner === "[disabled]" && el.disabled) return false;
      rest = rest.slice(end + 1);
    } else if (rest.startsWith("[")) {
      const end = rest.indexOf("]");
      if (end === -1) return false;
      const expr = rest.slice(1, end).trim();
      rest = rest.slice(end + 1);
      const opMatch = /^([a-z0-9_-]+)\s*(\*=|\$=|\^=|=)?\s*(?:'([^']*)'|"([^"]*)")?(?:\s+i)?$/i.exec(expr);
      if (!opMatch) return false;
      const attrName = opMatch[1];
      const op = opMatch[2];
      const expected = opMatch[3] ?? opMatch[4] ?? "";
      const caseInsensitive = /\s+i$/i.test(expr);
      const actualRaw = attrName === "class" ? el.className : el.getAttribute(attrName);
      if (actualRaw == null) return false;
      const actual = caseInsensitive ? String(actualRaw).toLowerCase() : String(actualRaw);
      const target = caseInsensitive ? expected.toLowerCase() : expected;
      if (!op) {
        if (actual === "" && attrName === "disabled" && !el.disabled) return false;
      } else if (op === "=") {
        if (actual !== target) return false;
      } else if (op === "*=") {
        if (!actual.includes(target)) return false;
      } else if (op === "$=") {
        if (!actual.endsWith(target)) return false;
      } else if (op === "^=") {
        if (!actual.startsWith(target)) return false;
      }
    } else {
      return false;
    }
  }
  return true;
}

function matchesSelector(el, selector) {
  return String(selector)
    .split(",")
    .some((part) => {
      const tokens = part.trim().split(/\s+/).filter(Boolean);
      if (!tokens.length) return false;
      if (!matchesSingleSelector(el, tokens[tokens.length - 1])) return false;
      let cursor = el.parentElement;
      for (let i = tokens.length - 2; i >= 0; i--) {
        while (cursor && !matchesSingleSelector(cursor, tokens[i])) {
          cursor = cursor.parentElement;
        }
        if (!cursor) return false;
        cursor = cursor.parentElement;
      }
      return true;
    });
}

class MockElement {
  constructor(tagName, attrs = {}, opts = {}) {
    this.nodeType = 1;
    this.tagName = tagName.toUpperCase();
    this.attrs = { ...attrs };
    this.id = attrs.id || "";
    this.className = attrs.class || "";
    this.disabled = Boolean(opts.disabled);
    this.visible = opts.visible !== false;
    this.isConnected = opts.isConnected !== false;
    this.isContentEditable = attrs.contenteditable === "true" || Boolean(opts.isContentEditable);
    this.value = opts.value ?? "";
    this.innerText = opts.innerText ?? "";
    this.textContent = opts.textContent ?? opts.innerText ?? "";
    this.children = [];
    this.parentElement = null;
    this.shadowRoot = opts.shadowRoot || null;
    this.events = [];
    this.onClick = opts.onClick || null;
  }

  appendChild(child) {
    child.parentElement = this;
    this.children.push(child);
    return child;
  }

  getAttribute(name) {
    if (name === "id") return this.id || null;
    if (name === "class") return this.className || null;
    if (name === "disabled") return this.disabled ? "" : null;
    return Object.prototype.hasOwnProperty.call(this.attrs, name) ? String(this.attrs[name]) : null;
  }

  matches(selector) {
    return matchesSelector(this, selector);
  }

  closest(selector) {
    let cur = this;
    while (cur) {
      if (matchesSelector(cur, selector)) return cur;
      cur = cur.parentElement;
    }
    return null;
  }

  contains(node) {
    let cur = node;
    while (cur) {
      if (cur === this) return true;
      cur = cur.parentElement;
    }
    return false;
  }

  querySelectorAll(selector) {
    const out = [];
    const visit = (node) => {
      for (const child of node.children) {
        if (matchesSelector(child, selector)) out.push(child);
        visit(child);
      }
    };
    visit(this);
    return out;
  }

  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }

  getBoundingClientRect() {
    return this.visible ? { top: 20, width: 320, height: 48 } : { top: 0, width: 0, height: 0 };
  }

  focus() {}

  click() {
    this.events.push("click");
    if (typeof this.onClick === "function") this.onClick(this);
  }

  dispatchEvent(ev) {
    this.events.push(ev?.type || "event");
    return true;
  }

  scrollIntoView() {}
}

function createBridgeHarness({
  url = "https://chatgpt.com/c/test",
  title = "ChatGPT",
  bodyText = "",
  virtualClock = false,
} = {}) {
  const root = new MockElement("BODY", {}, { innerText: bodyText });
  const parsed = new URL(url);
  const listeners = [];
  const sentMessages = [];

  let nowMs = 1_700_000_000_000;
  let nextTimerId = 1;
  const timers = new Map();

  class FakeDate extends Date {
    constructor(...args) {
      super(...(args.length ? args : [nowMs]));
    }
    static now() {
      return nowMs;
    }
  }

  const fakeSetTimeout = (fn, ms = 0) => {
    const id = nextTimerId++;
    if (virtualClock) {
      timers.set(id, { fn, at: nowMs + Math.max(0, Number(ms) || 0) });
      return id;
    }
    const real = setTimeout(fn, ms);
    timers.set(id, real);
    return id;
  };

  const fakeClearTimeout = (id) => {
    if (!timers.has(id)) return;
    const entry = timers.get(id);
    timers.delete(id);
    if (!virtualClock) clearTimeout(entry);
  };

  async function advanceClock(ms) {
    await flushMicrotasks();
    const target = nowMs + ms;
    while (true) {
      let nextId = null;
      let nextTimer = null;
      for (const [id, entry] of timers.entries()) {
        if (entry.at <= target && (!nextTimer || entry.at < nextTimer.at)) {
          nextId = id;
          nextTimer = entry;
        }
      }
      if (!nextTimer) break;
      timers.delete(nextId);
      nowMs = nextTimer.at;
      nextTimer.fn();
      await flushMicrotasks();
    }
    nowMs = target;
    await flushMicrotasks();
  }

  class MockHTMLTextAreaElement {}
  class MockHTMLInputElement {}
  class MockEvent {
    constructor(type, init = {}) {
      this.type = type;
      Object.assign(this, init);
    }
  }

  const documentObj = {
    title,
    body: root,
    querySelectorAll: (selector) => root.querySelectorAll(selector),
    querySelector: (selector) => root.querySelector(selector),
    createRange: () => ({ selectNodeContents() {} }),
    execCommand: () => false,
  };

  const windowObj = {
    location: { origin: parsed.origin, href: url },
    innerHeight: 900,
    getComputedStyle: (el) => (el?.visible === false ? { display: "none", visibility: "hidden", opacity: "0" } : { display: "block", visibility: "visible", opacity: "1" }),
    getSelection: () => null,
  };

  const context = vm.createContext({
    window: windowObj,
    document: documentObj,
    chrome: {
      runtime: {
        onMessage: {
          addListener: (fn) => listeners.push(fn),
        },
        sendMessage: (payload) => {
          sentMessages.push(payload);
          return Promise.resolve();
        },
      },
    },
    HTMLTextAreaElement: MockHTMLTextAreaElement,
    HTMLInputElement: MockHTMLInputElement,
    Event: MockEvent,
    InputEvent: MockEvent,
    KeyboardEvent: MockEvent,
    AbortController,
    URL,
    Set,
    Map,
    Promise,
    Date: virtualClock ? FakeDate : Date,
    Math,
    JSON,
    RegExp,
    Error,
    Array,
    Object,
    Number,
    String,
    Boolean,
    setTimeout: fakeSetTimeout,
    clearTimeout: fakeClearTimeout,
    atob: (b64) => Buffer.from(b64, "base64").toString("binary"),
    File,
    DataTransfer: class {},
  });

  vm.runInContext(BRIDGE_SOURCE, context, { filename: BRIDGE_SCRIPT_PATH });
  assert.equal(listeners.length, 1);

  return {
    root,
    document: documentObj,
    window: windowObj,
    listeners,
    sentMessages,
    advanceClock,
    sendRuntimeMessage: (message) => {
      let response;
      listeners[0](message, {}, (res) => {
        response = res;
      });
      return response;
    },
    reinject: () => vm.runInContext(BRIDGE_SOURCE, context, { filename: BRIDGE_SCRIPT_PATH }),
  };
}

async function flushMicrotasks(turns = 6) {
  for (let i = 0; i < turns; i++) {
    await Promise.resolve();
  }
}

test("site_detection maps supported AI chat domains and safely falls back to custom", () => {
  assert.equal(detectSiteId("https://chat.deepseek.com/a/chat"), "deepseek");
  assert.equal(detectSiteId("https://gemini.google.com/app"), "gemini");
  assert.equal(detectSiteId("https://chatgpt.com/c/123"), "chatgpt");
  assert.equal(detectSiteId("https://chat.openai.com/"), "chatgpt");
  assert.equal(detectSiteId("https://sub.chatgpt.com/chat"), "chatgpt");
  assert.equal(detectSiteId("https://claude.ai/new"), "claude");
  assert.equal(detectSiteId("https://chat.qwen.ai/"), "qwen");
  assert.equal(detectSiteId("https://qianwen.aliyun.com/"), "qwen");
  assert.equal(detectSiteId("https://huggingface.co/chat"), "huggingchat");
  assert.equal(detectSiteId("https://huggingface.co/chat/abc"), "huggingchat");
  assert.equal(detectSiteId("https://huggingface.co/models"), "custom");
  assert.equal(detectSiteId("chrome://extensions"), "custom");
  assert.equal(detectSiteId("file:///etc/passwd"), "custom");
  assert.equal(detectSiteId("not-a-valid-url"), "custom");
});

test("bridge_content rejects origin mismatches with structured [diag: ...] metadata and guards double injection", async () => {
  const harness = createBridgeHarness({ url: "https://chat.openai.com/c/1" });
  harness.reinject();
  assert.equal(harness.listeners.length, 1);

  const started = harness.sendRuntimeMessage({
    type: "bridge_run_prompt",
    request_id: "req-origin",
    tab_url: "https://claude.ai/new",
    adapter: { id: "chatgpt" },
    prompt: "hello",
  });
  assert.deepEqual(structuredClone(started), { started: true });

  await flushMicrotasks();
  assert.equal(harness.sentMessages.length, 1);
  const err = harness.sentMessages[0];
  assert.equal(err.type, "prompt_error");
  assert.equal(err.request_id, "req-origin");
  assert.equal(err.diagnostics.stage, "preflight");
  assert.equal(err.diagnostics.reject_reason, "origin_mismatch");
  assert.match(err.message, /\[diag: stage=preflight adapter=chatgpt reason=origin_mismatch /);
});

test("bridge_content reports input_not_found with probe counts in [diag: ...]", async () => {
  const harness = createBridgeHarness({ url: "https://chat.deepseek.com/" });
  const hiddenTextarea = new MockElement("TEXTAREA", {}, { visible: false });
  harness.root.appendChild(hiddenTextarea);

  const started = harness.sendRuntimeMessage({
    type: "bridge_run_prompt",
    request_id: "req-no-input",
    tab_url: "https://chat.deepseek.com/",
    adapter: {
      id: "deepseek",
      input_selectors: ["textarea"],
      send_selectors: ["button.send"],
      response_selectors: [".reply"],
    },
    prompt: "hello",
  });
  assert.deepEqual(structuredClone(started), { started: true });

  await flushMicrotasks();
  const err = harness.sentMessages.find((m) => m.type === "prompt_error");
  assert.ok(err);
  assert.equal(err.diagnostics.reject_reason, "input_not_found");
  assert.equal(err.diagnostics.probes.input.total, 1);
  assert.equal(err.diagnostics.probes.input.visible, 0);
  assert.match(
    err.message,
    /\[diag: stage=preflight adapter=deepseek reason=input_not_found submit=none gen=0 reply=0 confirmed=0 in=0\/1 send=0\/0 resp=0\/0 err=0 /,
  );
});

test("bridge_content detects cf-turnstile and Just a moment human gates", async () => {
  const turnstileHarness = createBridgeHarness({ url: "https://chatgpt.com/" });
  turnstileHarness.root.appendChild(new MockElement("DIV", { class: "cf-turnstile" }, { visible: true }));

  turnstileHarness.sendRuntimeMessage({
    type: "bridge_run_prompt",
    request_id: "req-turnstile",
    adapter: { id: "chatgpt" },
    prompt: "hello",
  });
  await flushMicrotasks();
  assert.equal(turnstileHarness.sentMessages[0].type, "prompt_needs_human");
  assert.match(turnstileHarness.sentMessages[0].message, /Human verification/i);

  const cfHarness = createBridgeHarness({
    url: "https://claude.ai/new",
    title: "Just a moment...",
    bodyText: "Checking your browser",
  });
  cfHarness.sendRuntimeMessage({
    type: "bridge_run_prompt",
    request_id: "req-cf",
    adapter: { id: "claude" },
    prompt: "hello",
  });
  await flushMicrotasks();
  assert.equal(cfHarness.sentMessages[0].type, "prompt_needs_human");
  assert.match(cfHarness.sentMessages[0].message, /Cloudflare challenge detected/i);
});

test("bridge_content strips code chrome, extracts complete tool JSON, enforces active-request guard, and completes on quiet window", async () => {
  const harness = createBridgeHarness({
    url: "https://chat.deepseek.com/",
    virtualClock: true,
  });

  const form = new MockElement("FORM");
  const textarea = new MockElement("TEXTAREA", { id: "chat-input" });
  const rawJson = '{\n  "tool": "read_file",\n  "path": "src\\\\app.ts"\n}';
  const sendBtn = new MockElement(
    "BUTTON",
    { class: "send-btn" },
    {
      onClick: () => {
        textarea.value = "";
        const reply = new MockElement(
          "DIV",
          { class: "assistant-reply" },
          { innerText: `json\nCopy code\n${rawJson}` },
        );
        const pre = new MockElement("PRE", {}, { innerText: rawJson });
        const code = new MockElement("CODE", { class: "language-json" }, { textContent: rawJson });
        pre.appendChild(code);
        reply.appendChild(pre);
        harness.root.appendChild(reply);
      },
    },
  );
  form.appendChild(textarea);
  form.appendChild(sendBtn);
  harness.root.appendChild(form);

  const first = harness.sendRuntimeMessage({
    type: "bridge_run_prompt",
    request_id: "req-json",
    tab_url: "https://chat.deepseek.com/",
    adapter: {
      id: "deepseek",
      input_selectors: ["textarea#chat-input"],
      send_selectors: ["button.send-btn"],
      response_selectors: [".assistant-reply"],
      stop_selectors: ["button.stop-btn"],
    },
    prompt: "ALWAYS reply with exactly ONE valid JSON object\nRead src/app.ts",
    timeout_ms: 15000,
  });
  assert.deepEqual(structuredClone(first), { started: true });

  // Concurrent request in the same tab must be rejected cleanly.
  const second = harness.sendRuntimeMessage({
    type: "bridge_run_prompt",
    request_id: "req-dup",
    adapter: { id: "deepseek" },
    prompt: "duplicate",
  });
  assert.equal(second.started, false);
  assert.match(second.message, /already active/i);

  // Advance past submit debounce (150ms), wake poll loop early via bridge_tick,
  // then advance past quiet completion threshold (3000ms without stop indicator).
  await harness.advanceClock(300);
  harness.sendRuntimeMessage({ type: "bridge_tick", request_id: "req-json" });
  await flushMicrotasks();
  await harness.advanceClock(3500);

  const delta = harness.sentMessages.find((m) => m.type === "prompt_delta");
  const done = harness.sentMessages.find((m) => m.type === "prompt_done");
  assert.ok(delta, `Expected prompt_delta, got ${JSON.stringify(harness.sentMessages)}`);
  assert.equal(delta.content, rawJson);
  assert.ok(done, `Expected prompt_done, got ${JSON.stringify(harness.sentMessages)}`);
  assert.equal(done.content, rawJson);
  assert.deepEqual(JSON.parse(done.content), { tool: "read_file", path: "src\\app.ts" });
});

const BACKGROUND_SCRIPT_PATH = path.resolve(__dirname, "..", "extension", "background.js");
const SIDEPANEL_SCRIPT_PATH = path.resolve(__dirname, "..", "extension", "sidepanel.js");
const BACKGROUND_SOURCE = fs
  .readFileSync(BACKGROUND_SCRIPT_PATH, "utf8")
  .replace(/^\s*import\s+\{\s*detectSiteId\s*\}\s+from\s+["']\.\/site_detection\.js["'];?\r?\n?/, "");
const SIDEPANEL_SOURCE = fs
  .readFileSync(SIDEPANEL_SCRIPT_PATH, "utf8")
  .replace(/^\s*import\s+\{\s*detectSiteId\s*\}\s+from\s+["']\.\/site_detection\.js["'];?\r?\n?/, "");

function createBackgroundHarness({ initialStorage = {}, tabs = [], tabSendMessage } = {}) {
  const storageData = structuredClone(initialStorage);
  const runtimeListeners = [];
  const runtimeMessages = [];
  const alarmListeners = [];
  const sidePanelOpens = [];
  const tabMessages = [];
  const sockets = [];
  let nextTimerId = 1;
  const timers = new Map();

  class FakeWebSocket {
    static CONNECTING = 0;
    static OPEN = 1;
    static CLOSING = 2;
    static CLOSED = 3;

    constructor(url) {
      this.url = url;
      this.readyState = FakeWebSocket.CONNECTING;
      this.sent = [];
      this.onopen = null;
      this.onmessage = null;
      this.onclose = null;
      this.onerror = null;
      sockets.push(this);
    }

    open() {
      this.readyState = FakeWebSocket.OPEN;
      this.onopen?.();
    }

    receive(payload) {
      return this.onmessage?.({ data: typeof payload === "string" ? payload : JSON.stringify(payload) });
    }

    send(data) {
      this.sent.push(JSON.parse(data));
    }

    close(code = 1000) {
      this.readyState = FakeWebSocket.CLOSED;
      this.onclose?.({ code });
    }
  }

  const fakeSetTimeout = (fn) => {
    const id = nextTimerId++;
    timers.set(id, fn);
    return id;
  };
  const fakeClearTimeout = (id) => {
    timers.delete(id);
  };

  const chromeObj = {
    storage: {
      local: {
        get: async (keys) => {
          const list = Array.isArray(keys) ? keys : [keys];
          const out = {};
          for (const k of list) {
            if (Object.prototype.hasOwnProperty.call(storageData, k)) out[k] = structuredClone(storageData[k]);
          }
          return out;
        },
        set: async (patch) => {
          Object.assign(storageData, structuredClone(patch));
        },
        remove: async (key) => {
          delete storageData[key];
        },
      },
    },
    tabs: {
      query: async () => structuredClone(tabs),
      get: async (tabId) => {
        const found = tabs.find((t) => t.id === tabId);
        if (!found) throw new Error(`Tab ${tabId} not found`);
        return structuredClone(found);
      },
      sendMessage: async (tabId, payload, opts) => {
        tabMessages.push({ tabId, payload, opts });
        if (tabSendMessage) return tabSendMessage(tabId, payload, opts);
        return { started: true };
      },
      onActivated: { addListener: () => {} },
      onUpdated: { addListener: () => {} },
      onRemoved: { addListener: () => {} },
    },
    windows: {
      WINDOW_ID_NONE: -1,
      getLastFocused: async () => ({ id: 1 }),
      onFocusChanged: { addListener: () => {} },
    },
    scripting: {
      executeScript: async () => {},
    },
    alarms: {
      create: () => {},
      onAlarm: { addListener: (fn) => alarmListeners.push(fn) },
    },
    contextMenus: {
      removeAll: (cb) => cb?.(),
      create: () => {},
      onClicked: { addListener: () => {} },
    },
    sidePanel: {
      setPanelBehavior: async () => {},
      open: async (opts) => {
        sidePanelOpens.push(opts);
      },
    },
    runtime: {
      onInstalled: { addListener: () => {} },
      onStartup: { addListener: () => {} },
      onConnect: { addListener: () => {} },
      onMessage: { addListener: (fn) => runtimeListeners.push(fn) },
      sendMessage: async (msg) => {
        runtimeMessages.push(msg);
      },
    },
  };

  const context = vm.createContext({
    detectSiteId,
    chrome: chromeObj,
    WebSocket: FakeWebSocket,
    fetch: async () => {
      throw new Error("Unexpected network fetch in background test");
    },
    setTimeout: fakeSetTimeout,
    clearTimeout: fakeClearTimeout,
    setInterval: fakeSetTimeout,
    clearInterval: fakeClearTimeout,
    URL,
    Set,
    Map,
    Promise,
    Date,
    JSON,
    RegExp,
    Error,
    Array,
    Object,
    Number,
    String,
    Boolean,
    AbortController,
    TextDecoder,
    console,
  });

  vm.runInContext(BACKGROUND_SOURCE, context, { filename: BACKGROUND_SCRIPT_PATH });

  const dispatchRuntimeMessage = (message, sender = {}) =>
    new Promise((resolve) => {
      let resolved = false;
      const keepOpen = runtimeListeners[0](message, sender, (res) => {
        resolved = true;
        resolve(res);
      });
      if (!keepOpen && !resolved) resolve(undefined);
    });

  return {
    storageData,
    runtimeMessages,
    alarmListeners,
    sidePanelOpens,
    tabMessages,
    sockets,
    timers,
    dispatchRuntimeMessage,
  };
}

test("background.js manages pairing, tab attach/enable updates, and 4401 auth rejection", async () => {
  const harness = createBackgroundHarness({
    tabs: [
      { id: 12, title: "ChatGPT", url: "https://chatgpt.com/c/1", active: true, windowId: 1 },
      { id: 99, title: "Settings", url: "chrome://settings", active: false, windowId: 1 },
    ],
  });
  await flushMicrotasks();

  // Without pairingToken, no socket opens and state reports missing token
  assert.equal(harness.sockets.length, 0);
  const initialState = harness.runtimeMessages.find((m) => m.type === "bridge_ws_state");
  assert.equal(initialState.connected, false);
  assert.match(initialState.error, /Pairing token not configured/i);

  // Attach tab 12, configure token, and reconnect
  harness.storageData.pairingToken = "scb_test_token";
  const attachRes = await harness.dispatchRuntimeMessage({
    type: "set_tab_attached",
    tabId: 12,
    attached: true,
    enabled: true,
  });
  assert.equal(attachRes.ok, true);
  assert.equal(attachRes.attachedTabs.length, 1);
  assert.equal(attachRes.attachedTabs[0].adapter_id, "chatgpt");

  const reconnectRes = await harness.dispatchRuntimeMessage({ type: "reconnect_bridge" });
  assert.equal(reconnectRes.ok, true);
  assert.equal(harness.sockets.length, 1);
  assert.equal(harness.sockets[0].url, "ws://127.0.0.1:4010/api/bridge/ws?token=scb_test_token");

  harness.sockets[0].open();
  await flushMicrotasks(20);

  const snapshotMsg = harness.sockets[0].sent.find((m) => m.type === "register_tabs");
  assert.ok(snapshotMsg);
  assert.equal(snapshotMsg.tabs.length, 1);
  assert.equal(snapshotMsg.tabs[0].tab_id, "12");
  assert.equal(snapshotMsg.tabs[0].enabled, true);

  // Studio pauses tab via WebSocket set_tab_enabled
  await harness.sockets[0].receive({ type: "set_tab_enabled", tab_id: "12", enabled: false });
  assert.equal(harness.storageData.attachedTabs["12"].enabled, false);

  const status = await harness.dispatchRuntimeMessage({ type: "get_bridge_status" });
  assert.equal(status.connected, true);
  assert.equal(status.attachedTabs[0].enabled, false);

  // HTTP 4401 rejection marks wsAuthRejected so alarm heartbeat does not reconnect
  harness.sockets[0].close(4401);
  await flushMicrotasks();
  const rejectedState = harness.runtimeMessages.findLast((m) => m.type === "bridge_ws_state");
  assert.equal(rejectedState.connected, false);
  assert.match(rejectedState.error, /4401/);

  harness.alarmListeners[0]({ name: "smartcore-bridge-reconnect" });
  await flushMicrotasks();
  assert.equal(harness.sockets.length, 1);
  harness.timers.clear();
});

test("background.js routes open_companion_action and relays prompt_request / prompt_done safely", async () => {
  const harness = createBackgroundHarness({
    initialStorage: {
      pairingToken: "scb_live",
      attachedTabs: { "12": { enabled: true } },
    },
    tabs: [{ id: 12, title: "DeepSeek", url: "https://chat.deepseek.com/", active: true, windowId: 1 }],
  });
  await flushMicrotasks();
  const ws = harness.sockets[0];
  ws.open();
  await flushMicrotasks();

  // Companion action opens side panel, persists action, and notifies runtime
  const compRes = await harness.dispatchRuntimeMessage(
    {
      type: "open_companion_action",
      action: { mode: "explain", selection: "test code", auto_run: true },
    },
    { tab: { id: 7 } },
  );
  assert.deepEqual(structuredClone(compRes), { ok: true, panelOpened: true });
  assert.deepEqual(structuredClone(harness.sidePanelOpens), [{ tabId: 7 }]);
  assert.equal(harness.storageData.pendingCompanionAction.mode, "explain");
  assert.ok(harness.runtimeMessages.some((m) => m.type === "companion_trigger_action"));

  // Origin mismatch on prompt_request is rejected before messaging tab
  await ws.receive({
    type: "prompt_request",
    request_id: "req-bad-origin",
    tab_id: "12",
    tab_url: "https://chatgpt.com/",
    prompt: "hi",
  });
  assert.equal(harness.tabMessages.length, 0);
  const originErr = ws.sent.find((m) => m.type === "prompt_error" && m.request_id === "req-bad-origin");
  assert.ok(originErr);
  assert.match(originErr.message, /changed sites/i);

  // Valid prompt_request forwards to tab and relays prompt_done from matching tab + frameId=0
  await ws.receive({
    type: "prompt_request",
    request_id: "req-ok",
    tab_id: "12",
    tab_url: "https://chat.deepseek.com/",
    adapter: { id: "deepseek" },
    prompt: "hello",
  });
  assert.equal(harness.tabMessages.length, 1);
  assert.equal(harness.tabMessages[0].payload.type, "bridge_run_prompt");

  // Wrong frameId must be ignored
  await harness.dispatchRuntimeMessage(
    { type: "prompt_delta", request_id: "req-ok", content: "spoof" },
    { tab: { id: 12 }, frameId: 2 },
  );
  assert.equal(ws.sent.some((m) => m.type === "prompt_delta"), false);

  await harness.dispatchRuntimeMessage(
    { type: "prompt_done", request_id: "req-ok", content: "answer" },
    { tab: { id: 12 }, frameId: 0 },
  );
  const relayedDone = ws.sent.find((m) => m.type === "prompt_done" && m.request_id === "req-ok");
  assert.ok(relayedDone);
  assert.equal(relayedDone.content, "answer");
  harness.timers.clear();
});

test("sidepanel.js wires i18n toggle, companion SSE streaming, and tab attachment", async () => {
  class DomElement {
    constructor(tagName = "div", id = "", attrs = {}) {
      this.tagName = tagName.toUpperCase();
      this.id = id;
      this.attrs = { ...attrs };
      this.children = [];
      this.style = {};
      this.value = "";
      this.textContent = "";
      this.checked = false;
      this.disabled = false;
      this.className = "";
      this.scrollTop = 0;
      this.scrollHeight = 100;
      this.listeners = {};
      this._classes = new Set();
      this.classList = {
        add: (...names) => names.forEach((n) => this._classes.add(n)),
        remove: (...names) => names.forEach((n) => this._classes.delete(n)),
        toggle: (name) => (this._classes.has(name) ? this._classes.delete(name) : this._classes.add(name)),
        contains: (name) => this._classes.has(name),
      };
    }
    get options() {
      return this.children;
    }
    set innerHTML(val) {
      if (val === "") this.children = [];
    }
    setAttribute(name, val) {
      this.attrs[name] = String(val);
    }
    getAttribute(name) {
      return Object.prototype.hasOwnProperty.call(this.attrs, name) ? this.attrs[name] : null;
    }
    append(...nodes) {
      this.children.push(...nodes);
    }
    appendChild(node) {
      this.children.push(node);
      return node;
    }
    addEventListener(type, fn) {
      (this.listeners[type] ||= []).push(fn);
    }
    click() {
      this.onclick?.();
      for (const fn of this.listeners.click || []) fn({ target: this });
    }
  }

  const byId = new Map();
  for (const id of [
    "statusBadge", "langBtn", "settingsToggleBtn", "settingsPanel", "studioUrlInput",
    "tokenInput", "saveChatCheck", "floatingWidgetCheck", "saveConnBtn", "refreshBtn",
    "connError", "tabCompanionBtn", "tabBridgeBtn", "companionView", "bridgeView",
    "pageTitleText", "pageUrlText", "selectionBanner", "modelSelect", "chatLog",
    "promptInput", "sendBtn", "bridgeCurrentTitle", "adapterSelect", "attachCurrentBtn",
    "attachResult", "attachedTabsList",
  ]) {
    byId.set(id, new DomElement("div", id));
  }
  const chipSummarize = new DomElement("button", "", { "data-mode": "summarize", "data-i18n": "quickSummarize" });
  const titleLabel = new DomElement("span", "", { "data-i18n": "tabCompanion" });
  const promptNode = byId.get("promptInput");
  promptNode.setAttribute("data-i18n-placeholder", "promptPlaceholder");

  const storageData = { lang: "ar", pairingToken: "scb_sp" };
  const sentRuntime = [];
  const fetchCalls = [];
  let attachedTabs = [
    { tab_id: "12", title: "ChatGPT", adapter_id: "chatgpt", enabled: true, manual_adapter: false },
  ];

  const documentObj = {
    documentElement: { lang: "ar", dir: "rtl" },
    getElementById: (id) => byId.get(id) || null,
    createElement: (tag) => new DomElement(tag),
    querySelectorAll: (sel) => {
      if (sel === "[data-i18n]") return [chipSummarize, titleLabel];
      if (sel === "[data-i18n-placeholder]") return [promptNode];
      if (sel === ".chip-btn") return [chipSummarize];
      return [];
    },
  };

  const chromeObj = {
    storage: {
      local: {
        get: async (keys) => {
          const out = {};
          for (const k of keys) {
            if (Object.prototype.hasOwnProperty.call(storageData, k)) out[k] = storageData[k];
          }
          return out;
        },
        set: async (patch) => Object.assign(storageData, patch),
        remove: async (k) => delete storageData[k],
      },
    },
    tabs: {
      query: async () => [{ id: 12, title: "ChatGPT", url: "https://chatgpt.com/c/1" }],
      sendMessage: async () => ({
        title: "ChatGPT",
        url: "https://chatgpt.com/c/1",
        selection: "selected snippet",
        page_text: "body text",
      }),
      onActivated: { addListener: () => {} },
      onUpdated: { addListener: () => {} },
    },
    runtime: {
      onMessage: { addListener: () => {} },
      sendMessage: async (msg) => {
        sentRuntime.push(msg);
        if (msg.type === "get_bridge_status") {
          return { connected: true, error: "", attachedTabs };
        }
        if (msg.type === "set_tab_attached") {
          attachedTabs = [
            { tab_id: String(msg.tabId), title: "ChatGPT", adapter_id: msg.adapterId || "chatgpt", enabled: true, manual_adapter: Boolean(msg.manualAdapter) },
          ];
          return { ok: true, connected: true, attachedTabs };
        }
        return { ok: true };
      },
    },
  };

  const fetchMock = async (url, init) => {
    fetchCalls.push({ url, init });
    if (url.endsWith("/api/health")) {
      return {
        ok: true,
        json: async () => ({ bridge_models: ["bridge/ext:12"], models: ["smart-core"] }),
      };
    }
    if (url.endsWith("/api/bridge/companion")) {
      const encoder = new TextEncoder();
      const chunks = [
        encoder.encode('data: {"type":"delta","content":"Summary "}\n\n'),
        encoder.encode('data: {"type":"done","content":"Summary complete","conversation_id":"conv-sp"}\n\n'),
      ];
      let idx = 0;
      return {
        ok: true,
        body: {
          getReader: () => ({
            read: async () => (idx < chunks.length ? { value: chunks[idx++], done: false } : { value: undefined, done: true }),
          }),
        },
      };
    }
    throw new Error(`Unexpected fetch: ${url}`);
  };

  const context = vm.createContext({
    detectSiteId,
    document: documentObj,
    chrome: chromeObj,
    fetch: fetchMock,
    navigator: { clipboard: { writeText: async () => {} } },
    setTimeout: () => 1,
    clearTimeout: () => {},
    TextDecoder,
    Set,
    Array,
    Object,
    Promise,
    Date,
    JSON,
    Number,
    String,
    Boolean,
    Error,
  });

  vm.runInContext(SIDEPANEL_SOURCE, context, { filename: SIDEPANEL_SCRIPT_PATH });
  await flushMicrotasks(30);

  assert.equal(byId.get("statusBadge").textContent, "متصل بـ SmartCore");
  assert.equal(byId.get("modelSelect").options.length, 2);
  assert.equal(byId.get("modelSelect").value, "bridge/ext:12");
  assert.equal(byId.get("attachedTabsList").children.length, 1);

  // Toggle language AR -> EN
  byId.get("langBtn").click();
  await flushMicrotasks(30);
  assert.equal(documentObj.documentElement.lang, "en");
  assert.equal(documentObj.documentElement.dir, "ltr");
  assert.equal(byId.get("langBtn").textContent, "ع");
  assert.equal(byId.get("statusBadge").textContent, "Connected");

  // Trigger summarize chip -> streams SSE into chatLog
  chipSummarize.click();
  await flushMicrotasks(30);
  const companionCall = fetchCalls.find((c) => c.url.endsWith("/api/bridge/companion"));
  assert.ok(companionCall);
  assert.equal(JSON.parse(companionCall.init.body).mode, "summarize");
  const assistantBubble = byId.get("chatLog").children[1];
  assert.equal(assistantBubble.children[1].textContent, "Summary complete");

  // Attach current tab via attachCurrentBtn
  byId.get("adapterSelect").value = "deepseek";
  byId.get("attachCurrentBtn").click();
  await flushMicrotasks(30);
  const attachMsg = sentRuntime.find((m) => m.type === "set_tab_attached");
  assert.ok(attachMsg);
  assert.equal(attachMsg.tabId, 12);
  assert.equal(attachMsg.adapterId, "deepseek");
  assert.equal(attachMsg.manualAdapter, true);
});
