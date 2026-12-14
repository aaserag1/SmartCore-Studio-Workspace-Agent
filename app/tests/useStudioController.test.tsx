import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, renderHook } from "@testing-library/react";
import { api } from "../src/api";
import { useStudioController } from "../src/components/layout/useStudioController";
import type {
  BridgeStatusResponse,
  BrowserState,
  CapabilityModule,
  HealthResponse,
  IntegrationsResponse,
  KeyInventoryResponse,
  PresetItem,
  StatsResponse,
} from "../src/types";

const originalVisibilityDescriptor = Object.getOwnPropertyDescriptor(document, "visibilityState");
const originalHtmlLang = document.documentElement.lang;
const originalHtmlDir = document.documentElement.dir;

function setDocumentVisibility(state: DocumentVisibilityState) {
  Object.defineProperty(document, "visibilityState", {
    configurable: true,
    get: () => state,
  });
}

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  if (originalVisibilityDescriptor) {
    Object.defineProperty(document, "visibilityState", originalVisibilityDescriptor);
  } else {
    delete (document as { visibilityState?: DocumentVisibilityState }).visibilityState;
  }
  document.documentElement.lang = originalHtmlLang;
  document.documentElement.dir = originalHtmlDir;
});

function makeHealth(overrides: Partial<HealthResponse> = {}): HealthResponse {
  return {
    ok: true,
    version: "2.0.2",
    gateway: {
      status: "running",
      pid: 1234,
      host: "127.0.0.1",
      port: 4000,
      url: "http://127.0.0.1:4000",
      allow_partial_providers: true,
      uptime_seconds: 12,
      last_error: null,
    },
    active_preset: "balanced",
    settings: {
      language: "en",
      auto_start_gateway: true,
      allow_partial_providers: true,
      host: "127.0.0.1",
      port: 4000,
    },
    models: ["smart-core"],
    bridge_models: [],
    ...overrides,
  };
}

function makeStats(overrides: Partial<StatsResponse> = {}): StatsResponse {
  return {
    database: "stats.db",
    exists: true,
    total_requests: 5,
    successful_requests: 5,
    failed_requests: 0,
    fallback_requests: 0,
    avg_latency_ms: 120,
    total_tokens: 400,
    by_provider: [],
    by_model_group: [],
    ...overrides,
  };
}

function makeKeys(): KeyInventoryResponse {
  return {
    env_exists: true,
    master_key: { configured: true, valid: true, masked: "sk-...1234", value: "sk-1234" },
    providers: [
      {
        provider: "gemini",
        env_var: "GEMINI_API_KEY",
        pool_var: "GEMINI_API_KEYS",
        label: "Gemini",
        configured: true,
        key_count: 2,
        keys: [
          { index: 1, masked: "AIza...1" },
          { index: 2, masked: "AIza...2" },
        ],
      },
    ],
    available_models: ["smart-core"],
  };
}

function makeBridgeStatus(): BridgeStatusResponse {
  return {
    pairing_token: "scb_tok",
    ws_url: "ws://127.0.0.1:4010/api/bridge/ws",
    extension_dir: "/ext",
    webhook_url: "",
    webhook_secret_configured: false,
    rate_limit_ms: 500,
    send_history: false,
    connected_extensions: 1,
    targets: [],
    bridge_models: [],
    playwright: {
      active: false,
      engine: "chromium",
      url: "",
      title: "",
      profile_dir: "",
      adapter_id: "chatgpt",
      bridge_status: "idle",
      last_error: "",
    },
    adapters: [],
    recent_events: [],
  };
}

function makeBrowserState(): BrowserState {
  return {
    active: false,
    engine: "chromium",
    headless: true,
    url: "",
    title: "",
    text_excerpt: "",
    links: [],
    inputs: [],
    screenshot_file: "",
    screenshot_url: "",
  };
}

function stubStudioApis() {
  const presets: PresetItem[] = [
    { name: "balanced", summary: "Balanced", summary_ar: "متوازن", models: ["smart-core"], env_vars: [] },
  ];
  const integrations: IntegrationsResponse = {
    base_url: "http://127.0.0.1:4000",
    master_key_masked: "sk-...1234",
    clients: [],
  };
  const modules: CapabilityModule[] = [{ id: "chat", name: "Chat", status: "ready" }];

  return {
    health: vi.spyOn(api, "health").mockResolvedValue(makeHealth()),
    getStats: vi.spyOn(api, "getStats").mockResolvedValue(makeStats()),
    gatewayLogs: vi.spyOn(api, "gatewayLogs").mockResolvedValue({ lines: ["boot ok"] }),
    getKeys: vi.spyOn(api, "getKeys").mockResolvedValue(makeKeys()),
    getPresets: vi.spyOn(api, "getPresets").mockResolvedValue({ active: "balanced", presets }),
    getIntegrations: vi.spyOn(api, "getIntegrations").mockResolvedValue(integrations),
    capabilities: vi.spyOn(api, "capabilities").mockResolvedValue({ phase: 2, modules }),
    getBridgeStatus: vi.spyOn(api, "getBridgeStatus").mockResolvedValue(makeBridgeStatus()),
    browserStatus: vi.spyOn(api, "browserStatus").mockResolvedValue(makeBrowserState()),
    recentWorkspaces: vi.spyOn(api, "recentWorkspaces").mockResolvedValue({ recent_folders: [] }),
  };
}

async function flushAsync() {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();
  });
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("useStudioController", () => {
  it("bootstraps state via refreshAll and configures document lang/dir", async () => {
    vi.useFakeTimers();
    setDocumentVisibility("visible");
    const spies = stubStudioApis();

    const { result, unmount } = renderHook(() => useStudioController());
    await flushAsync();

    expect(spies.health).toHaveBeenCalledTimes(1);
    expect(spies.getKeys).toHaveBeenCalledTimes(1);
    expect(result.current.health?.version).toBe("2.0.2");
    expect(result.current.stats?.total_requests).toBe(5);
    expect(result.current.logs).toEqual(["boot ok"]);
    expect(result.current.presets).toHaveLength(1);
    expect(result.current.capabilities).toHaveLength(1);
    expect(result.current.apiError).toBeNull();
    expect(result.current.lang).toBe("en");
    expect(document.documentElement.lang).toBe("en");
    expect(document.documentElement.dir).toBe("ltr");
    unmount();
  });

  it("retries full bootstrap after initial error until bootstrappedRef becomes true", async () => {
    vi.useFakeTimers();
    setDocumentVisibility("visible");
    const spies = stubStudioApis();
    spies.health
      .mockRejectedValueOnce(new Error("Backend starting"))
      .mockResolvedValue(makeHealth({ version: "2.0.2-recovered" }));

    const { result, unmount } = renderHook(() => useStudioController());
    await flushAsync();

    expect(result.current.apiError).toBe("Backend starting");
    expect(result.current.health).toBeNull();
    expect(spies.getKeys).toHaveBeenCalledTimes(1);

    // Next timer cycle must retry full refreshAll (calling getKeys again) because bootstrappedRef is still false.
    await act(async () => {
      vi.advanceTimersByTime(3500);
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(spies.health).toHaveBeenCalledTimes(2);
    expect(spies.getKeys).toHaveBeenCalledTimes(2);
    expect(result.current.apiError).toBeNull();
    expect(result.current.health?.version).toBe("2.0.2-recovered");
    unmount();
  });

  it("enforces monotonic seqRef guard so slower older health responses cannot overwrite newer state", async () => {
    vi.useFakeTimers();
    setDocumentVisibility("visible");
    const spies = stubStudioApis();
    const slowHealth = deferred<HealthResponse>();
    spies.health
      .mockReturnValueOnce(slowHealth.promise)
      .mockResolvedValueOnce(makeHealth({ version: "2.0.2-newer" }));

    const { result, unmount } = renderHook(() => useStudioController());
    await flushAsync();

    // Trigger a newer refreshAll that resolves immediately
    await act(async () => {
      await result.current.refreshAll();
    });
    expect(result.current.health?.version).toBe("2.0.2-newer");

    // Now resolve the older slower health response; seqRef must reject it.
    await act(async () => {
      slowHealth.resolve(makeHealth({ version: "2.0.2-stale" }));
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(result.current.health?.version).toBe("2.0.2-newer");
    unmount();
  });

  it("pauses polling when document.visibilityState is hidden and runs catch-up poll on visible", async () => {
    vi.useFakeTimers();
    setDocumentVisibility("visible");
    const spies = stubStudioApis();

    const { unmount } = renderHook(() => useStudioController());
    await flushAsync();
    expect(spies.health).toHaveBeenCalledTimes(1);

    // Hide tab -> clears scheduled timer and suppresses polling
    setDocumentVisibility("hidden");
    act(() => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await act(async () => {
      vi.advanceTimersByTime(10_000);
      await Promise.resolve();
    });
    expect(spies.health).toHaveBeenCalledTimes(1);

    // Return to visible -> immediate catch-up pollTick
    setDocumentVisibility("visible");
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(spies.health).toHaveBeenCalledTimes(2);
    unmount();
  });

  it("fetches logs/stats when entering dashboard and refreshes bridgeStatus when leaving bridge tab", async () => {
    vi.useFakeTimers();
    setDocumentVisibility("visible");
    const spies = stubStudioApis();

    const { result, unmount } = renderHook(() => useStudioController());
    await flushAsync();

    spies.gatewayLogs.mockClear();
    spies.getStats.mockClear();
    spies.getBridgeStatus.mockClear();

    await act(async () => {
      result.current.navigate("dashboard");
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(spies.gatewayLogs).toHaveBeenCalledTimes(1);
    expect(spies.getStats).toHaveBeenCalledTimes(1);
    expect(spies.getBridgeStatus).not.toHaveBeenCalled();

    await act(async () => {
      result.current.navigate("bridge");
      await Promise.resolve();
    });
    expect(spies.getBridgeStatus).not.toHaveBeenCalled();

    await act(async () => {
      result.current.navigate("home");
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(spies.getBridgeStatus).toHaveBeenCalledTimes(1);
    unmount();
  });

  it("closes mobileNavOpen when openChat or openQuickAddon is called", async () => {
    vi.useFakeTimers();
    setDocumentVisibility("visible");
    stubStudioApis();

    const { result, unmount } = renderHook(() => useStudioController());
    await flushAsync();

    act(() => {
      result.current.setMobileNavOpen(true);
    });
    expect(result.current.mobileNavOpen).toBe(true);

    act(() => {
      result.current.openChat("conv-99", true, { prefill: "hello", model: "smart-core" });
    });
    expect(result.current.mobileNavOpen).toBe(false);
    expect(result.current.tab).toBe("chat");
    expect(result.current.chatEntry).toEqual({
      conversationId: "conv-99",
      workspacePickerRequest: 1,
      prefill: "hello",
      model: "smart-core",
    });

    act(() => {
      result.current.setMobileNavOpen(true);
    });
    expect(result.current.mobileNavOpen).toBe(true);

    await act(async () => {
      result.current.openQuickAddon("install");
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(result.current.mobileNavOpen).toBe(false);
    expect(result.current.quickAddonOpen).toBe(true);
    expect(result.current.quickAddonLoaded).toBe(true);
    expect(result.current.quickAddonTab).toBe("install");
    unmount();
  });
});
