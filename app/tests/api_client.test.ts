import { afterEach, describe, expect, it, vi } from "vitest";

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
  delete window.smartcoreDesktop;
  vi.restoreAllMocks();
});

async function loadFreshApi() {
  vi.resetModules();
  return import("../src/api");
}

function jsonResponse(body: unknown, status = 200, statusText = "OK"): Response {
  return new Response(JSON.stringify(body), {
    status,
    statusText,
    headers: { "Content-Type": "application/json" },
  });
}

describe("api client", () => {
  it("bootstraps and caches studio session token, attaching X-SmartCore-Studio-Token header", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/api/session") {
        expect(init?.cache).toBe("no-store");
        return jsonResponse({ token: "studio-tok-1" });
      }
      const headers = init?.headers as Record<string, string>;
      expect(headers["Content-Type"]).toBe("application/json");
      expect(headers["X-SmartCore-Studio-Token"]).toBe("studio-tok-1");
      if (url === "/api/health") {
        return jsonResponse({ ok: true, version: "2.0.2" });
      }
      if (url === "/api/stats") {
        return jsonResponse({ total_requests: 7 });
      }
      throw new Error(`Unexpected fetch URL: ${url}`);
    });
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    const { api } = await loadFreshApi();
    const health = await api.health();
    const stats = await api.getStats();

    expect(health).toEqual({ ok: true, version: "2.0.2" });
    expect(stats).toEqual({ total_requests: 7 });
    // /api/session fetched once, then reused for /api/health and /api/stats
    expect(fetchMock.mock.calls.map(([u]) => String(u))).toEqual([
      "/api/session",
      "/api/health",
      "/api/stats",
    ]);
  });

  it("refreshes studio token and retries once on 401, unless aborted", async () => {
    let sessionCount = 0;
    let healthCount = 0;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/api/session") {
        sessionCount += 1;
        return jsonResponse({ token: `tok-${sessionCount}` });
      }
      if (url === "/api/health") {
        healthCount += 1;
        const headers = init?.headers as Record<string, string>;
        if (healthCount === 1) {
          expect(headers["X-SmartCore-Studio-Token"]).toBe("tok-1");
          return jsonResponse({ detail: "Expired token" }, 401, "Unauthorized");
        }
        expect(headers["X-SmartCore-Studio-Token"]).toBe("tok-2");
        return jsonResponse({ ok: true, version: "2.0.2" });
      }
      if (url === "/api/chats/c1/messages") {
        return jsonResponse({ detail: "Unauthorized" }, 401, "Unauthorized");
      }
      throw new Error(`Unexpected fetch URL: ${url}`);
    });
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    const { api } = await loadFreshApi();
    const health = await api.health();
    expect(health).toEqual({ ok: true, version: "2.0.2" });
    expect(sessionCount).toBe(2);
    expect(healthCount).toBe(2);

    // Aborted signal must skip 401 token refresh & retry
    const controller = new AbortController();
    controller.abort();
    await expect(
      api.streamMessage("c1", { content: "hi", model: "smart-core" }, vi.fn(), controller.signal),
    ).rejects.toThrow("Unauthorized");
    expect(sessionCount).toBe(2);
  });

  it("extracts FastAPI detail errors, handles non-JSON errors, and resets failed session bootstrap", async () => {
    let sessionCalls = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/session") {
        sessionCalls += 1;
        if (sessionCalls === 1) {
          return new Response("down", { status: 503, statusText: "Service Unavailable" });
        }
        return jsonResponse({ token: "tok-ok" });
      }
      if (url === "/api/keys/add") {
        return jsonResponse({ detail: "Invalid API key format" }, 400, "Bad Request");
      }
      if (url === "/api/gateway/logs") {
        return new Response("not-json", { status: 502, statusText: "Bad Gateway" });
      }
      throw new Error(`Unexpected fetch URL: ${url}`);
    });
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    const { api } = await loadFreshApi();

    // First session failure is surfaced and clears cached promise so next request retries /api/session
    await expect(api.addKeys("GEMINI_API_KEY", "bad")).rejects.toThrow(
      "Studio session bootstrap failed (HTTP 503)",
    );

    // Next request succeeds in bootstrapping session, then surfaces FastAPI JSON detail
    await expect(api.addKeys("GEMINI_API_KEY", "bad")).rejects.toThrow("Invalid API key format");

    // Non-JSON error body falls back to statusText
    await expect(api.gatewayLogs()).rejects.toThrow("Bad Gateway");
    expect(sessionCalls).toBe(2);
  });

  it("uses smartcoreDesktop.apiBase and streams SSE events cleanly", async () => {
    window.smartcoreDesktop = { apiBase: "http://127.0.0.1:4999/" };

    const encoder = new TextEncoder();
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode('data: {"type":"delta","content":"Hi"}\n\n'));
        controller.enqueue(encoder.encode('data: {"type":"done","content":"Hi"}\n\n'));
        controller.close();
      },
    });

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "http://127.0.0.1:4999/api/session") {
        return jsonResponse({ token: "desk-tok" });
      }
      if (url === "http://127.0.0.1:4999/api/chats/c1/messages") {
        return new Response(stream, { status: 200, headers: { "Content-Type": "text/event-stream" } });
      }
      throw new Error(`Unexpected fetch URL: ${url}`);
    });
    globalThis.fetch = fetchMock as unknown as typeof fetch;

    const { api, getApiBase } = await loadFreshApi();
    expect(getApiBase()).toBe("http://127.0.0.1:4999");

    const events: Array<Record<string, unknown>> = [];
    await api.streamMessage("c1", { content: "hello", model: "smart-core" }, (ev) => events.push(ev));
    expect(events).toEqual([
      { type: "delta", content: "Hi" },
      { type: "done", content: "Hi" },
    ]);
  });
});
