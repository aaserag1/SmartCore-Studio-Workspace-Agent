import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { api } from "../src/api";
import { STRINGS } from "../src/i18n";
import { useChatSession } from "../src/components/chat/useChatSession";
import type { ConversationDetail, ConversationSummary, KeyInventoryResponse } from "../src/types";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function makeSummary(id: string, model = "smart-core"): ConversationSummary {
  return {
    id,
    title: `Chat ${id}`,
    model,
    created_at: "2026-12-14T00:00:00Z",
    updated_at: "2026-12-14T00:00:00Z",
    message_count: 1,
  };
}

function makeDetail(id: string, model = "smart-core", content = "Hi"): ConversationDetail {
  return {
    ...makeSummary(id, model),
    messages: [
      {
        id: `${id}-m1`,
        conversation_id: id,
        role: "user",
        content,
        model_requested: model,
        model_used: model,
        provider: "gemini",
        key_label: "g#1",
        is_fallback: 0,
        latency_ms: 100,
        total_tokens: 10,
        created_at: "2026-12-14T00:00:00Z",
      },
    ],
  };
}

function makeKeyInventory(configured: boolean): KeyInventoryResponse {
  return {
    env_exists: true,
    master_key: { configured: true, valid: true, masked: "sk-...1", value: "sk-1" },
    providers: [
      {
        provider: "gemini",
        env_var: "GEMINI_API_KEY",
        pool_var: "GEMINI_API_KEYS",
        label: "Gemini",
        configured,
        key_count: configured ? 1 : 0,
        keys: configured ? [{ index: 1, masked: "AIza...1" }] : [],
      },
    ],
    available_models: ["smart-core"],
  };
}

function stubBaseChatApis() {
  vi.spyOn(api, "listMcpServers").mockResolvedValue({ servers: [], config_path: "" } as never);
  vi.spyOn(api, "listWorkspaceActions").mockResolvedValue({ actions: [] });
  vi.spyOn(api, "listComputerActions").mockResolvedValue({ actions: [] });
  vi.spyOn(api, "listMcpActions").mockResolvedValue({ actions: [] });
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

describe("useChatSession", () => {
  it("loads initial conversation and handles initialConversationId=null without fetching detail", async () => {
    stubBaseChatApis();
    const listSpy = vi.spyOn(api, "listChats").mockResolvedValue({ conversations: [makeSummary("c1")] });
    const getSpy = vi.spyOn(api, "getChat").mockResolvedValue(makeDetail("c1"));

    const { result } = renderHook(() =>
      useChatSession({
        t: STRINGS.en,
        workspacePickerRequest: 0,
        models: ["smart-core"],
        keyInventory: makeKeyInventory(true),
        activeWorkspace: null,
        onAttachWorkspace: vi.fn(async () => undefined),
        onStatsRefresh: vi.fn(),
        onResetUiOnNewChat: vi.fn(),
        onBeforeSelectChat: vi.fn(),
      }),
    );

    await waitFor(() => {
      expect(result.current.openingChat).toBe(false);
      expect(result.current.activeChat?.id).toBe("c1");
    });
    expect(listSpy).toHaveBeenCalledTimes(1);
    expect(getSpy).toHaveBeenCalledWith("c1");
    expect(result.current.conversations).toHaveLength(1);

    getSpy.mockClear();
    const { result: newChatResult } = renderHook(() =>
      useChatSession({
        t: STRINGS.en,
        initialConversationId: null,
        workspacePickerRequest: 0,
        models: ["smart-core"],
        keyInventory: makeKeyInventory(true),
        activeWorkspace: null,
        onAttachWorkspace: vi.fn(async () => undefined),
        onStatsRefresh: vi.fn(),
        onResetUiOnNewChat: vi.fn(),
        onBeforeSelectChat: vi.fn(),
      }),
    );

    await waitFor(() => {
      expect(newChatResult.current.openingChat).toBe(false);
    });
    expect(getSpy).not.toHaveBeenCalled();
    expect(newChatResult.current.activeChat).toBeNull();
  });

  it("accumulates delta and replace SSE events during handleSend and refreshes on completion", async () => {
    stubBaseChatApis();
    const initialDetail = makeDetail("c1");
    const updatedDetail: ConversationDetail = {
      ...initialDetail,
      messages: [
        ...initialDetail.messages,
        { ...initialDetail.messages[0], id: "c1-m2", role: "assistant", content: "Final replaced answer" },
      ],
    };

    const listSpy = vi.spyOn(api, "listChats").mockResolvedValue({ conversations: [makeSummary("c1")] });
    const getSpy = vi
      .spyOn(api, "getChat")
      .mockResolvedValueOnce(initialDetail)
      .mockResolvedValueOnce(updatedDetail);
    const streamGate = deferred<void>();
    let emitEvent!: (ev: Record<string, unknown>) => void;
    const streamSpy = vi
      .spyOn(api, "streamMessage")
      .mockImplementation(async (_chatId, _payload, onEvent) => {
        emitEvent = onEvent;
        await streamGate.promise;
      });
    const onStatsRefresh = vi.fn();

    const { result } = renderHook(() =>
      useChatSession({
        t: STRINGS.en,
        initialConversationId: "c1",
        workspacePickerRequest: 0,
        models: ["smart-core"],
        keyInventory: makeKeyInventory(true),
        activeWorkspace: null,
        onAttachWorkspace: vi.fn(async () => undefined),
        onStatsRefresh,
        onResetUiOnNewChat: vi.fn(),
        onBeforeSelectChat: vi.fn(),
      }),
    );

    await waitFor(() => expect(result.current.activeChat?.id).toBe("c1"));

    act(() => {
      result.current.setInput("Explain delta and replace");
    });

    let sendPromise!: Promise<void>;
    act(() => {
      sendPromise = result.current.handleSend();
    });

    await waitFor(() => expect(streamSpy).toHaveBeenCalledTimes(1));
    expect(result.current.sending).toBe(true);
    expect(result.current.input).toBe("");

    act(() => {
      emitEvent({ type: "meta", model_used: "gemini-2.5", provider: "gemini", key_label: "g#1" });
      emitEvent({ type: "delta", content: "Part 1 " });
      emitEvent({ type: "delta", content: "Part 2" });
    });
    expect(result.current.streamingText).toBe("Part 1 Part 2");
    expect(result.current.streamingMessage?.model_used).toBe("gemini-2.5");

    act(() => {
      emitEvent({ type: "replace", content: "Final replaced answer" });
    });
    expect(result.current.streamingText).toBe("Final replaced answer");

    await act(async () => {
      streamGate.resolve();
      await sendPromise;
    });

    expect(result.current.sending).toBe(false);
    expect(result.current.streamingText).toBe("");
    expect(result.current.activeChat?.messages).toHaveLength(2);
    expect(getSpy).toHaveBeenCalledTimes(2);
    expect(listSpy).toHaveBeenCalledTimes(2);
    expect(onStatsRefresh).toHaveBeenCalledTimes(1);
  });

  it("aborts an in-flight stream via stopGeneration and surfaces generationStopped", async () => {
    stubBaseChatApis();
    vi.spyOn(api, "listChats").mockResolvedValue({ conversations: [makeSummary("c1")] });
    vi.spyOn(api, "getChat").mockResolvedValue(makeDetail("c1"));

    let capturedSignal: AbortSignal | undefined;
    const streamSpy = vi
      .spyOn(api, "streamMessage")
      .mockImplementation((_chatId, _payload, _onEvent, signal) => {
        capturedSignal = signal;
        return new Promise<void>((_resolve, reject) => {
          signal?.addEventListener("abort", () => {
            reject(new DOMException("Aborted", "AbortError"));
          });
        });
      });

    const { result } = renderHook(() =>
      useChatSession({
        t: STRINGS.en,
        initialConversationId: "c1",
        workspacePickerRequest: 0,
        models: ["smart-core"],
        keyInventory: makeKeyInventory(true),
        activeWorkspace: null,
        onAttachWorkspace: vi.fn(async () => undefined),
        onStatsRefresh: vi.fn(),
        onResetUiOnNewChat: vi.fn(),
        onBeforeSelectChat: vi.fn(),
      }),
    );

    await waitFor(() => expect(result.current.activeChat?.id).toBe("c1"));

    act(() => {
      result.current.setInput("Long running prompt");
    });

    let sendPromise!: Promise<void>;
    act(() => {
      sendPromise = result.current.handleSend();
    });

    await waitFor(() => expect(streamSpy).toHaveBeenCalledTimes(1));
    expect(capturedSignal?.aborted).toBe(false);

    await act(async () => {
      result.current.stopGeneration();
      await sendPromise;
    });

    expect(capturedSignal?.aborted).toBe(true);
    expect(result.current.sending).toBe(false);
    expect(result.current.error).toBe(STRINGS.en.generationStopped);
  });

  it("auto-switches to bridge/* when configured providers are 0 without overriding smartcore-free or studio/*", async () => {
    stubBaseChatApis();
    vi.spyOn(api, "listChats").mockResolvedValue({ conversations: [] });
    const zeroKeys = makeKeyInventory(false);
    const models = ["smart-core", "bridge/ext:1"];

    const baseProps = {
      t: STRINGS.en,
      initialConversationId: null,
      workspacePickerRequest: 0,
      models,
      keyInventory: zeroKeys,
      activeWorkspace: null,
      onAttachWorkspace: vi.fn(async () => undefined),
      onStatsRefresh: vi.fn(),
      onResetUiOnNewChat: vi.fn(),
      onBeforeSelectChat: vi.fn(),
    };

    const { result: regular } = renderHook(() => useChatSession(baseProps));
    await waitFor(() => {
      expect(regular.current.selectedModel).toBe("bridge/ext:1");
    });

    const { result: freeChat } = renderHook(() =>
      useChatSession({ ...baseProps, initialModel: "smartcore-free" }),
    );
    await waitFor(() => expect(freeChat.current.openingChat).toBe(false));
    expect(freeChat.current.selectedModel).toBe("smartcore-free");

    const { result: studioChat } = renderHook(() =>
      useChatSession({ ...baseProps, initialModel: "studio/auto" }),
    );
    await waitFor(() => expect(studioChat.current.openingChat).toBe(false));
    expect(studioChat.current.selectedModel).toBe("studio/auto");
  });

  it("ignores stale responses when switching chats rapidly via selectionRef", async () => {
    stubBaseChatApis();
    vi.spyOn(api, "listChats").mockResolvedValue({
      conversations: [makeSummary("chat-1"), makeSummary("chat-2")],
    });
    const chat1Deferred = deferred<ConversationDetail>();
    const chat2Deferred = deferred<ConversationDetail>();
    vi.spyOn(api, "getChat").mockImplementation((id) => {
      if (id === "chat-1") return chat1Deferred.promise;
      if (id === "chat-2") return chat2Deferred.promise;
      return Promise.resolve(makeDetail(id));
    });

    const { result } = renderHook(() =>
      useChatSession({
        t: STRINGS.en,
        initialConversationId: null,
        workspacePickerRequest: 0,
        models: ["smart-core"],
        keyInventory: makeKeyInventory(true),
        activeWorkspace: null,
        onAttachWorkspace: vi.fn(async () => undefined),
        onStatsRefresh: vi.fn(),
        onResetUiOnNewChat: vi.fn(),
        onBeforeSelectChat: vi.fn(),
      }),
    );

    await waitFor(() => expect(result.current.openingChat).toBe(false));

    let select1!: Promise<void>;
    let select2!: Promise<void>;
    act(() => {
      select1 = result.current.handleSelectChat("chat-1");
      select2 = result.current.handleSelectChat("chat-2");
    });

    await act(async () => {
      chat2Deferred.resolve(makeDetail("chat-2"));
      await select2;
    });
    expect(result.current.activeChat?.id).toBe("chat-2");
    expect(result.current.openingChat).toBe(false);

    await act(async () => {
      chat1Deferred.resolve(makeDetail("chat-1"));
      await select1;
    });
    expect(result.current.activeChat?.id).toBe("chat-2");
  });
});
